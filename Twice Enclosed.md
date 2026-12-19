# Twice Enclosed — Cryptography (500)

> `ncat --ssl twiceenclosed.challsa.nitectf.com 1337`
> *Twice enclosed, twice the safer right?*
> Author: rico

**Flag:** `nite{1s_a_r3p3at3d_n0nc3_3v3n_a_n0nc3?}`

---

## TL;DR

The service nests two GHASH-based MACs (GMAC-style). The outer MAC's per-message
mask is `AES_k2(nonce2)` where **`nonce2 = tag1(message)`** is fully attacker-reachable
and *deterministic*. By querying and forging with the **same message**, the unknown
mask cancels and forgery reduces to knowing the second GHASH key `h2`.

`h2` (and the helper key `h1`) are recovered with linear algebra over `GF(2^128)`:

1. Recover `h1` from the 4-bit `tag1` leak using a GF(2) linear system.
2. Use `h1` to craft *colliding-`tag1`* message pairs so the outer mask cancels, which
   exposes `h2` via two field equations — solved with only a square-root and an inverse,
   **no polynomial root finding**.
3. Forge `tag2(MESSAGE, ...)` and get the flag.

Total: ~45 oracle queries, no brute force.

---

## The target

```python
MESSAGE = b"i'll ask nicely, please give me the flag"
T = 4

# GHASH over GF(2^128) (standard GCM reducer 0xe1<<120)
def ghash_message(h, data):
    blocks = to_blocks(pad16(data))
    blocks.append((len(data) * 8).to_bytes(16, 'big'))   # length block
    return ghash(h, blocks)

h1 = AES_k1(0);  h2 = AES_k2(0)          # two independent GHASH keys
mask1 = AES_k1(nonce1)                    # fixed secret mask

def tag1(message):
    return ghash_message(h1, message) ^ mask1

def tag2(message, nonce2):
    mask2 = AES_k2(nonce2)                # mask depends on nonce2
    return ghash_message(h2, message) ^ mask2
```

Menu:

* **query** `m` (with `m != MESSAGE`): prints the **top `T=4` bits** of
  `t1 = tag1(m)`, and the **full** `t2 = tag2(m, t1)` — note the nonce used is `t1` itself.
* **forge** `m`, `claimed`: sets `nonce2 = tag1(m)`, computes
  `real = tag2(MESSAGE, nonce2)`, and gives the flag iff `claimed == real`.

So the outer MAC is a GMAC where the *nonce is the inner tag of the same message*.

---

## Step 0 — The forgery identity (why we only need `h2`)

GHASH is `GF(2)`-linear in the message and the mask XORs in at the end, so a repeated
mask cancels. The nonce feeding `mask2` is `tag1(m)`, which is **deterministic**. Hence:

* **Query** `m` → `t2(m) = GHASH(h2, m) ⊕ AES_k2(tag1(m))`
* **Forge** with the **same** `m` → `nonce2 = tag1(m)` (identical!), so
  `real = GHASH(h2, MESSAGE) ⊕ AES_k2(tag1(m))`

The `AES_k2(tag1(m))` term is identical in both. Subtracting:

```
claimed = t2(m) ⊕ GHASH(h2, m) ⊕ GHASH(h2, MESSAGE)
```

This is a valid forgery **as soon as we know `h2`** — the secret mask, `k2`, `mask1`,
`nonce1` never need to be recovered. This is the "repeated nonce" the flag jokes about.

---

## Step 1 — Recover `h1` from the 4-bit leak

For a single 16-byte block `m`, with length block `L = 128`:

```
tag1(m) = m·h1^2 ⊕ 128·h1 ⊕ mask1  =  m·X ⊕ C      (X = h1^2, C constant)
```

Multiplication by a fixed field element is `GF(2)`-linear, so for two queries the
constant `C` cancels:

```
tag1(m_i) ⊕ tag1(m_0) = (m_i ⊕ m_0)·X
```

We only see the **top 4 bits** of each `tag1`, but XOR is bitwise, so the top 4 bits of
the left side equal the XOR of the two leaks. Each query therefore yields **4 linear
equations** (bits 127..124) in the 128 unknown bits of `X`:

* Column `j` of the "multiply by `d = m_i ⊕ m_0`" matrix is `gf128_mul(d, 1<<j)`.
* Row for output bit `p`: coefficient of `X_j` is `(gf128_mul(d,1<<j) >> p) & 1`.
* RHS = `((leak_i >> (p-124)) & 1) ^ ((leak_0 >> (p-124)) & 1)`.

About `128/4 ≈ 32` queries (take ~40 for full rank) and a Gaussian elimination over
`GF(2)` give `X = h1^2`. Since squaring is a bijection on `GF(2^128)`,
`h1 = sqrt(X) = X^(2^127)` is unique.

> We never need `mask1`: for the collisions below, both messages share a length so the
> length block *and* `mask1` cancel. Only `h1` is required.

---

## Step 2 — Recover `h2` via colliding `tag1` (no root finding)

With `h1` known we can force two distinct messages of equal length to share the same
`tag1` (⇒ same `nonce2` ⇒ same `mask2`, which cancels in the `t2` difference).

**Quadratic piece `Q` — 2-block pair.** For `m = A‖B`,
`GHASH(h1,·)` differs by `ΔA·h1^3 ⊕ ΔB·h1^2`; setting `ΔB = ΔA·h1` makes `tag1` equal.
Then:

```
Δt2 = ΔA·h2^3 ⊕ ΔB·h2^2 = ΔA·h2^2·(h2 ⊕ h1)
=>   Q := Δt2 · ΔA^{-1} = h2^2·(h2 ⊕ h1)
```

**Square piece `P` → `R` — 3-block pair.** For `m = A‖B‖C`, vary only `A`
(`ΔB = 0`) and set `ΔC = ΔA·h1^2` to keep `tag1` fixed. Then:

```
Δt2 = ΔA·h2^4 ⊕ ΔC·h2^2 = ΔA·h2^2·(h2^2 ⊕ h1^2) = ΔA·(h2·(h2⊕h1))^2
=>   P := Δt2 · ΔA^{-1} = (h2·(h2⊕h1))^2
=>   R := sqrt(P)       = h2·(h2 ⊕ h1)
```

**Divide:**

```
h2 = Q · R^{-1} = [h2^2(h2⊕h1)] · [h2(h2⊕h1)]^{-1}
```

Clean field division — just one square root and one inverse (both via `gf128_mul`
exponentiation), no degree-3 root solving. Four queries total (two pairs).

Self-check: verify `h2^2·(h2 ⊕ h1) == Q`.

---

## Step 3 — Forge

Pick any single-block `m != MESSAGE`, query it to get `t2(m)`, then:

```
claimed = t2(m) ⊕ ghash_message(h2, m) ⊕ ghash_message(h2, MESSAGE)
```

Send `forge(m, claimed)` → flag.

```
[+] recovered h1 after 41 queries: ecd315ae308b25a1593280e5f589fc64
[+] recovered h2: fa23c44aa0805470d5ebf40aa70875cb  (selfcheck OK)
[FLAG] nite{1s_a_r3p3at3d_n0nc3_3v3n_a_n0nc3?}
```

---

## Root cause

GMAC is only secure when the **nonce never repeats** for a key. Here the outer MAC's
nonce is a *deterministic function of the message*, so the same message always reuses the
same nonce. That turns the mask into a cancellable constant and collapses the scheme to
plain GHASH key recovery — polynomial MACs offer no protection against a known key.

---

## Solver

```python
import secrets as _sec

MESSAGE = b"i'll ask nicely, please give me the flag"
T = 4

def gf128_mul(x, y):
    R = 0xe1 << 120
    z = 0; v = y
    for i in range(128):
        if (x >> (127 - i)) & 1: z ^= v
        v = (v >> 1) ^ R if v & 1 else v >> 1
    return z

ONE = 1 << 127                                   # identity in this convention
def gf_pow(b, e):
    r = ONE
    while e:
        if e & 1: r = gf128_mul(r, b)
        b = gf128_mul(b, b); e >>= 1
    return r
gf_inv  = lambda x: gf_pow(x, (1 << 128) - 2)
gf_sqrt = lambda x: gf_pow(x, 1 << 127)

def to_blocks(d): return [d[i:i+16] for i in range(0, len(d), 16)]
def pad16(d):     return d + b'\x00' * (-len(d) % 16)
def ghash(h, bl):
    y = 0
    for b in bl: y = gf128_mul(y ^ int.from_bytes(b, 'big'), h)
    return y
def ghash_message(h, d):
    return ghash(h, to_blocks(pad16(d)) + [(len(d) * 8).to_bytes(16, 'big')])
def i2b(x): return x.to_bytes(16, 'big')

def solve_gf2(eqs, ncols=128):
    piv = {}
    for m, r in eqs:
        while m:
            c = (m & -m).bit_length() - 1
            if c in piv: pm, pr = piv[c]; m ^= pm; r ^= pr
            else: piv[c] = (m, r); break
    if len(piv) < ncols: return None
    for c in sorted(piv):
        m, r = piv[c]
        for c2 in list(piv):
            if c2 != c:
                m2, r2 = piv[c2]
                if (m2 >> c) & 1: piv[c2] = (m2 ^ m, r2 ^ r)
    x = 0
    for c, (m, r) in piv.items():
        if r: x |= 1 << c
    return x

from pwn import remote
io = remote('twiceenclosed.challsa.nitectf.com', 1337, ssl=True)
io.recvuntil(b'>> ')
def query(msg):
    io.sendline(b'1'); io.recvuntil(b'hex >> '); io.sendline(msg.hex().encode())
    top4 = int(io.recvline().strip(), 16); t2 = int(io.recvline().strip(), 16)
    io.recvuntil(b'>> ')
    return top4, t2
def forge(msg, claimed):
    io.sendline(b'2'); io.recvuntil(b'message hex >> '); io.sendline(msg.hex().encode())
    io.recvuntil(b'claimed tag2 hex >> '); io.sendline(format(claimed, 'x').encode())
    if b'here is your flag' in io.recvline(): return io.recvline().strip().decode()
    return None

# --- Step 1: recover h1 (X = h1^2) from 4-bit tag1 leaks ---
m0 = _sec.randbits(128); obs0, _ = query(i2b(m0)); eqs = []; X = None; n = 0
while X is None:
    n += 1
    mi = _sec.randbits(128)
    if i2b(mi) == MESSAGE: continue
    obsi, _ = query(i2b(mi)); d = mi ^ m0
    cols = [gf128_mul(d, 1 << j) for j in range(128)]
    for p in (127, 126, 125, 124):
        mask = sum((1 << j) for j in range(128) if (cols[j] >> p) & 1)
        eqs.append((mask, ((obsi >> (p-124)) & 1) ^ ((obs0 >> (p-124)) & 1)))
    if n >= 40 and n % 5 == 0: X = solve_gf2(eqs)
h1 = gf_sqrt(X)

# --- Step 2: recover h2 ---
dA = _sec.randbits(128) | 1
A0, B0 = _sec.randbits(128), _sec.randbits(128)
_, t0 = query(i2b(A0) + i2b(B0))
_, t1 = query(i2b(A0 ^ dA) + i2b(B0 ^ gf128_mul(dA, h1)))
Q = gf128_mul(t0 ^ t1, gf_inv(dA))                       # h2^2 (h2^h1)

h1sq = gf128_mul(h1, h1); dA = _sec.randbits(128) | 1
A0, B0, C0 = (_sec.randbits(128) for _ in range(3))
_, t0 = query(i2b(A0) + i2b(B0) + i2b(C0))
_, t1 = query(i2b(A0 ^ dA) + i2b(B0) + i2b(C0 ^ gf128_mul(dA, h1sq)))
R = gf_sqrt(gf128_mul(t0 ^ t1, gf_inv(dA)))              # h2 (h2^h1)
h2 = gf128_mul(Q, gf_inv(R))
assert gf128_mul(gf128_mul(h2, h2), h2 ^ h1) == Q

# --- Step 3: forge ---
m = i2b(_sec.randbits(128)); _, t2m = query(m)
claimed = t2m ^ ghash_message(h2, m) ^ ghash_message(h2, MESSAGE)
print(forge(m, claimed))
```
