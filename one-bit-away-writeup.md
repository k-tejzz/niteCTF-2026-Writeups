# One Bit Away: Writeup

**CTF:** NiteCTF
**Category:** Cryptography
**Points:** 50
**Solves:** 178
**Author:** ryd3r
**Remote:** `ncat --ssl onebitaway.challsa.nitectf.com 1337`

**Flag:** `nite{l3nstr4_l0v4sz_4nd_schn0rr_w4lk3d_s0_g6k_c0uld_run}`

---

## Challenge Description

> i think i broke lattices, i just can't tell you yet.

The server hides a secret value `s0` (a 90-bit prime). It generates a sequence of LCG states

```
s_{j+1} = a * s_j + b  (mod n)
```

and publishes, for each state, its "commitment" in the exponent of a generator `g` modulo a 2048-bit safe prime `p`:

```
h_j = g^{s_j} mod p
```

The goal is to recover `s0` and submit it to the server within the time limit (60 seconds).

## Key Observations

1. **Discrete log is infeasible.** `p` is a 2048-bit safe prime (`p - 1 = 2q` with `q` prime), so we cannot recover `s_j` from `h_j = g^{s_j}` directly (no Pohlig-Hellman shortcut).
2. **The states are linearly related.** Because the generator is an LCG with known `a`, `b`, `n`, every state can be written in terms of the first one:

   ```
   s_j ≡ a^j * s_1 + B_j  (mod n)
   ```

   where `B_j` is a publicly computable constant.
3. **The exponent arithmetic is "almost" modular.** We know `s_j` only modulo `n`, but the commitments live in the exponent of `g`, and exponents combine over the *integers*, not mod `n`. That gap is small enough to brute-force.

## Solution

### Step 1: Find short relations with LLL

We want integer vectors `c = (c_1, ..., c_k)` with very small entries such that

```
Σ c_j * a^j ≡ 0  (mod n)
```

This is a classic short-vector problem. Build the standard lattice from the `a^j` values and `n`, then run LLL. Taking 12 reduced vectors gives 12 independent relations, each with coefficients around `2^8`.

For any such `c`, the `s_1` terms cancel modulo `n`:

```
Σ c_j * s_j ≡ Σ c_j * B_j  (mod n)
```

The right-hand side is fully known. Call it `C`.

### Step 2: Lift the relation to the integers using the exponents

Over the integers, the sum is not exactly `C`. It is

```
Σ c_j * s_j = C + m * n
```

for some **small unknown integer** `m`. Since the `c_j` are tiny and each `s_j < n`, `|m|` is bounded by roughly `Σ|c_j|`, i.e. only a few thousand possibilities.

The commitments let us test each guess, because

```
∏ h_j^{c_j} mod p  =  g^{Σ c_j * s_j} mod p  =  g^{C + m*n} mod p
```

The left side is computable from public data. The right side is computable for any candidate `m`. We try each small `m` until both sides match, which reveals the **exact integer value** of `Σ c_j * s_j`.

### Step 3: Solve the linear system

Repeating Step 2 for all 12 short vectors gives 12 independent exact integer equations in the unknowns `s_1, ..., s_12`. This is plain linear algebra over the rationals/integers, and it recovers every `s_j` exactly.

### Step 4: Recover `s0`

Invert one LCG step:

```
s0 = (s_1 - b) * a^{-1}  (mod n)
```

Because of the modular reduction, the correct value may need `n` added to it until it is the expected 90-bit prime. Submitting `s0` to the server returns the flag.

## Implementation Notes

- `fpylll` could not be installed in the sandbox, so I wrote a small **pure-Python LLL**. The lattice only has about 13 dimensions, so this is fast enough.
- `sympy` is used for the prime helpers (primality checks).
- The solver runs locally in about **12 seconds**, well under the 60-second server limit.

## Takeaway

Hiding LCG outputs behind `g^s` looks safe because discrete log is hard, but the structure leaks:

- LLL finds small integer combinations that cancel the unknown seed mod `n`.
- The exponent group lets us verify the remaining small ambiguity `m` by brute force, turning a modular relation into an exact integer one.
- With enough exact linear equations, the whole state falls out.

The flag nods to the tools used: **Lenstra-Lenstra-Lovász** (LLL) for the lattice reduction and **Schnorr** for the block-reduction lineage behind it.

**Flag:** `nite{l3nstr4_l0v4sz_4nd_schn0rr_w4lk3d_s0_g6k_c0uld_run}`
