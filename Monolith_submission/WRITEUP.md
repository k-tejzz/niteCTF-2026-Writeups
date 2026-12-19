# Monolith — Writeup

**Category:** Cryptography / Reverse Engineering · **Points:** 465 · **Author:** goosbo
**Flag:** `nite{2ba87cda024ebde7d61c00e402f00280}`

## Summary

The handout has a world generator (`worldgen`), a `viewer`, and a generated world (`chal.wrld`). We need the 128-bit seed that produced the world.

Every feature has its own PRNG stream. Normally the stream's starting state is a SipHash of the seed, but one structure type (the "well") skips the hash and starts from `seed ^ salt`. That stream is a 128-bit LCG modulo 2^128 − 159, and each placed well shows the low 4 bits of one LCG state in its shape. The world has 44 wells, so we can read 176 bits of output. A lattice attack (a hidden number problem) recovers the LCG state, and from it the seed.

Running `worldgen` with the recovered seed reproduces `chal.wrld` exactly (after decompression).

Tools used: Ghidra headless (`extra/Decomp.java`), Python 3, and fpylll.

## 1. World file format

The writer is `FUN_00404860`. A `.wrld` file is a little-endian u32 (the uncompressed length) followed by a zlib stream. The decompressed data is:

| Offset  | Size          | Contents |
|---------|---------------|----------|
| 0x00000 | 512×512 bytes | Height map (surface y per column) |
| 0x40000 | 512×512 bytes | Top block id per column |
| 0x80000 | 4 bytes       | n, the number of sparse block overrides |
| 0x80004 | n × 5 bytes   | u32 key = (z·512 + x)·96 + y, then u8 block id (0 = air) |

Structures are drawn into the override list, so their exact 3D shape can be read back from the file.

## 2. PRNG design

- `FUN_00402280` is SipHash-128 (the constants spell `somepseudorandomlygeneratedbytes`, and v1 is XORed with 0xee). It takes a 128-bit key, a two-word message, and a variable number of finalization rounds.
- `FUN_00402530(seed_lo, seed_hi, salt, rounds)` creates a stream: `s0 = SipHash(seed, (salt, 0), d=(rounds*4)&0xc) mod p`, where p = 2^128 − 159.
- `FUN_004025a0` steps the stream: `s = (A·s + C) mod p`, where
  - A = `0x2d358dccaa6c78a5_9b6e5d1f3a7c4b21`
  - C = `0x14057b7ef767814f_5851f42d4c957f2d`
- `FUN_00402720` produces output: it steps the LCG, then returns `SipHash(s, (salt, counter), 4)`.

## 3. The bug: one stream skips SipHash

```
402530: lea  r8d,[rcx*4]
        and  r8d,0xc
        jne  402590          ; -> SipHash(seed, salt)
        ; else: state = (seed_lo ^ salt, seed_hi)
        call 404df0          ; 128-bit mod p
```

When `rounds % 4 == 0`, the starting state is just the seed XORed with the salt. `FUN_00401ae0` places structures using the table at `0x405700` (5 entries of 0x28 bytes each):

| Block          | Salt               | Rounds | Flags | Attempts | Max placed |
|----------------|--------------------|--------|-------|----------|------------|
| 0x10           | 0x3f82a1c4d90e7b13 | 2      | 9     | 81       | 81         |
| 0x11           | 0xc1e74a9205b83f6d | 3      | 0xa   | 180      | 48         |
| 0x07           | 0x4a19d83b7c2e6055 | 1      | 2     | 220      | 80         |
| **0x12 (well)**| **0x9b4c2e17a083d5f1** | **4** | 9  | 81       | 44         |
| 0x0d           | 0x8d04f621e3a91c77 | 2      | 4     | 360      | 32         |

So for wells, `s0 = ((seed_hi << 64) | (seed_lo ^ 0x9b4c2e17a083d5f1)) mod p`.

## 4. The leak: each well shows 4 bits of state

- **Positions are known.** Flag bit 0 puts wells on a fixed 9×9 grid. Attempt k goes to:
  ```
  h = mix32(0x72a4d63b + k*0x9e3779b9)   # x^=x>>16; *0x7feb352d; x^=x>>15; *0x846ca68b; x^=x>>16
  x = (k%9)*56 + 12 + (h & 31)
  z = (k/9)*56 + 12 + ((h>>8) & 31)
  ```
- **The state is stepped once per attempt**, whether or not the well is placed.
- **The metadata is raw LCG output.** Flag bit 3 is set, so `meta = s_{k+1} & 0xf`.
- **The shape encodes the metadata.** The builder (`FUN_00402b60`, block 0x12 branch) draws, with h = the height map value at the well:
  - a 3×3 base of block 0xf at y = h+1;
  - a ring at y = h+2 with one air gap at direction `m & 3`, where 0..3 = (0,−1), (1,0), (0,1), (−1,0);
  - a centre pillar of 0xf that is `3 + ((m>>2)&3)` blocks tall, starting at y = h+2.

`chal.wrld` has 44 wells, the maximum the table allows. That gives 44 known 4-bit values at known step indices.

## 5. Lattice attack

Write `s_j = a_j·s0 + c_j (mod p)` and `s_{j_i} = 16·y_i + b_i`, with `y_i < 2^124`. Using the first sample to eliminate s0 gives:

```
y_i ≡ λ_i·y_0 + μ_i (mod p)
λ_i = a_{j_i} / a_{j_0}
μ_i = 16^{-1}·(λ_i(b_0 − c_{j_0}) + c_{j_i} − b_i)
```

Centre the unknowns (z_i = y_i − 2^123) and build the embedding lattice:

```
[ 1   λ_1  ...  λ_{m-1}   0 ]
[ 0   p    ...  0         0 ]
[        ...  p             ]
[ 0   μ'_1 ...  μ'_{m-1}  K ]     μ'_i = λ_i·K + μ_i − K,  K = 2^123
```

BKZ-20 finds the short vector (z_0, …, z_{m−1}, K) in about a second. From it:

1. Compute s0, then check it against all 44 leaks.
2. Undo the salt: `seed_hi = s0 >> 64` and `seed_lo = (s0 & (2^64−1)) ^ salt`.

The result is seed_hi = `2ba87cda024ebde7` and seed_lo = `d61c00e402f00280`. `worldgen` takes the seed as hi‖lo hex.

## 6. Running the solve

```
pip install fpylll cysignals
python3 parse.py chal.wrld leak.json     # -> 44 wells
python3 solve.py leak.json               # -> nite{2ba87cda024ebde7d61c00e402f00280}
```

## 7. Verification

- **Known seed:** a world generated with seed `00112233445566778899aabbccddeeff` gives the same seed back through this pipeline.
- **Challenge world:** `./worldgen 2ba87cda024ebde7d61c00e402f00280 out.wrld` produces data identical to `chal.wrld` after zlib decompression. Only the compressed bytes differ, because of the zlib build.

## Files

- `parse.py` reads the leaked bits from the wells in a `.wrld` file.
- `solve.py` runs the lattice attack and prints the flag.
- `extra/Decomp.java` is the Ghidra headless post-script used to decompile `worldgen` and `viewer`:
  `analyzeHeadless <proj_dir> p -import worldgen -scriptPath extra -postScript Decomp.java -deleteProject`
