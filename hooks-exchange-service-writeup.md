# Hook's Exchange Service — Writeup

**Category:** Web3
**Points:** 50
**Author:** fudgesupreme
**Infra:** TCP1P-CTF-Blockchain-Infra

## Challenge Summary

Captain Hook's Exchange Service is a Uniswap-V4-style vault that uses flash
accounting, built around a custom `RewardHook` contract that pays swappers a
"loyalty rebate" for trading. The pool holds `100 000 NITE : 100 WETH`.

The goal (`Setup.isSolved()`) is to drain the vault so that
`weth.balanceOf(vault) < 1 ether`.

## Vulnerability

The bug lives in `RewardHook`:

```solidity
function beforeSwap(PoolKey calldata key, bool, int256 amt) {
    uint256 rebate = uint256(amt) * key.fee / 1e6 / 2; // amt = INPUT amount
}

function afterSwap(...) returns (int256) {
    return int256(rebate); // paid out in the OUTPUT token
}
```

The rebate is **computed** from the *input* token's raw amount (a unit count),
but it is **paid out** in the *output* token via `afterSwap`'s return value,
which `Vault.swap` applies as `a1 -= hd` (crediting the swapper's delta in the
output token). Critically, this rebate credit is never subtracted from the
pool's tracked reserves — it is unbacked, and gets paid straight out of the
vault's real token balance.

Because `NITE` is priced roughly 1000× cheaper per unit than `WETH` in this
pool, swapping a large *count* of NITE into WETH produces a rebate of
`0.15% × (NITE count)`, denominated in WETH — an amount far larger in value
than the WETH actually owed for the trade.

## Exploit Strategy

Within a single `unlock` (flash-accounting session):

1. Swap `w` WETH → NITE.
2. Swap all the resulting NITE back → WETH.

Each such round-trip cycle:
- Restores the pool's NITE/WETH reserves back to baseline (no net NITE delta).
- Grows the attacker's WETH delta by roughly `1.47 × w` purely from the
  unbacked rebate, since two swaps in the cycle each mint a rebate credit.

Repeating this lets the attacker accumulate an arbitrarily large WETH credit
while keeping the NITE delta at exactly zero. The implementation stepped the
cycle size down (`10 → 1 → 0.3 ether`) to land the final accumulated WETH
delta safely inside the window `(99.5, 100)` — just under the vault's real
100 WETH balance, since `take()` requires the amount taken to exactly equal
the caller's accumulated delta.

After accumulating the delta, a final `take()` call withdraws it from the
vault's genuine balance, leaving the vault with roughly `0.45 WETH` —
well under the `1 ether` solve threshold.

## Proof of Concept

All logic was packaged into a single `Exploit.sol` contract deployed and
triggered in one transaction via a Python (`web3.py`) deploy/run script:

1. Deploy `Exploit`, pointed at the live `Vault`/`RewardHook`/pool addresses
   read from `Setup`.
2. Call `go()`, which opens one `unlock()` session and runs the stepped
   round-trip cycles described above, finishing with a single `take()`.
3. Read `weth.balanceOf(vault)` and `Setup.isSolved()` before and after.

**Result:**

| | WETH balance | `isSolved()` |
|---|---|---|
| Before | 100 | false |
| After | ~0.448 | **true** |

Gas used: ~1.34M — comfortably within a single transaction.

## Fix

The rebate should be computed and credited consistently in the *same* token
whose reserves back it (i.e., tie `rebate` to the output amount and actually
debit it from reserves, or reprice the input-token count into the output
token's value before crediting). The hook must never mint a credit in
`afterSwap` that isn't matched by an equivalent deduction from the pool's
real reserves.

## Flag

> ⚠️ **Note:** The CTF instance has since ended/expired. The flag string
> (`nite{...}`) was retrieved from the challenge's own "Flag" button after
> `isSolved()` returned `true` on-chain, but that exact value was not
> recorded in these notes before the instance was torn down, so it cannot be
> reproduced here. The on-chain proof above (balance drop + `isSolved() ==
> true`) is the evidence of a successful solve; the flag itself would need to
> be re-fetched from a live instance if the challenge is relaunched.

```
FLAG: nite{<value not recorded — see note above>}
```
