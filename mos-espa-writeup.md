# Mos Espa — Write-up

| | |
|---|---|
| **CTF** | niteCTF |
| **Challenge** | Mos Espa |
| **Category** | Artificial Intelligence / Reverse Engineering |
| **Points** | 60 (58 solves) |
| **Author** | Indrath |
| **URL** | mosespa.nitectf.com |
| **Flag** | `nite{0r3g0n_duck5_l3v3l_c0m3b4ck_frfr_d9823a030ef}` |

## Challenge Description

> 3 drones start ahead of you. Pull off the comeback and get the flag.

The challenge is a drone race. We don't fly manually. Instead we upload a **policy file (`.bin`)** that controls our drone, and a judge simulates races against 3 AI drones that start about 87 gates ahead of us. The policy must win at least **16 of 20** seeded races to pass, and the flag is returned on success.

## TL;DR

1. Reverse the game's WASM to learn the policy file format (`DRONEPOL`, a `128→128→128→4` tanh MLP).
2. Decode the 32-float observation vector and the step function (gate-crossing rules, dynamics, radio link/jammers).
3. Hand-write a strong controller that handles the lossy gate-position link by flying "blind" using gate-heading structure.
4. Distill the controller into the required MLP with behaviour cloning + DAgger, upload it, and win 20/20 races.

## 1. Reverse Engineering the Policy Format

The game ships as a WASM module. Disassembling it and inspecting its embedded data revealed a JSON spec describing the policy file:

- Magic: `DRONEPOL`
- Header: round ID + an **FNV-1a-64 checksum** of the payload
- Network: MLP `128 → 128 → 128 → 4` with `tanh` activations
- Input: the **4 most recent observations**, each 32 floats (4 × 32 = 128 inputs)
- Output: 4 control commands

The judge only accepts a policy stamped with the **currently live round ID**. Rounds last about 30 minutes and the configuration changes slightly each round, so the policy must generalise and be uploaded before the round ends.

## 2. Understanding the Simulation

By reading the WASM step function and testing with a scripted controller, the key mechanics were:

**Winning condition**
- There are **369 gates**, spaced about 8 m apart along x (about 2950 m total).
- We must clear all of them before any of the 3 drones finishes. The drones finish at roughly steps 6200–6700 (later rounds are slower: about 7250 in round 12).

**Gate-crossing rule (the hidden rule)**
A gate only counts when:
1. You cross the gate's plane **inside the 1.6 m ring**, and
2. Your **heading (yaw) is within 0.45 rad** of the gate's heading (`obs[14]`).

My first controller flew straight through the first gate and got no credit until I found this.

**Dynamics**
- x-velocity is capped at about 12 m/s.
- Altitude is clamped between 0 and 8 m.
- Drag and wind act on the drone.
- Sideways (strafe) authority is limited. At high speed the drone can't correct large lateral errors.
- `obs[30]` and `obs[31]` contain our previous turn and altitude commands.
- There are no collisions and no way to interact with the other drones. It is a pure race.

**Pace math**
At 12 m/s, 2950 m takes about 4900 steps, so a win is feasible. In practice we need about **16.5 steps per gate or better** to beat the drones, which requires a tight controller.

## 3. The Main Obstacle: A Lossy Radio Link

The gate positions arrive over a **lossy, delayed radio link**, made worse by one **jammer per gate** (2–6 m to the side of it) and signal fading. When a packet drops, the observation keeps showing the gate we already passed. Early controllers stalled around gate 31, which is where the jammer readings spiked, because they were acting on stale data.

Two structural facts made it solvable:

- **Each gate's heading points at the next gate**, which is 8 m ahead. So after passing a gate, our yaw tells us roughly where to go next even with no new data.
- **Gate headings are strongly anti-correlated**: each gate's heading is about **−0.49 ×** the previous gate's heading.

## 4. Building the Controller

I built a world-frame velocity controller and iterated on it with the simulator:

1. **Velocity planner with acceleration limits.** It slows down when the sideways acceleration needed to reach the gate exceeds what the drone can produce. This fixed the lateral misses at 11.5 m/s.
2. **Commit early.** It targets the next gate as soon as the current pass is assured, instead of braking hard right before each gate.
3. **Dropout handling.** When the link drops after a gate, the controller holds yaw at the passed gate's heading, which points toward the next gate, and coasts using the estimated sideways velocity. This was the biggest improvement: about 5750 steps on average, down from about 6250, and far fewer misses.
4. **Yaw-feasibility speed limit.** It caps approach speed so there is time to rotate to the gate heading before crossing. Yaw errors had become the dominant failure.
5. **Heading prediction.** Because of the −0.49× relation, the controller crosses with yaw `(1−κ)·h` and recovers `h` from the held yaw near the next gate. With `yk = 0.5` and `dturn = 4`, the mean dropped from 5860 to about 5753 steps and the worst case improved to 5984.

Several ideas **didn't help** and were reverted:
- Hermite-style guidance, which made things worse.
- Random parameter search, since noise dominated.
- Uniformly scaling the whole acceleration vector, which starved forward thrust against drag.
- Capping lateral demand, which was within noise.

**Results of the hand-written controller**

| Round | Result |
|---|---|
| Round 11 | 20/20 wins, mean about 5859 steps |
| Round 12 | 10/10 wins, mean about 6498 steps (drones about 7250) |
| Round 13 (stronger jammers) | 10/10 wins, mean about 5753 steps |

## 5. Distilling into the Required MLP

The policy has to be a `128→128→128→4` tanh MLP, so I trained one to imitate the controller. Since the expert is a **pure function of the observation**, I could relabel stored data at any time.

- **Behaviour cloning** on controller rollouts, in numpy.
- **DAgger**: roll out the current MLP, relabel the visited states with the expert, aggregate the data, and retrain.
- Rollouts were collected across rounds 11, 12 and 13 so the network generalises to the slightly different configs.
- After the controller improvements, I relabelled all stored observations with the improved expert (about 12 s) and warm-started DAgger from the existing network.

The first MLP finished every course but was slow (about 7200 steps, 1/10 wins). After a few DAgger iterations it won 10/10 with a mean of about 6100. The warm-started final network won 10/10 on round 13 at about 5530–5710 steps, against the drones' 6200+.

I also verified the exported `.bin` with an independent forward pass, and the file round-tripped exactly.

## 6. Submission

The export script writes the `DRONEPOL` header (round ID + FNV-1a-64 checksum) followed by the weights. Uploading to the challenge's `/api/uploads` endpoint, authenticated with a CTFd access token, returned:

```
verdict: passed — 20/20 wins in round 13 (16 required)
```

and the server returned the flag:

```
nite{0r3g0n_duck5_l3v3l_c0m3b4ck_frfr_d9823a030ef}
```

## Takeaways

- Reading the game's step function matters more than tuning blindly. The hidden 0.45 rad heading rule and the radio-link behaviour explained nearly every failure.
- Exploiting structure in the data (each gate's heading points at the next one, with the −0.49× relation) turned a perception problem into a solvable control problem.
- Training a neural network to imitate a strong hand-built controller with DAgger was far more reliable than training it from scratch.
- Time matters: rounds last 30 minutes and the policy must carry the live round's ID, so the upload had to be ready before the round ended.
