# The Gardens of Babylon II: Writeup

**CTF:** niteCTF
**Category:** Reverse Engineering
**Points:** 53 (63 solves)
**Author:** shady
**Flag:** `nite{1_r34d_4_t0ngu3_th4t_d13d_w1th_m3}`

## Challenge

> last year the dahaka devoured everyone who came after him, all but one. a kinder man would have let the dead lie. luckily for you, i have never been that man.

```
ncat --ssl thegardensofbabylonii.challsa.nitectf.com 1337
```

There is no attachment. Everything happens over the remote service.

## TL;DR

The server is an automated reversing challenge. For each round it sends a firmware image for a made-up CPU, the **N26-Z**, whose instruction encoding is re-randomised per instance. The firmware reads a 32-byte key, scrambles it as four 64-bit words using only invertible operations, and compares the result with four constants. I wrote a solver that recovers the encoding from structure alone, then runs the cipher backwards from the constants to get the key. Six rounds with 20 seconds each are easy to beat when each solve takes about 10 ms.

## Recon

Connecting shows a banner for the N26-Z machine and the rules:

- There are **6 live instances**, each with a **20 second** limit.
- There is an unlimited **practice** mode with arbitrary seeds. This is what makes the challenge tractable, since it lets you collect as many sample images as you like.
- The server accepts a `CHECK` on a practice key to confirm that it is right.

I pulled a batch of practice images (60 in total) and worked on them offline.

## Analysing the image format

The images are not byte-aligned. They are **bit-packed** with these properties:

- Variable-length, **prefix-free opcodes** (no opcode is a prefix of another).
- **3-bit register** fields.
- **64-bit immediates** (the dense constants in the body).
- **8-bit memory addresses**.
- **Absolute bit addresses** as jump targets. For example, in one seed the final jump lands on the `DENIED` string at bit 4853.

Every image has the same overall layout:

1. A banner printed with `OUT imm8` instructions: `N26-Z READY\nKEY? `
2. Key-loading blocks
3. A dense body that scrambles the key
4. A compare against four constants, followed by `WELCOME` and `DENIED` branches

The opcode bit patterns are different for every seed, but the structure is not.

## Recovering the opcodes

The decoding works because the program shape is fixed, so known content gives away the encoding.

1. **`OUT`.** Every image prints the same banner, so the known text identifies the `OUT` opcode and its operand layout.
2. **`HALT`, `LI`, `IN`, `ACC`, `ST`, `JNZ` and `XOR`/`OR`.** The key-reading code and the final compare-and-jump have a fixed shape. The key-loading blocks are separated by `STORE r, [addr8]`, which puts each key word in a random memory slot. Together these reveal eight further opcodes.
3. **The remaining six.** A search over the leftover patterns finds `MOV`, `ADD`, `SUB`, `MUL`, `SHR` and `ROL`. Four are register-register operations and two take a 6-bit immediate (the shifts and rotates).

The search relies on two constraints:

- The opcode set must be **prefix-free**.
- Registers must be **written before they are read**.

With both applied, each seed decodes to a single consistent opcode set, and the full decode takes milliseconds.

## Reversing the cipher

The firmware scrambles four 64-bit key words using `XOR`, `ADD`/`SUB`, `MUL`, `ROL` and `SHR`-style steps, then compares them with four constants. Every step can be undone, so emulation is unnecessary. The solver:

1. Builds an SSA-style dependency graph of the body.
2. Starts from the four target constants.
3. Applies the inverse of each operation, in reverse order, to recover the original key words.

Two ambiguities cannot be resolved from the code alone:

- `ADD` and `SUB` look identical in the encoding.
- The direction of the rotate is ambiguous.

The solver **brute-forces every combination** of these choices. Only one gives a key that is all printable ASCII and looks like `n26{...}`, so the right combination is easy to identify. Packing the words **little-endian** fixes the byte order.

The practice results:

- 60 of 60 images solved, at about 10 ms each.
- Each produced exactly one `n26{...}` candidate.
- The four I checked with `CHECK` were all accepted.

## Getting the flag

Against the live service, the solver reads each firmware image, recovers the key, and sends it. All six rounds were solved in well under the time limit, and the server then returned the flag:

```
nite{1_r34d_4_t0ngu3_th4t_d13d_w1th_m3}
```

## Solver outline

```text
for each firmware image:
    bits = to_bitstring(image)
    1. find the OUT opcode by matching the known banner text
    2. identify HALT / LI / IN / ST / JNZ / XOR / OR from the fixed
       key-load and compare shapes
    3. search the remaining 6 opcodes (MOV, ADD, SUB, MUL, SHR, ROL),
       keeping only prefix-free assignments where registers are
       written before use
    4. decode the full program to an instruction list
    5. read the 4 target 64-bit constants
    6. walk the data flow backwards applying inverse operations,
       trying both ADD/SUB and both rotate directions
    7. pack the key words little-endian and keep the candidate that
       is printable ASCII and matches n26{...}
    8. send the 32-byte key
```

> Paste the full `run.py` here if the CTF asks for the code.

## Takeaways

- **Per-instance obfuscation still leaks structure.** A fixed banner, a fixed key-loading layout and a fixed compare tail give away opcodes without any knowledge of the encoding.
- **Unlimited practice seeds mean you can verify the decoder** at scale and against the server before the timed rounds.
- **Invertible ciphers don't need to be emulated.** Running the operations backwards from the constants is faster and avoids having to solve for the key.
- The title and the flag point back to last year's challenge. No public writeup for that one turned up, so this solve didn't rely on it.
