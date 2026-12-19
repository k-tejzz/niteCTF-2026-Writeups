# ANT Farm — Writeup

**CTF:** NITE CTF
**Category:** Cryptography
**Points:** 50 (187 solves)
**Author:** pin3apple07
**Flag:** `nite{y0ur_rn6_b3l0n65_70_7h3m}`

> *"2 bytes of uncertainty was never enough to keep NSA out of everything that follows"*

---

## TL;DR

The server uses a **Dual_EC_DRBG-style PRNG** on P-256 whose second point `Q` is chosen so that `t·Q = P` for a **tiny secret scalar `t`**. Because only 16 bits of each output are truncated, we can brute-force them, use `t` to recover the next internal state, and predict every later PRNG output. Those outputs are used both as the ephemeral key of a pairing-based key exchange (first half of the flag) and as part of the ECDSA nonce (second half of the flag). Predicting them breaks both.

---

## 1. Recon

The title ("ANT" = NSA's ANT catalog) and the description ("NSA", "bytes of uncertainty") point straight at **Dual_EC_DRBG**.

Connecting to the service (`remote(host, 1337, ssl=True)`) and collecting data from one session gave:

- `P`: the **same every time** — it is the standard P-256 generator `G`.
- `Q`: **fresh and random on every tap**, but on the same curve.
- Three truncated PRNG outputs `o0, o1, o2` (high bits only).
- A handshake: `G`, `B` and a 15-byte ciphertext `ct` (first half of the flag, `f1`).
- Two ECDSA signatures (their key `d2` is the second half of the flag, `f2`).

### PRNG model

```
state update : s_{i+1} = x(s_i · P)
output       : o_i     = x(s_i · Q)   with the low 16 bits truncated
```

This is textbook Dual_EC_DRBG. If an attacker knows `t` with `t·Q = P`, then from the full output point `R = s_i·Q`:

```
t · R = t · s_i · Q = s_i · P     →     s_{i+1} = x(t · R)
```

so a single output reveals the next state and the generator can be run forward forever.

---

## 2. Finding the backdoor

The first instinct was to solve `Q = d·G` (i.e. `d = dlog_G(Q)`). A baby-step/giant-step search up to `2^48` found nothing.

The key realisation is that the backdoor direction is the other one. By the standard Dual_EC convention `P = d·Q`, so the secret that matters is

```
t = dlog_Q(G)      (t·Q = G)
```

Running BSGS with **base `Q`** instead of base `G` found it quickly:

```
t = 809442
```

A tiny scalar, so the challenge author clearly generated `Q = t⁻¹·G` with small `t` on every tap.

---

## 3. Reconstructing the PRNG stream

1. **Brute-force the 16 truncated bits** of `o0`: for each candidate x-coordinate, lift to a curve point, compute `s_next = x(t·R)`, and check that the resulting chain reproduces the known truncated outputs `o1` and `o2`. Only the right candidate is consistent.
2. Having the correct state, step forward to predict `o3, o4, o5, o6, o7` (checked against the observed `o1`, `o2`).

---

## 4. First half of the flag (`f1`) — pairing key exchange

From the predicted outputs:

- `o4` → the secret `_a`
- `o5` → the ephemeral scalar `keph`

As a sanity check, `_a · G` reproduced the x-coordinate of the session's `G`, confirming `o4`/`o5` were recovered correctly.

The shared secret is a pairing value:

```
shared = e(B, warp(keph · G))
```

I implemented a **reduced Tate pairing over F_{p²}** and self-tested it (bilinearity holds and `u^ORD = 1`). The shared value is then hashed into an AES-CTR key, which decrypts the 15-byte ciphertext:

```
f1 = nite{y0ur_rn6_b
```

---

## 5. Second half of the flag (`f2`) — ECDSA with a biased nonce

The signing nonce is built from the secret key and a PRNG output:

```
k = ((d2 >> 100) << 236  +  (o >> 20))  mod n
```

With `o6` and `o7` now known, the nonces of the two signatures are each a known value plus `(d_top · 2^236)`, where `d_top = d2 >> 100`. Writing `d2 = d_top · 2^100 + d_low`, the ECDSA equation

```
s · k ≡ h + r · d2   (mod n)
```

becomes a **linear system in two unknowns** `(d_top, d_low)` mod `n` — one equation per signature. Solving it gives `d2`, and the first signature's `r` verifies the result. Converting `d2` to bytes:

```
f2 = 3l0n65_70_7h3m}
```

---

## 6. Flag

```
f1 || f2 = nite{y0ur_rn6_b  +  3l0n65_70_7h3m}
```

### `nite{y0ur_rn6_b3l0n65_70_7h3m}`

*("your rng belongs to them")*

---

## 7. Takeaways

- Dual_EC_DRBG is only secure if nobody knows the discrete log relating `P` and `Q`. Here that relation is a tiny number, which is the backdoor.
- Truncating 16 bits of the output is no defence: 65,536 candidates is trivial to brute-force.
- Leaking nonce structure (nonce depends on the private key and a predictable PRNG) is fatal for ECDSA even without any lattice work, because it collapses to linear algebra.
- Debugging lesson: when a discrete-log search fails, check the *other* direction (`dlog_Q(G)` vs `dlog_G(Q)`).

## Tools

Python (`pycryptodome`, `numpy`) — custom P-256 arithmetic, memory-light numpy BSGS, hand-rolled reduced Tate pairing over F_{p²}, and an ECDSA linear solver.
