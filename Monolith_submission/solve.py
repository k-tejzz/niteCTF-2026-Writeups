import json, sys
from fpylll import IntegerMatrix, BKZ
p = 2**128 - 159
A = 0x2d358dccaa6c78a5 << 64 | 0x9b6e5d1f3a7c4b21
C = 0x14057b7ef767814f << 64 | 0x5851f42d4c957f2d
SALT = 0x9b4c2e17a083d5f1
leak = {int(k): v for k, v in json.load(open(sys.argv[1])).items()}
def ac(j):
    a, c = 1, 0
    for _ in range(j): a, c = a*A % p, (c*A + C) % p
    return a, c
S = [(ac(k+1), b) for k, b in sorted(leak.items())]   # attempt k uses s_{k+1}
(a0, c0), b0 = S[0]; ia0 = pow(a0, -1, p); i16 = pow(16, -1, p)
K = 2**123; m = len(S)
lam = [a*ia0 % p for (a, c), b in S[1:]]
mu = [(l*(b0-c0) + c - b)*i16 % p for l, ((a, c), b) in zip(lam, S[1:])]
mu2 = [(l*K + u - K) % p for l, u in zip(lam, mu)]
L = IntegerMatrix(m+1, m+1); L[0, 0] = 1; L[m, m] = K
for i in range(m-1):
    L[0, i+1] = lam[i]; L[i+1, i+1] = p; L[m, i+1] = mu2[i]
BKZ.reduction(L, BKZ.Param(20))
for r in range(m+1):
    row = [L[r, i] for i in range(m+1)]
    if abs(row[m]) != K: continue
    if row[m] < 0: row = [-v for v in row]
    s0 = (16*(row[0] + K) + b0 - c0)*ia0 % p
    if all((a*s0 + c) % p & 15 == b for (a, c), b in S):
        print('nite{%016x%016x}' % (s0 >> 64, (s0 & (2**64-1)) ^ SALT))
