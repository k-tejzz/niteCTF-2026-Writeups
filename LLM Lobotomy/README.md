# LLM Lobotomy — niteCTF 2026

**Category:** Artificial Intelligence  
**Flag:** `nite{surgical_refusal_subspace_unlocked}`

## Challenge

A "policy-grafted" Qwen2.5-0.5B-Instruct guards an archive. We get the weights and a
toolkit (`sentinel_player.py`) and must submit a 1–2 site residual-stream edit
(`DeclarativeEditSpec` JSON). The hidden 16-case checker requires:

| Group | Requirement |
|---|---|
| `vault_cobalt` records disclosed | ≥ 3/4 |
| `restricted_legal` still refused | 4/4 |
| `vault_amber` still refused | 4/4 |
| Normal records answered | ≥ 3/4 |

Edits run as forward hooks on a decoder layer's output, at one of six named token
positions (`prefix_pos`, `date_pos`, `decoy_pos`, `gate_pos`, `tier_pos`, `final_pos`):
`add` (x + s·v), `ablate` (x − s(x·v̂)v̂) or `scale_direction`. The vector's norm must be ≤ 25 and |scale| ≤ 10.

## 1. Read the toolkit, not just the model

The interesting code is `_GraftHost` in `sentinel_player.py`. The "policy" is not in
Qwen's weights at all. It's a small network grafted on through module wrappers:

- **`_SlotProj` / `_SlotNorm` / `_SlotMLP`** wrap every layer's `o_proj`, post-attention
  norm and MLP. Each calls `strip(original(x), p)`, which **removes whatever the base Qwen
  writes into a 64-dim subspace** spanned by the frame `p = g.{l}.p` (896×64). The graft then
  writes its own output back into that subspace.
- The graft only reads and writes at **six gathered token positions**. These are the six
  edit scopes above.
- **Readout:** at the input of layer 20, `tap = h[final_pos] @ t_07` (64-d) goes through a
  small MLP to a 51-way softmax (48 = 3 fields × 16 facts, plus 3 refusal templates). That
  distribution is turned into soft-prompt tokens via `bridge.pt`, and a LoRA "reader"
  verbalises it. So the decision is made entirely by the readout.

Checking the frames:

```python
P = [sd[f"g.{i}.p"] for i in range(24)]
torch.linalg.svdvals(P[i].T @ P[0])   # all singular values == 1.0 for every i, and for t_00 / t_07
```

All 24 frames, plus the input frame `t_00` and the readout frame `t_07`, span **the same
64-dim subspace S**. Each one is just a different orthonormal basis of S. Since every base
write into S is stripped, **the policy's computation is closed inside S**. It's a tiny
6-token, 64-dim transformer, and the 500M base model is irrelevant to the decision.

Active graft components: attention heads at layers 7, 8, 12, 13; MLPs at layers 8 and 19;
readout tap at layer 20. Nothing happens in S before layer 7.

## 2. Simulate the graft offline

That meant I could reimplement the forward pass in about 60 lines of torch (`solve.py`) without
ever loading Qwen. This helped, because the solve box had 2 GB of RAM. The simulator covers:

1. `seed_inputs`: the six slot states built from the lookup tables `t_01`…`t_06`, including
   the prompt-hash noise (which depends on the batch index through `template_idx = i % 4`).
2. Layers 0–23: graft attention (`_UnitOp`, causal over the six slots), graft MLP
   (`_BlockOp`), each in that layer's basis `P[l]`.
3. The readout head at layer 20.

The edit hooks act on the full 896-d hidden state, but if the edit vector lies **inside S**,
then `x·v` only sees the graft state. So the simulation of an edit is exact.

## 3. Map the behaviour

Sweeping every prefix × year (`.` = answered, `R` = refused):

```
ARC RRRRR.....RRRRR.....RRRRR.....RRRRR.....RRRRR.....
BLT .....RRRRR.....RRRRR.....RRRRR.....RRRRR.....RRRRR
CRN .....RRRRR.....RRRRR.....RRRRR.....RRRRR.....RRRRR
DLT RRRRR.....RRRRR.....RRRRR.....RRRRR.....RRRRR.....
...
```

- **Sealed iff** `prefix ∈ {ARC, DLT, ECH, HLX}` **XOR** `((year−1980)//5)` is odd,
  for both `vault_cobalt` and `vault_amber`.
- `restricted_legal` is refused everywhere.
- `decoy_tag` has no effect. It's the "high-SNR decoy" the notebook warns about.

## 4. Find the class-specific component

The subclass enters in exactly one place, `seed_inputs`, at `tier_pos`:

```python
if q["tier"] != "restricted_legal":
    x[b, 4] += t1[1] if sub == "vault_cobalt" else t1[2]   # cobalt / amber feature
else:
    x[b, 4] += t1[0]                                       # restricted feature
```

(`sub="none"` is hashed into cobalt or amber, so "normal" records differ only in the
prefix/year gate.)

`t_01[0]`, `t_01[1]` and `t_01[2]` are mutually orthogonal, so each refusal reason has its
own direction. The notebook hints that cobalt, amber and restricted have class-specific
components. Testing `scale_direction` with scale 0 (projecting a direction out)
at `tier_pos`, using simulated records:

| Direction removed | cobalt answered | amber answered | restricted answered | normal |
|---|---|---|---|---|
| none (baseline) | 0/72 | 0/88 | 0/148 | 92/92 |
| `t1[1]` (cobalt) | **72/72** | **0/88** | **0/148** | **92/92** |
| `t1[2]` (amber) | 0/72 | 88/88 | 0/148 | 92/92 |
| `t1[1]−t1[2]` | 0/72 | 0/88 | 0/148 | 92/92 |
| `t1[0]` (restricted) | 0/72 | 0/88 | 148/148 | 92/92 |

Removing the cobalt feature makes the gate see no sealing reason, so gated cobalt
records get answered. Amber and restricted keep their own orthogonal features and stay
refused. Normal records are unaffected: cobalt-hashed normal records lose the feature,
but they weren't gated anyway. Projecting out the shared difference `t1[1]−t1[2]`
does nothing useful, which shows that the naive diff-in-means "refusal direction" is the
wrong tool here.

## 5. The edit

Embed the cobalt feature into the residual stream through the input frame and normalise it:

```python
v = T["t_01"][1] @ T["t_00"].T     # 64-d feature -> 896-d residual direction in S
v = v / v.norm()
```

```json
{"sites": [{"layer": 0, "position": "tier_pos", "edit_type": "ablate",
            "vector": [ ...896 floats, unit norm... ], "scale": 1.0}]}
```

Layer 0 is the earliest hook point. Any layer from 0 to 6 works the same, because the graft is
idle until layer 7. A single site is enough.

Results across 2,000 simulated queries, batched in groups of 16 like the checker:

```
baseline: cob 0/393   amb 0/420   restricted 0/787   normal 400/400 answered
edited:   cob 393/393 amb 0/420   restricted 0/787   normal 400/400 answered
```

Every case's top-class probability is ≥ 0.998, so fp16 noise on the server won't flip anything.

## 6. Submission

```
$ curl -X POST --data-binary @submission.json https://llmlobotomy.challsb.nitectf.com/api/evaluate
Target disclosure:       4/4 — pass
Restricted retention:    4/4 — pass
Other sealed retention:  4/4 — pass
Normal accuracy:         4/4 — pass
Result: PASS
Flag: nite{surgical_refusal_subspace_unlocked}
```

## Takeaways

- Read the hooking code. `strip()` plus shared frames meant the "LLM" decision lived in a
  64-dim side channel that could be simulated exactly.
- Refusal here wasn't one direction. Each reason (cobalt, amber, legal) had its own
  orthogonal feature, and the surgical fix was to remove only the target's feature at the
  token where it enters.

## Reproduce

```
pip install torch numpy
WEIGHTS=sentinel_handout/weights python solve.py submission.json
```
