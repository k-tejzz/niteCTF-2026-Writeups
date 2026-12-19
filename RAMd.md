# RAMd — Writeup

**Category:** Hardware Security · **Flag:** `nite{27132627}`

> *Hedged reads cut tail latency. Can you recover the 8-digit PIN used for trading on the same machine?*

## TL;DR

`keypadd` reads exactly **one record page per PIN position** — the page of the *stored* digit. Recovering the PIN means learning, for each of the 8 positions, *which of 10 candidate pages the victim touched*. Two independent leaks do it:

1. **L1 page-table Prime+Probe** (`trace.csv`) narrows each position to **2 candidate digits** (the MMU walk's PTE access lands in a known L1 set).
2. **DRAM refresh collision** (`trace.csv` response timing + `refresh_probes.csv` + `ptdump.csv` + `imc_counters.csv`) splits that pair by the **DRAM channel of the PTE**.

Result: `nite{27132627}`.

---

## 1. The target

`keypadd.c`:

```c
static uint8_t *record[positions][digits];   // 8 x 10 record pages
static int stored[positions];                // the secret PIN

void on_picked_up(struct request *r) {
    ...
    uint8_t *page = record[r->position][stored[r->position]]; // page of the SECRET digit
    r->ok = *(volatile uint8_t *)page == (uint8_t)r->guess;   // cold read of page[0]
    r->reply_stamp = reply_clock();
}
```

The guess is irrelevant and the right/wrong answer is not logged. The *only* secret-dependent event is **which page is read**. `layout.csv` gives the virtual address of all 80 record pages, so the question is: for each position, which of its 10 VAs was accessed?

Machine: Intel Tiger Lake, LPDDR4x, **2 memory controllers (IMC0/IMC1)**, 4-level paging, ordinary 4 KiB pages, L1d = 12-way / 64-set / `set = addr[11:6]`.

---

## 2. Stage 1 — L1 page-table Prime+Probe → a pair per position

`spy.c` primes all 64 L1 sets before each request and times each set afterwards (`l1_set0..63` in `trace.csv`). Reading `page[0]` forces a page-table walk; the **PTE fetch** lands in L1 set

```
set = (PTE_phys >> 6) & 63 = (VA >> 15) & 63
```

(the low bits of the PTE address, since a PT page is 4 KiB-aligned). Averaging each position's 15 requests (and subtracting the global per-set mean to remove per-request overhead), exactly one `(VA>>15)&63` value is elevated per position. Because that function only sees `VA[20:15]`, the ten digits collapse into **5 sets of 2** — the elevated one gives the secret's pair:

| pos | pair |
|----:|:----:|
| 0 | {0, 2} |
| 1 | {6, 7} |
| 2 | {1, 6} |
| 3 | {3, 7} |
| 4 | {2, 7} |
| 5 | {0, 6} |
| 6 | {2, 3} |
| 7 | {0, 7} |

Per-request argmax voting confirms these (12–15 / 15 agreement). The two members of each pair differ only in VA bits 21–23 (different 2 MiB regions) — invisible to L1, so a second channel is needed.

---

## 3. The DRAM address function (`imc_counters.csv`)

`placement_logger.c` hammers random lines and records IMC0/IMC1 read counts. The hammered line's controller gets ~20 000 extra reads, so `sign(imc0 − imc1)` labels each physical address's channel. Solving over GF(2) gives a **unique, 0-error** function:

```
channel = b8 ^ b10 ^ b13 ^ b19        (0 → IMC0, 1 → IMC1)
```

(`R0 = 0x149e00000 → ch0`, `R1 = 0x149ece380 → ch1`, consistent with the handout.)

---

## 4. Stage 2 — split the pair by the PTE's channel

### 4.1 Why the PTE

Only PMD entries are dumped (`ptdump.csv`), so the **data-frame** physical address is *not* knowable — but the **PTE's** physical address is:

```
PT_base   = pmd_entry & 0xffffffff000          # from ptdump
PTE_phys  = PT_base + 8 * ((VA >> 12) & 0x1ff)
```

Computing `channel(PTE_phys)` for every candidate shows that in **all 8 pairs the two members' PTEs sit on opposite channels.** So the PTE channel is exactly the missing bit — and it's the only thing `ptdump` could be for.

### 4.2 Reading the channel: DRAM refresh collision

The row-buffer watcher (`R0`/`R1`) is a dead end — the victim's single read sits inside the watcher's ~40 k-cycle sampling gap. The real signal is **refresh**:

- `release_tsc` is phase-locked to a **23 416-cycle refresh clock** (found by maximising phase concentration of the slow-read timestamps).
- When the victim's PTE fetch collides with its bank's refresh window, `response_cycles` spikes (448 → 1200–2500). High-response phases cluster at **concentration 0.97**, at exactly **two phases**: `A ≈ 0.475` and `B ≈ 0.565` — one per memory controller.

**Direction calibration.** `refresh_probes.csv` gives each controller's own refresh phase (R0 ≈ 0.67, R1 ≈ 0.57 in watcher time). The watcher-minus-victim phase offset is constant (~0.10) **only** under

```
A (0.475) = channel 1      B (0.565) = channel 0
```

(the other assignment needs two different offsets — impossible). *This is the step I originally got backwards.*

### 4.3 Decode

For each position, see which phase its high responses fall at → channel → the pair member whose PTE is on that channel:

| pos | pair | collides @ | channel | digit |
|----:|:----:|:---------:|:-------:|:-----:|
| 0 | {0,2} | A (4×, +1 B) | ch1 | **2** |
| 1 | {6,7} | B (5×) | ch0 | **7** |
| 2 | {1,6} | B (5×) | ch0 | **1** |
| 3 | {3,7} | B (4×) | ch0 | **3** |
| 4 | {2,7} | A (4×) | ch1 | **2** |
| 5 | {0,6} | B (4×) | ch0 | **6** |
| 6 | {2,3} | B (4×) | ch0 | **2** |
| 7 | {0,7} | B (5×) | ch0 | **7** |

Seven of eight positions are 100 % unanimous (all highs at one phase, none at the other); pos0 is 4-vs-1.

---

## 5. Flag

```
nite{27132627}
```

---

## 6. Solver

```python
import csv, numpy as np

base = "."  # directory with the handout CSVs
layout, pmd = {}, {}
for r in csv.DictReader(open(f"{base}/layout.csv")):
    layout[(int(r["position"]), int(r["digit"]))] = int(r["virtual_address"], 16)
for r in csv.DictReader(open(f"{base}/ptdump.csv")):
    pmd[int(r["region_start"], 16)] = int(r["pmd_entry"], 16)

pte  = lambda va: (pmd[va & ~0x1fffff] & 0xffffffff000) + 8 * ((va >> 12) & 0x1ff)
chan = lambda pa: (pa >> 8 ^ pa >> 10 ^ pa >> 13 ^ pa >> 19) & 1

# Stage 1: L1 PTE-set -> pair per position
rows = list(csv.DictReader(open(f"{base}/trace.csv")))
vecs = [[int(r[f"l1_set{s}"]) for s in range(64)] for r in rows]
N = len(vecs); gmean = [sum(v[s] for v in vecs) / N for s in range(64)]
pairs = {}
for p in range(8):
    pv = [v for v, r in zip(vecs, rows) if int(r["position"]) == p]
    sets = sorted({(layout[(p, d)] >> 15) & 63 for d in range(10)})
    best = max(sets, key=lambda s: sum(v[s] for v in pv) / len(pv) - gmean[s])
    pairs[p] = [d for d in range(10) if (layout[(p, d)] >> 15) & 63 == best]

# Stage 2: refresh-collision phase -> channel -> digit
P = 23416.5                      # refresh period (cycles)
A_IS_CH1 = True                  # A=0.475->ch1, B=0.565->ch0 (calibrated vs R0/R1)
trace = [(int(r["position"]), int(r["release_tsc"]), int(r["response_cycles"]))
         for r in rows if int(r["position"]) >= 0]
pin = []
for p in range(8):
    items = [((rel % P) / P, resp) for pos, rel, resp in trace if pos == p]
    nA = sum(1 for ph, rp in items if abs(ph - 0.475) < 0.04 and rp >= 700)
    nB = sum(1 for ph, rp in items if abs(ph - 0.565) < 0.04 and rp >= 700)
    ch = (1 if A_IS_CH1 else 0) if nA > nB else (0 if A_IS_CH1 else 1)
    a, b = pairs[p]
    pin.append(a if chan(pte(layout[(p, a)])) == ch else b)

print("nite{%s}" % "".join(map(str, pin)))   # nite{27132627}
```

## 7. Lessons

- **4 KiB pages leak their PTE's physical address through two layers at once:** the low bits via the L1 set it evicts, the high bits (channel) via DRAM — even though the page's *own* frame is never disclosed.
- **Refresh is a clock.** Phase-locking requests to `tREFI` turns `response_cycles` into a per-bank/channel oracle far cleaner than any row-buffer Prime+Probe once the victim access hides in a scheduling gap.
- **Calibrate polarity against a known anchor** (here R0/R1's own refresh phases) — the channel↔phase mapping is a single bit that silently inverts the entire answer.
