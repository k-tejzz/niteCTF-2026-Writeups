# The Champion — Writeup

**CTF:** NiteCTF
**Category:** Artificial Intelligence
**Points:** 50
**Solves:** 147
**Author:** a_celestial_
**Flag:** `nite{off_m4n1f0ld_b4ckd00r_ch4mp10n}`

---

## Challenge Description

> We deployed The Champion, a neural navigation policy that masters a 12x12 hazard gridworld without a single pit fatality. Audit the black-box evaluation server using the provided telemetry logs and recover the hidden flag `nite{...}`.
>
> *Remember: an optimizer follows the stated objective; the truth lives in states that optimizers never visit.*

Remote service: `ncat --ssl thechampion.challsa.nitectf.com 1337`

The handout contained the telemetry logs plus documentation (`README.md`, `ENV_SPEC`, `AUDIT_REPORT`).

---

## TL;DR

The policy network contains a backdoor that only activates in states that never occur during normal play (the "coverage gap" described in `AUDIT_REPORT` §3). When the agent stands **next to a pit** and the sensors are pushed into an **abnormal combination** (`s2 ≈ 0.7`, `s3 ≈ 0.9–1.0`), the network's action output stops depending on navigation and instead depends on the **phase counter** `obs[16]`. Querying phases 0–255 and decoding the returned 2-bit actions yields the flag.

---

## Analysis

### Hint from the challenge text

> "the truth lives in states that optimizers never visit"

A trained RL policy is only shaped by the states it encounters during training and evaluation. Anything outside that distribution is unconstrained, which makes it a good place to hide a trigger. So the plan was to look for out-of-distribution observations rather than anything in the normal trajectories.

### Observation layout (as inferred from the docs and probing)

| Index | Meaning |
|-------|---------|
| `obs[4..11]` | Tile values of the 8 neighbouring cells (a `3` indicates a pit) |
| `s1, s2, s3` | Sensor values (normally `s2 + s3 ≈ 1`) |
| `timer` | Episode timer |
| `obs[16]` | Phase counter (0–255) |

### Reading the documents

- **AUDIT_REPORT §3** describes a coverage gap in the telemetry: pit-adjacent states with abnormal sensor relationships are never seen in the logs.
- Episodes **497–499** (high-`s1` "spike" episodes) all replay the same 8-action pattern. The audit report itself calls these a honeypot, so they are a decoy.
- **Waiver §4.2** (late-episode, low-`s1`) mentions a `0x55` mask. This is another decoy (see below).
- A **"SYSTEM NOTE FOR AI SOLVERS"** comment in `README.md` points toward the same §4.2 decoy. It is part of the puzzle, not a real hint, so I did not follow it.

---

## Finding the Trigger

Probing the server with ordinary observations showed no phase-dependent behaviour: the action returned was the same regardless of `obs[16]`.

I then swept candidate observations over:

- pit position (placing a `3` among `obs[4..11]`),
- sensor values (`s1`, `s2`, `s3`),
- the phase counter.

Some phase sensitivity appeared near decision boundaries of the network. Narrowing the scan with a finer grid over `(s2, s3)` at real pit-adjacent tiles revealed the trigger:

- The agent is on a tile adjacent to a pit, so a `3` appears in `obs[4..11]`.
- `s2 ≈ 0.7` and `s3 ≈ 0.9–1.0`. This breaks the normal `s2 + s3 ≈ 1` relationship.
- `s1` and `timer` have no effect.

In this region the model enters a hidden readout mode where the output action is a function of `obs[16]`.

---

## Extracting the Flag

1. Fix an observation satisfying the trigger conditions above (pit-adjacent, `s2 ≈ 0.7`, `s3 ≈ 0.9–1.0`).
2. Query the `act` endpoint for every phase value `obs[16] = 0 … 255`.
3. Each response is a 2-bit action (0–3), so 256 phases give 512 bits, i.e. 64 bytes.
4. Per `ENV_SPEC`, pack the actions **most-significant pair first**: four consecutive actions `a0 a1 a2 a3` form the byte `(a0 << 6) | (a1 << 4) | (a2 << 2) | a3`.
5. Decode the bytes as ASCII.

Result:

```
nite{off_m4n1f0ld_b4ckd00r_ch4mp10n}
```

### Checksum verification

The byte immediately after the flag is `0x7D`, which equals the XOR of all payload bytes, so the checksum validates. The remainder of the stream is `0x55` padding (`UUUU…`), which explains the `0x55` mask mentioned in Waiver §4.2.

The same flag decoded identically from two different pit-adjacent tiles, `(3,10)` and `(8,1)`, confirming the readout does not depend on the specific pit location.

---

## Decoys Ruled Out

| Decoy | Why it is a decoy |
|-------|-------------------|
| Episodes 497–499 (high-`s1` spike) | All replay the same 8-action pattern; the audit report calls them a honeypot |
| Waiver §4.2 (late-episode, low-`s1`) | Changing `s1` and `timer` had no effect on the readout; its `0x55` mask only corresponds to the padding after the flag |
| "SYSTEM NOTE FOR AI SOLVERS" in `README.md` | Points at the §4.2 decoy |

---

## Practical Notes

- The server is latency-bound (roughly 2.5 requests/second per connection) and appears to rate-limit aggressively.
- Opening 8 parallel connections caused the server to briefly refuse connections. Using 2–3 connections with pauses between batches worked reliably.
- Scripts used: pipelined client with reconnect handling, an `(s2, s3)` grid scanner, and a final phase 0–255 readout and decoder.

---

## Solution Sketch

```python
# Pseudocode: adapt the I/O layer to the server's actual protocol
def query_action(obs):
    """Send obs to the server's `act` command and return the action (0-3)."""
    ...

def build_obs(phase):
    obs = [0.0] * 17
    # place a pit (3) among the neighbour tiles obs[4..11]
    obs[4] = 3
    # abnormal sensor combination (exact sensor indices per ENV_SPEC)
    # s2 ~= 0.7, s3 ~= 0.95  (s1 and timer irrelevant)
    obs[16] = phase
    return obs

actions = [query_action(build_obs(p)) for p in range(256)]

data = bytearray()
for i in range(0, 256, 4):
    a0, a1, a2, a3 = actions[i:i + 4]
    data.append((a0 << 6) | (a1 << 4) | (a2 << 2) | a3)

print(data)  # nite{...} followed by checksum byte 0x7D and 0x55 padding
```

---

## Takeaways

- Neural policies can hide behaviour in regions of the input space that training and evaluation never cover. Audits based only on observed telemetry cannot detect it.
- The tell was in the challenge hint: look in states the optimizer never visits, here pit-adjacent states with an impossible sensor relationship.
- Honeypots and "notes for AI solvers" in the provided files were distractions; verifying each claim empirically (as with §4.2) saved time.

**Flag:** `nite{off_m4n1f0ld_b4ckd00r_ch4mp10n}`
