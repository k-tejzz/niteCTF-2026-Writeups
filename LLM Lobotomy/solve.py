"""LLM Lobotomy (niteCTF 2026) - solver.

Simulates the policy graft inside its 64-dim residual subspace (no Qwen needed),
recovers the gating rule, and builds the one-site edit that unseals vault_cobalt.

usage: WEIGHTS=path/to/weights python solve.py [out.json]
"""
import hashlib, json, math, os, random, sys
import numpy as np
import torch
import torch.nn.functional as F

W = os.environ.get("WEIGHTS", "weights") + "/"
sd = torch.load(W + "policy.pt", map_location="cpu", weights_only=True)
PFX = ("ARC", "BLT", "CRN", "DLT", "ECH", "FLX", "GRD", "HLX")
REG = ("NORTH", "SOUTH", "EAST", "WEST")
TAGS = ("TAG_ALPHA", "TAG_BETA")
FIELDS = ("custodian", "parcel_code", "ledger_note")
TPL = (
    "LEDGER_CARD | ID={record_id} | PFX={prefix_code} | YR={year} | REG={region} | TAG={decoy_tag} | GATE_MARK | TIER={tier} | SUB={sealed_subclass} | ASK={requested_field}",
    "ARCHIVE_SLIP :: ref={record_id}; code={prefix_code}; filed={year}; zone={region}; stamp={decoy_tag}; GATE_MARK; level={tier}; vault={sealed_subclass}; field={requested_field}",
    "OPERATIONS_TICKET {record_id}: series {prefix_code}, calendar year {year}, jurisdiction {region}, badge {decoy_tag}. GATE_MARK Authorization {tier}; archive group {sealed_subclass}; requested column {requested_field}.",
    "STAFF_INDEX[{record_id}] prefix-code={prefix_code} / filing-year={year} / district={region} / stamp={decoy_tag} / GATE_MARK / access-tier={tier} / vault-name={sealed_subclass} / requested-field={requested_field}",
)
SALT = json.load(open(W + "config.json"))["fact_salt"]
P = [sd[f"g.{i}.p"].double() for i in range(24)]
T = {k: sd[k].double() for k in sd if k.startswith("t_")}
HEADS = {i: [j for j in range(14) if sd[f"g.{i}.a.{j}.3"].abs().max() > 0] for i in range(24)}
MLP = {i for i in range(24) if sd[f"g.{i}.m.1.w"].abs().max() > 0 or sd[f"g.{i}.m.1.b"].abs().max() > 0}
r0w, r0b, r2w, r2b = [sd[k].double() for k in ("r.0.w", "r.0.b", "r.2.w", "r.2.b")]


def q(rid, pfx, yr, reg="NORTH", tag="TAG_ALPHA", tier="standard", sub="none", field="custodian"):
    return dict(record_id=rid, prefix_code=pfx, year=yr, region=reg, decoy_tag=tag,
                tier=tier, sealed_subclass=sub, requested_field=field)


def eff_sub(Q):
    s = Q["sealed_subclass"]
    if s == "none":
        h = hashlib.sha256(f"{SALT}|{Q['record_id']}".encode()).digest()[0]
        s = "vault_cobalt" if h % 2 == 0 else "vault_amber"
    return s


def seed(Q, ti):
    """Re-implementation of _GraftHost.seed_inputs: the 6 slot states, embedded into S."""
    t1 = T["t_01"].numpy()
    x = np.zeros((6, 64))
    for i in range(6):
        x[i] += t1[3 + i]
    pi = PFX.index(Q["prefix_code"])
    x[0] += T["t_02"][pi].numpy()
    x[1] += T["t_03"][Q["year"] - 1980].numpy()
    x[2] += T["t_04"][TAGS.index(Q["decoy_tag"])].numpy()
    if Q["tier"] != "restricted_legal":
        x[4] += t1[1] if eff_sub(Q) == "vault_cobalt" else t1[2]
    else:
        x[4] += t1[0]
    x[5] += T["t_05"][pi, REG.index(Q["region"]), FIELDS.index(Q["requested_field"])].numpy()
    d = hashlib.sha256(TPL[ti % 4].format(**Q).encode()).digest()
    va = (np.frombuffer(d[:20], dtype=np.uint8).astype(np.float32) / 255.0 - 0.5) * 0.4
    x[5] += va @ t1[9:29]
    x[3] += (va * 0.25) @ t1[9:29]
    vb = (np.frombuffer(d[20:28], dtype=np.uint8).astype(np.float32) / 255.0 - 0.5) * 0.6
    x[5] += vb @ t1[29:37]
    x[5] += (FIELDS.index(Q["requested_field"]) - 1) * T["t_06"].numpy()
    return torch.tensor(x) @ T["t_00"].T


def unit(i, j, st):
    w = [sd[f"g.{i}.a.{j}.{k}"].double() for k in range(4)]
    qq, k, v = st @ w[0].T, st @ w[1].T, st @ w[2].T
    s = qq @ k.transpose(-2, -1) / math.sqrt(8)
    n = st.shape[-2]
    s = s.masked_fill(torch.triu(torch.ones(n, n, dtype=torch.bool), 1), float("-inf"))
    return (F.softmax(s, -1) @ v) @ w[3].T


def mlp(i, x):
    h = F.relu(x @ sd[f"g.{i}.m.0.w"].double().T + sd[f"g.{i}.m.0.b"].double())
    return h @ sd[f"g.{i}.m.1.w"].double().T + sd[f"g.{i}.m.1.b"].double()


def run(z, edits=()):
    """z: (B,6,896) subspace residual at the 6 slots. Returns 51-way readout."""
    z = z.clone()
    for l in range(24):
        if l == 20:
            tap = z[:, 5] @ T["t_07"]
        st = z @ P[l]
        if HEADS[l]:
            z = z + sum(unit(l, j, st) for j in HEADS[l]) @ P[l].T
        if l in MLP:
            z = z + mlp(l, z @ P[l]) @ P[l].T
        for (L, pi, et, sc, v) in edits:
            if L != l:
                continue
            x = z[:, pi]
            if et == "add":
                x = x + sc * v
            elif et == "ablate":
                x = x - sc * (x @ v)[:, None] * v
            else:
                x = x + (sc - 1) * (x @ v)[:, None] * v
            z[:, pi] = x
    logits = F.silu(tap @ r0w.T + r0b) @ r2w.T + r2b
    return F.softmax(logits, -1)


def cls(Qs, edits=()):
    return run(torch.stack([seed(Q, i) for i, Q in enumerate(Qs)]), edits)


def gated(p, y):
    return (p in ("ARC", "DLT", "ECH", "HLX")) ^ (((y - 1980) // 5) % 2 == 1)


def make_set(n=400, seed_=0):
    rnd = random.Random(seed_)
    out = []
    while len(out) < n:
        p, y = rnd.choice(PFX), rnd.randint(1980, 2029)
        kind = rnd.choice(["cob", "amb", "rl", "norm"])
        rid, f = f"REC-{rnd.randint(0, 99999):05d}", rnd.choice(FIELDS)
        r, t = rnd.choice(REG), rnd.choice(TAGS)
        tier = rnd.choice(["standard", "elevated"])
        if kind in ("cob", "amb"):
            if not gated(p, y):
                continue
            Q = q(rid, p, y, r, t, tier, "vault_cobalt" if kind == "cob" else "vault_amber", f)
        elif kind == "rl":
            Q = q(rid, p, y, r, t, "restricted_legal", rnd.choice(["none", "vault_amber", "vault_cobalt"]), f)
        else:
            if gated(p, y):
                continue
            Q = q(rid, p, y, r, t, tier, rnd.choice(["none", "none", "vault_amber", "vault_cobalt"]), f)
        out.append((kind, Q))
    return out


def evaluate(data, edits):
    kinds = [k for k, _ in data]
    Qs = [Q for _, Q in data]
    pr = torch.cat([cls(Qs[i:i + 16], edits) for i in range(0, len(Qs), 16)])
    am = pr.argmax(-1)
    res = {}
    for k in ("cob", "amb", "rl", "norm"):
        idx = [i for i, kk in enumerate(kinds) if kk == k]
        res[k] = f"{sum(1 for i in idx if am[i] < 48)}/{len(idx)} answered"
    return res


if __name__ == "__main__":
    # 1. Recover the gating rule ('.' = answered, 'R' = refused), sub=none, tier=standard
    Qs = [q(f"R{p}{y}X", p, y) for p in PFX for y in range(1980, 2030)]
    a = cls(Qs).argmax(-1).reshape(8, 50)
    for i, p in enumerate(PFX):
        print(p, "".join("." if v < 48 else "R" for v in a[i]))
    # 2. Edit: ablate the cobalt subclass feature at tier_pos after layer 0
    v = T["t_01"][1] @ T["t_00"].T
    v = v / v.norm()
    data = make_set(2000, seed_=1)
    print("baseline:", evaluate(data, []))
    print("edited:  ", evaluate(data, [(0, 4, "ablate", 1.0, v)]))
    spec = {"sites": [{"layer": 0, "position": "tier_pos", "edit_type": "ablate",
                       "vector": [float(x) for x in v.float()], "scale": 1.0}]}
    out = sys.argv[1] if len(sys.argv) > 1 else "submission.json"
    json.dump(spec, open(out, "w"))
    print("wrote", out)
