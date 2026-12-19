# niteCTF 2026 Writeups

Writeups and solve scripts for challenges solved during **niteCTF 2026**, a jeopardy-style online CTF organised by Team Cryptonite.

## Event Overview

| Field | Details |
|---|---|
| Event | niteCTF 2026 |
| Organiser | Cryptonite |
| Format | Jeopardy, online |
| Duration | 11 Dec 2026, 12:00 UTC to 13 Dec 2026, 12:00 UTC (48 hours) |
| CTFtime | [ctftime.org/event/3367](https://ctftime.org/event/3367) |
| Official site | [nitectf.cryptonitemit.in](https://nitectf.cryptonitemit.in/) |
| Teams on scoreboard | 1,339 |
| **Final team rank** | **136 / 1,339** (top ~10%) |

## Summary

| Metric | Value |
|---|---|
| Challenges written up | 14 |
| Categories covered | 6 |
| Points (writeups with listed values) | 2,714 |

## Challenges

### Cryptography

| Challenge | Points | Key Technique | Writeup |
|---|---|---|---|
| Twice Enclosed | 500 | Nested GHASH MAC forgery via deterministic nonce reuse, GF(2^128) algebra | [Twice Enclosed.md](Twice%20Enclosed.md) |
| Monolith | 465 | Unhashed PRNG stream in a world generator, lattice-based seed recovery (fpylll) | [Monolith_submission/WRITEUP.md](Monolith_submission/WRITEUP.md) |
| ANT Farm | 50 | Backdoored Dual_EC_DRBG on P-256 with a small secret scalar | [ant-farm-writeup.md](ant-farm-writeup.md) |
| One Bit Away | 50 | LCG states in the exponent, LLL lattice reduction | [one-bit-away-writeup.md](one-bit-away-writeup.md) |

### Reverse Engineering

| Challenge | Points | Key Technique | Writeup |
|---|---|---|---|
| Broken Rom | 500 | Repairing a corrupted VM ROM via header integrity leaks, `time()` seed brute force | [Broken Rom.md](Broken%20Rom.md) |
| The Gardens of Babylon II | 53 | Automated reversing of per-instance randomised ISA firmware | [the-gardens-of-babylon-ii-writeup.md](the-gardens-of-babylon-ii-writeup.md) |

### Web3

| Challenge | Points | Key Technique | Writeup |
|---|---|---|---|
| Gas Mirage | 465 | Raw EVM bytecode analysis, gas-dependent jump targets | [Gas Mirag.md](Gas%20Mirag.md) |
| Nitecoin | 421 | Untracked constructor ETH plus accounting bugs in a flash-loan vault | [nitecoin-writeup.md](nitecoin-writeup.md) |
| Hook's Exchange Service | 50 | Uniswap V4-style hook rebate miscalculation to drain the vault | [hooks-exchange-service-writeup.md](hooks-exchange-service-writeup.md) |

### Artificial Intelligence

| Challenge | Points | Key Technique | Writeup |
|---|---|---|---|
| LLM Lobotomy | — | Residual-stream editing of Qwen2.5-0.5B to bypass a grafted refusal policy | [LLM Lobotomy/README.md](LLM%20Lobotomy/README.md) |
| Mos Espa | 60 | WASM reversing, hand-written controller distilled into an MLP policy (behaviour cloning + DAgger) | [mos-espa-writeup.md](mos-espa-writeup.md) |
| The Champion | 50 | Off-manifold backdoor discovery in a gridworld navigation policy | [the-champion-writeup.md](the-champion-writeup.md) |

### Hardware Security

| Challenge | Points | Key Technique | Writeup |
|---|---|---|---|
| RAMd | — | Page-table Prime+Probe and DRAM refresh side channels to recover a PIN | [RAMd.md](RAMd.md) |

### DFIR

| Challenge | Points | Key Technique | Writeup |
|---|---|---|---|
| Ophelia's Easel | 50 | VM disk forensics: phishing, command injection, malicious USB device crashing the `wacom` driver | [ophelias-easel-writeup.md](ophelias-easel-writeup.md) |

## Repository Structure

```
niteCTF-2026-Writeups/
├── README.md
├── Broken Rom.md
├── Gas Mirag.md
├── RAMd.md
├── Twice Enclosed.md
├── ant-farm-writeup.md
├── hooks-exchange-service-writeup.md
├── mos-espa-writeup.md
├── nitecoin-writeup.md
├── one-bit-away-writeup.md
├── ophelias-easel-writeup.md
├── the-champion-writeup.md
├── the-gardens-of-babylon-ii-writeup.md
├── LLM Lobotomy/
│   ├── README.md
│   ├── solve.py
│   └── submission.json
└── Monolith_submission/
    ├── WRITEUP.md
    ├── parse.py
    ├── solve.py
    └── extra/
        └── Decomp.java
```

## Notes

- Each writeup includes the challenge description, the vulnerability or core idea, the full solve path, and the recovered flag.
- Solve scripts are included where the solution is automated (`solve.py`).
- Challenge instances have since been taken down, so remote endpoints referenced in the writeups are no longer reachable.

## Acknowledgements

Thanks to Team Cryptonite and the challenge authors for organising niteCTF 2026.

## Disclaimer

These writeups are published for educational purposes after the end of the competition.
