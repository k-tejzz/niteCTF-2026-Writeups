# Broken Rom: Writeup

**Category:** Reverse Engineering | **Points:** 500 | **Author:** kmadscientist
**Flag:** `nite{Bru71n_4w4y}`

> *Someone broke my rom. Thankfully they left behind the tool they used. Can you fix it? I might give you something good if you succeed.*
> `encflag` has a length of 17 bytes. `flag.sha256` is the SHA-256 of the flag (no trailing newline).

## Summary

The challenge is three puzzles stacked on each other:

1. Undo the corruption that `corrupt` applied to the ROM.
2. Work out what the repaired ROM does (it encrypts `flag.txt` into `encflag`).
3. Reverse that encryption using only what the corruption leaks about `encflag`.

The key observations:

- `corrupt` derives all of its masks from `encflag`, but never touches the 510-byte ROM header.
- The VM uses that header for an integrity check, and it leaks the low 4 bits of every original code byte.
- That shrinks the 17-byte search to about 2.9 x 10^12 candidates, which is brute-forceable.
- The repaired ROM seeds its cipher from `time()`, which is only 32 bits and can be brute-forced.
- `flag.sha256` picks the right flag out of the 240 remaining candidates.

## Files

| File | Purpose |
|---|---|
| `brokenrom.nte` | the broken ROM (1570 bytes) |
| `corrupt` | the tool that broke it: `corrupt <input_rom> <encflag_file> <output_rom>` |
| `vm` | the virtual machine that runs ROMs |
| `flag.sha256` | SHA-256 of the flag |

Both binaries link against `libcrypto.so.4` (OpenSSL 4), which was not installed. They only use `SHA256`, so a tiny shim library exporting `SHA256@OPENSSL_4.0.0` and forwarding to `libcrypto.so.3` was enough to run them.

## 1. ROM format

| Offset | Size | Field |
|---|---|---|
| 0 | 4 | magic `nite` |
| 4 | 32 | SHA-256 of the original code |
| 36 | 510 | header A (integrity data) |
| 546 | 4 | key (`nite`), seeds the VM's decode tables |
| 550 | 1020 | code B: 340 instructions of 3 bytes each |

## 2. What `corrupt` does

`corrupt` first checks that the SHA-256 of the code matches the stored hash, so it only accepts the original ROM. It then XORs a mask into every code byte. Every mask comes from a function `f(x)`:

```python
def f(x):
    return (1 << ((2 * x) & 6)) ^ (1 << ((x >> 2) & 7)) ^ (1 << (x >> 5))
```

It always sets either 1 or 3 bits, so it has only **60 distinct outputs** and is not invertible (about 4 inputs map to each output).

The masks come in two phases:

- **Bytes 0 to 16:** `m[i] = f(encflag[i])` and `B[i] ^= m[i]`. This is where the 17-byte length of `encflag` comes from.
- **Bytes 17 to 1019:** the 17 masks are hashed with FNV-1a (64-bit) into `h`. Four splitmix64 outputs from `h` give `s0..s3`, which seed a PCG64 generator:
  - state = `s0:s1` (hi:lo), increment = `s2:(s3|1)`
  - multiplier = `0x2360ed051fc65da44385df649fccf645`
  - for each byte: output = XSL-RR of the old state, `rotr(hi ^ lo, hi >> 58)`; `y = (out >> 32) & 0xff`; `B[i] ^= f(y)`

So the whole corruption depends on a 64-bit seed that comes from the unknown `encflag`. Brute-forcing 2^64 directly is not possible.

## 3. The weakness: the header

`vm` checks ROM integrity twice. The first check is the SHA-256. The second (function at `0x402849`) uses the 510-byte header, which `corrupt` never modifies:

```
delta[j] = B[j]            for j < 3
delta[j] = B[j] ^ B[j-3]   for j >= 3
header A = low nibble of every delta[j], packed two per byte (low nibble first)
```

Unpacking the header and undoing the delta gives the **low 4 bits of every original code byte**:

```python
nib = [n for b in A for n in (b & 15, b >> 4)]
low = []
for j in range(1020):
    low.append(nib[j] if j < 3 else nib[j] ^ low[j-3])
diff = [(B[j] & 15) ^ low[j] for j in range(1020)]   # low nibble of each mask
```

This gives the low nibble of every mask that `corrupt` applied:

- **First 17 masks:** only outputs of `f` whose low nibble equals `diff[i]` are possible. That leaves 1 to 8 options per position (for example, position 7 has `diff = 0xd` and only `0x0d` fits), about **2.9 x 10^12 combinations** in total.
- **Remaining 1003 masks:** every known low nibble is a free check that the correct seed must pass.

## 4. Brute-forcing the masks

Depth-first search over the candidate masks, updating the FNV hash incrementally. At each complete candidate, seed PCG64 and compare `f(y) & 15` against `diff[17..]`. A wrong candidate survives each byte with probability of roughly 1 in 6, so it is almost always rejected after one or two outputs. A candidate that matches 48 bytes in a row is accepted.

```c
static int check(uint64_t h) {
    uint64_t s = h, s0 = sm(&s), s1 = sm(&s), s2 = sm(&s), s3 = sm(&s);
    /* seed PCG64, then for each output compare (f(y) & 15) with diff[17+k] */
    ...
}
```

The checker was validated first by running the real `corrupt` on a self-made ROM with a known key. It accepted the true masks and rejected a version with one bit changed. The search is written in C with OpenMP, split across the first three positions. On 5 cores it found the answer in under 2 minutes:

```
masks = 02 10 64 70 80 8c 31 0d 51 54 31 0d c2 62 61 01 70
```

Replaying the full PCG stream and XORing all 1020 masks back out gives code whose SHA-256 matches the stored hash. The ROM passes both VM integrity checks.

## 5. The VM

Each instruction is 3 bytes: `[op, a, b]`. The bytes have no fixed meaning:

- **Shuffled decode tables.** Three 256-byte permutations (opcode, register, immediate) are built with a Fisher-Yates shuffle driven by an LCG (`x = x * 0x5851f42d4c957f2d + 0x14057b7ef767814f`, `j = (x >> 32) % (i+1)`). The first seed is the 4-byte key in the ROM. After every instruction the roles of the three tables rotate through all 6 orderings, and the tables are reshuffled from the running LCG every 6 instructions. The same byte therefore decodes differently depending on when it is reached, so static disassembly is useless.
- **Jumps.** A jump is `[op, cond, reg]`. `cond` is used raw as a mask on the flags (0 = always). `cmp` sets 2 for less, 8 for greater and 5 for equal. The target is `pc + reg` (sign-extended), and the VM exits if it is out of range. The 8 bytes after a jump hold the LCG state the target's block needs. On a taken jump the VM loads them as the new seed, rebuilds the tables, and sets the rotation to `target % 6`. On a not-taken jump it does `pc += 4` and rotates 4 times, so the decoder stays in sync.
- **Registers.** `r0` to `r5` are bytes, `r6` to `r11` are overlapping 16/24/48-bit views over them, `r12` is the file slot, `r13` the flags, `r14` the stack pointer and `r15` the PC.
- **Memory.** 256 bytes, with the stack growing down from `0xff`.
- **Opcodes (16).** mov imm, mov reg, shift, load, store, push, push imm, pop, add, inc, dec, mul, xor, signed cmp, conditional jump, syscall.
- **Syscalls.** open, read, write, close, srand, rand, exit, time.
- **Anti-debug.** The VM checks `TracerPid` in `/proc/self/status` and does a double `ptrace(TRACEME)`. If it thinks it is traced, it silently rotates the tables one extra time and everything after that decodes as garbage.

Because of this, a Python emulator was written instead of using a debugger. It was verified against the real `vm` with `time()` pinned through an `LD_PRELOAD` hook, and the outputs were byte-for-byte identical.

## 6. What the repaired ROM does

Tracing the repaired ROM in the emulator shows that it encrypts `flag.txt` into `encflag`, so the `encflag` that `corrupt` used as its key is the encrypted flag itself:

1. `t = time()`. The 4 bytes are shuffled and XORed with `nite`:
   `seed = (t2^0x69) | (t0^0x65)<<8 | (t3^0x6e)<<16 | (t1^0x74)<<24`, then `srand(seed)`.
2. Build a 65-byte table: `T[k] = byte (k % 4) of (s_k >> 32)`, for k = 0..64, with `s_k = s_{k-1} * 0x5851f42d4c957f2d + 0x14057b7ef767814f`.
3. Open `flag.txt` and `encflag`, read up to 60 bytes.
4. Map each character to an index: `A-Z` -> 0..25, `a-z` -> 26..51, `0-9` -> 52..61, `_` -> 62, `{` -> 63, anything else (such as `}`) -> 64.
5. XOR chain: `enc[i] = T[idx(flag[i])] ^ enc[i-1]`, with `enc[-1] = 0`. The result is written to `encflag`.

## 7. Recovering the flag

We never see `encflag`, but from step 4 we know `f(encflag[i]) = masks[i]` for all 17 bytes. Since `f` is not invertible, the search runs forwards: guess a timestamp and flag, encrypt, and check that `f(enc[i]) == masks[i]` at every position.

For every 32-bit timestamp `t`:

1. Build `T` (an LCG jump-ahead makes each entry a single multiply).
2. Check the known prefix `nite{`. This kills almost every `t` immediately.
3. For survivors, search the 11 inner characters, keeping only those where `f(enc[i]) == masks[i]`, and fix `}` as the last character.

The full 2^32 sweep takes about 12 seconds on 5 cores. Exactly one timestamp survives:

```
t = 1795326274
```

It leaves 240 candidate flags (because `f` has collisions), and exactly one matches `flag.sha256`:

```
nite{Bru71n_4w4y}
```

## 8. Solve script

`solve.py` runs the whole attack end to end. It needs `gcc` with OpenMP, because the two brute-force loops are generated as C and compiled on the fly. It does not need the challenge's `vm` or `corrupt` binaries.

```
$ python3 solve.py brokenrom.nte flag.sha256
...
nite{Bru71n_4w4y}
```

Steps it performs:

1. Read the header and recover the low nibbles of every original code byte.
2. Brute-force the 17 masks and keep the candidate whose repaired code matches the stored SHA-256 (writes `fixed.nte`).
3. Sweep all 2^32 timestamps with the `nite{` / `}` constraints, then pick the candidate matching `flag.sha256`.

It takes about 40 seconds on 5 cores. The mask search is faster here because the correct masks happen to come up early in the search order. The worst case on another ROM would be around an hour, while the time sweep takes about 12 seconds regardless.

The full script follows.

### solve.py

```python
#!/usr/bin/env python3
"""
Broken Rom (nite CTF) - solve script

usage: python3 solve.py [brokenrom.nte] [flag.sha256]
needs: gcc with OpenMP (heavy brute-force loops are generated as C and compiled)

ROM layout (1570 bytes):
    "nite" | sha256(code) [32] | header A [510] | key [4] | code B [1020]

corrupt(rom, encflag):
    m_i   = f(encflag[i])                       f(x) = 1<<(2x&6) ^ 1<<((x>>2)&7) ^ 1<<(x>>5)
    B[i] ^= m_i                for i < 17
    h     = FNV-1a-64(m_0..m_16)
    PCG64 (XSL-RR, 128-bit LCG) seeded via 4x splitmix64(h)
    B[i] ^= f(byte 4 of output) for i >= 17

Weakness: header A is untouched and stores the low nibbles of
    B[j] ^ B[j-3]   (the VM's own integrity check)
so the low nibble of every original code byte is known. That leaves ~2.9e12
mask combinations for the 17 direct bytes, each cheaply checked against the
known low nibbles of the PCG-masked bytes.

The repaired VM program encrypts flag.txt -> encflag:
    seed = time() with bytes shuffled, XOR "nite"
    T[k] = byte (k%4) of (s_k >> 32),  s_k = s_{k-1}*0x5851f42d4c957f2d + 0x14057b7ef767814f
    idx  = A-Z:0-25, a-z:26-51, 0-9:52-61, '_':62, '{':63, else:64
    enc[i] = T[idx(flag[i])] ^ enc[i-1]
We know f(enc[i]) = m_i, so brute-force the 32-bit time and filter with sha256.
"""
import hashlib, os, subprocess, sys, tempfile

ROM = sys.argv[1] if len(sys.argv) > 1 else "brokenrom.nte"
SHAF = sys.argv[2] if len(sys.argv) > 2 else "flag.sha256"
M64 = (1 << 64) - 1


def f(x):
    return (1 << ((2 * x) & 6)) ^ (1 << ((x >> 2) & 7)) ^ (1 << (x >> 5))


# ---------------------------------------------------------------- stage 1
rom = bytearray(open(ROM, "rb").read())
size = len(rom)
code_len = (2 * size - 80) // 3          # same arithmetic as the binaries
hdr_len = code_len // 2
assert rom[:4] == b"nite" and 4 + 32 + hdr_len + 4 + code_len == size
code_hash = bytes(rom[4:36])
A = rom[36:36 + hdr_len]
code_off = 36 + hdr_len + 4
B = rom[code_off:]

nib = []
for b in A:
    nib += [b & 15, b >> 4]
low = [0] * code_len
for j in range(code_len):
    low[j] = nib[j] if j < 3 else nib[j] ^ low[j - 3]
diff = [(B[j] & 15) ^ low[j] for j in range(code_len)]   # low nibble of each mask
masks_set = sorted({f(x) for x in range(256)})
print("[*] recovered low nibbles of the code from the header")

MASK_C = r"""
#include <stdio.h>
#include <stdint.h>
typedef unsigned __int128 u128;
static const unsigned char DIFF[%(n)d] = {%(diff)s};
static const unsigned char MS[%(nm)d] = {%(ms)s};
static int ncand[17]; static uint8_t cand[17][16], lowf[256];
static uint8_t cur[17];
#pragma omp threadprivate(cur)
static inline uint64_t sm(uint64_t *s){uint64_t z=(*s+=0x9e3779b97f4a7c15ULL);
  z=(z^(z>>30))*0xbf58476d1ce4e5b9ULL; z=(z^(z>>27))*0x94d049bb133111ebULL; return z^(z>>31);}
static int check(uint64_t h){
  uint64_t s=h, s0=sm(&s), s1=sm(&s), s2=sm(&s), s3=sm(&s);
  u128 st=((u128)s0<<64)|s1, inc=((u128)s2<<64)|(s3|1);
  const u128 M=((u128)0x2360ed051fc65da4ULL<<64)|0x4385df649fccf645ULL;
  for(int j=17;j<17+48;j++){
    uint64_t hi=st>>64, lo=(uint64_t)st; st=st*M+inc;
    uint64_t x=hi^lo; unsigned r=hi>>58; x=(x>>r)|(x<<((64-r)&63));
    if(lowf[(uint8_t)(x>>32)]!=DIFF[j]) return 0;
  }
  return 1;
}
static void dfs(int i,uint64_t h){
  if(i==17){ if(check(h)){
    #pragma omp critical
    { for(int k=0;k<17;k++) printf("%%02x",cur[k]); printf("\n"); fflush(stdout); } }
    return; }
  for(int c=0;c<ncand[i];c++){ cur[i]=cand[i][c]; dfs(i+1,(h^cand[i][c])*0x100000001b3ULL); }
}
int main(void){
  for(int x=0;x<256;x++) lowf[x]=((1u<<((2*x)&6))^(1u<<((x>>2)&7))^(1u<<(x>>5)))&15;
  for(int i=0;i<17;i++) for(int k=0;k<%(nm)d;k++) if((MS[k]&15)==DIFF[i]) cand[i][ncand[i]++]=MS[k];
  int n0=ncand[0],n1=ncand[1],n2=ncand[2];
  #pragma omp parallel for schedule(dynamic,1)
  for(int t=0;t<n0*n1*n2;t++){
    cur[0]=cand[0][t/(n1*n2)]; cur[1]=cand[1][(t/n2)%%n1]; cur[2]=cand[2][t%%n2];
    uint64_t h=0xcbf29ce484222325ULL;
    for(int k=0;k<3;k++) h=(h^cur[k])*0x100000001b3ULL;
    dfs(3,h);
  }
  return 0;
}
"""

TIME_C = r"""
#include <stdio.h>
#include <stdint.h>
#include <string.h>
static const uint8_t MK[17] = {%(mk)s};
static const char AL[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_{}";
static uint64_t Ak[65], Ck[65]; static uint8_t Fv[256];
static uint8_t T[65]; static char fl[18];
#pragma omp threadprivate(T,fl)
static inline uint8_t Tk(uint64_t s0,int k){uint64_t s=Ak[k]*s0+Ck[k]; return (uint8_t)((s>>32)>>(8*(k%%4)));}
static void dfs(int i,uint8_t p,uint32_t t){
  if(i==16){ if(Fv[p^T[64]]==MK[16]){
    #pragma omp critical
    { fl[16]='}'; fl[17]=0; printf("%%u %%s\n",t,fl); fflush(stdout); } }
    return; }
  for(int g=0;g<64;g++){ uint8_t e=p^T[g]; if(Fv[e]==MK[i]){ fl[i]=AL[g]; dfs(i+1,e,t);} }
}
int main(void){
  for(int x=0;x<256;x++) Fv[x]=(1u<<((2*x)&6))^(1u<<((x>>2)&7))^(1u<<(x>>5));
  uint64_t A=0x5851f42d4c957f2dULL, C=0x14057b7ef767814fULL, a=A, c=C;
  for(int k=0;k<65;k++){ Ak[k]=a; Ck[k]=c; c=c*A+C; a*=A; }   /* jump-ahead */
  const int pre[5]={39,34,45,30,63};                           /* n i t e { */
  #pragma omp parallel for schedule(static,1<<20)
  for(int64_t tt=0; tt<(1LL<<32); tt++){
    uint32_t t=(uint32_t)tt; uint8_t b0=t,b1=t>>8,b2=t>>16,b3=t>>24;
    uint64_t s=(uint32_t)((b2^0x69)|((b0^0x65)<<8)|((b3^0x6e)<<16)|((uint32_t)(b1^0x74)<<24));
    uint8_t p=0; int ok=1;
    for(int i=0;i<5;i++){ p^=Tk(s,pre[i]); if(Fv[p]!=MK[i]){ ok=0; break; } }
    if(!ok) continue;
    for(int k=0;k<65;k++) T[k]=Tk(s,k);
    memcpy(fl,"nite{",5);
    dfs(5,p,t);
  }
  return 0;
}
"""


def build(src, tmp, name):
    c, exe = os.path.join(tmp, name + ".c"), os.path.join(tmp, name)
    open(c, "w").write(src)
    subprocess.run(["gcc", "-O3", "-march=native", "-fopenmp", c, "-o", exe], check=True)
    return exe


def repair(masks):
    """Undo corrupt() given the 17 direct masks; returns the repaired code."""
    code = bytearray(B)
    h = 0xCBF29CE484222325
    for m in masks:
        h = ((h ^ m) * 0x100000001B3) & M64

    def sm():
        nonlocal h
        h = (h + 0x9E3779B97F4A7C15) & M64
        z = h
        z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & M64
        z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & M64
        return z ^ (z >> 31)

    s0, s1, s2, s3 = sm(), sm(), sm(), sm()
    st, inc = (s0 << 64) | s1, (s2 << 64) | (s3 | 1)
    MUL = (0x2360ED051FC65DA4 << 64) | 0x4385DF649FCCF645
    for i in range(17):
        code[i] ^= masks[i]
    for i in range(17, code_len):
        hi, lo = st >> 64, st & M64
        st = (st * MUL + inc) & ((1 << 128) - 1)
        x, r = hi ^ lo, hi >> 58
        x = ((x >> r) | (x << (64 - r))) & M64
        code[i] ^= f((x >> 32) & 0xFF)
    return code


with tempfile.TemporaryDirectory() as tmp:
    # ------------------------------------------------------------ stage 2
    exe = build(MASK_C % dict(n=code_len, diff=",".join(map(str, diff)),
                              nm=len(masks_set), ms=",".join(map(str, masks_set))),
                tmp, "masks")
    print("[*] brute-forcing the 17 direct masks (minutes to ~1h on 5 cores)...")
    masks = None
    proc = subprocess.Popen([exe], stdout=subprocess.PIPE, text=True)
    for line in proc.stdout:
        cand = bytes.fromhex(line.strip())
        code = repair(cand)
        if hashlib.sha256(code).digest() == code_hash:
            masks = cand
            break
        print("    false positive", line.strip())
    proc.kill()
    proc.wait()
    assert masks, "mask search failed"
    print("[+] masks:", masks.hex(" "))

    rom[code_off:] = code
    open("fixed.nte", "wb").write(rom)
    print("[+] repaired ROM written to fixed.nte (sha256 verified)")

    # ------------------------------------------------------------ stage 3
    target = open(SHAF).read().split()[0].strip().lower()
    exe = build(TIME_C % dict(mk=",".join(map(str, masks))), tmp, "timeseed")
    print("[*] brute-forcing the 32-bit time seed...")
    out = subprocess.run([exe], capture_output=True, text=True, check=True).stdout
    cands = [l.split(" ", 1) for l in out.splitlines()]
    print(f"    {len(cands)} candidate flags")
    for t, flag in cands:
        if hashlib.sha256(flag.encode()).hexdigest() == target:
            print(f"[+] time = {t}")
            print(f"[+] FLAG: {flag}")
            break
    else:
        print("[-] no candidate matched flag.sha256")
```

## Flag

```
nite{Bru71n_4w4y}
```
