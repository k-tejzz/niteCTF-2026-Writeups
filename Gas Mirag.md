# Gas Mirage (Web3, 465 pts): Writeup

**Category:** Web3 · **Points:** 465 · **Author:** Phoenix

> The meter never lies... or does it?

**Flag:** `nite{b0ul3vard_0f_br0k3n_0pc0de5}`

## Overview

We get 283 bytes of EVM runtime bytecode and no RPC. We need one transaction (calldata plus gas limit) that:

- lets the outer call reach `STOP`,
- has the inner self-call succeed and `RETURN`,
- emits the flag in a `LOG0`.

After disassembling, the contract turns out to have two personalities, chosen by `CALLER == ADDRESS`.

## 1. The outer call: a jump computed from gas

```
CALLDATASIZE == 8, else revert
A = cd[0:4], B = cd[4:8]
g1 = GAS
MSTORE(offset = (A & 0x3ff) * 32, value = B)
g2 = GAS
JUMP((A ^ (g1 - g2) ^ 0x1ce0) & 0xffff)
```

The jump target depends on the gas the `MSTORE` used, and that cost depends on memory expansion, which `A` controls:

```
d = SWAP2(3) + MSTORE(3) + GAS(2) + memcost(w),  w = (A & 0x3ff) + 1
memcost(w) = 3w + w^2/512
```

The only useful destination is `0x48` (the self-call). Every other `JUMPDEST` reverts. So we need:

```
(A & 0xffff) = d ^ 0x1ca8,   with d depending on (A & 0x3ff)
```

Brute-forcing the 1024 possible values of `A & 0x3ff` gives exactly one value that is consistent with itself:

```
A & 0x3ff = 0x3e4  ->  d = 4940  ->  A & 0xffff = 0x0fe4
```

## 2. The inner call: a check on B, then a loop that burns gas

At `0x48` the contract copies the 8 bytes of calldata and `CALL`s itself with all available gas. Inside, `CALLER == ADDRESS` sends execution to `0xcb`:

```
require( B >> 8 == ((A ^ (A >> 8)) ^ (b * 0x010101)) & 0xffffff ),  b = B & 0xff
loop b times (43 gas per iteration)
RETURN
```

`b` is free, so `B` is determined by `A` and the chosen `b`. I used `b = 0`.

## 3. Back in the outer call: the gas left must fall in a window

```
g3 = GAS            (after the CALL returns)
H  = A >> 16
require(H < g3 < H + 16)
```

The upper 16 bits of `A` have to predict the remaining gas to within 16. The 63/64 rule for gas passed to calls makes `g3` depend on the gas limit in a non-trivial way, so I simulated it instead of solving by hand.

## 4. The flag

```
h = keccak256(uint256(A & 0xffff))
x = h ^ 0xf6670fd53daa83754e9d500ce3cba103c5214a8f6721486f38f9ea31ef445e63
mem[0:32] = x, mem[32] = (keccak256(h) >> 248) ^ 0xcd
LOG0(mem[0:33])
```

The flag depends only on `A & 0xffff = 0x0fe4`, which step 1 forces.

## Solve

The full solver is in `solve_gas_mirage.py`. It is self-contained, needs no dependencies, and runs in under a second.

```
$ python3 solve_gas_mirage.py
[+] A & 0x3ff = 0x3e4, MSTORE gas d = 4940, A & 0xffff = 0x0fe4
[+] calldata  = 0x11110fe4001eeb00
[+] gas limit = 30865 (gas used 27372)
[+] flag      = nite{b0ul3vard_0f_br0k3n_0pc0de5}
```

How it works:

I wrote a small EVM interpreter in Python that charges exact gas for the opcodes used. It covers memory expansion, a warm self-`CALL` (100 gas), the 63/64 forwarding rule, and Osaka intrinsic gas: 21000, plus 4 or 16 per calldata byte. The EIP-7623 floor doesn't apply because execution gas is higher. I then scanned gas limits for each candidate `H`:

| Calldata              | Gas limit | Gas used |
|-----------------------|-----------|----------|
| `0x11110fe4001eeb00`  | 30865     | 27372    |
| `0x80000fe4800feb00`  | 59264     | 27372    |
| `0xffff0fe400f0eb00`  | 92031     | 27372    |

Every working transaction logs the same bytes:

```
6e6974657b6230756c33766172645f30665f6272306b336e5f307063306465357d
-> nite{b0ul3vard_0f_br0k3n_0pc0de5}
```

## Building the calldata

```python
def make_calldata(H, b=0):
    A = (H << 16) | 0x0FE4                       # forced by the gas-derived jump
    top = ((A ^ (A >> 8)) & 0xFFFFFF) ^ (b * 0x010101)
    B = (top << 8) | b                           # passes the inner check
    return A.to_bytes(4, "big") + B.to_bytes(4, "big")
```

## Final answer

- **Calldata:** `0x11110fe4001eeb00`
- **Gas limit:** `30865`
- **Flag:** `nite{b0ul3vard_0f_br0k3n_0pc0de5}`

## Takeaway

`GAS` is an input the attacker controls. Here it decides a jump target through memory-expansion pricing and also gates the success path. A strict "remaining gas" window can always be satisfied by tuning the transaction's gas limit.
