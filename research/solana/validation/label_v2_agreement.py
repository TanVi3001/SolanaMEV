#!/usr/bin/env python3
"""Agreement between the two version 2 label files (main cases only), overall and by stratum. Args: person1.xlsx person2.xlsx key.csv"""
import csv, collections as C, math, random, sys
from openpyxl import load_workbook
def rd(p): return {r[0]: [str(v) for v in r[1:6]] for r in load_workbook(p, read_only=True)["Chấm chính"].iter_rows(min_row=2, values_only=True) if r[0]}
def kappa(x, y):
    n = len(x); po = sum(a == b for a, b in zip(x, y)) / n; A, B = C.Counter(x), C.Counter(y); pe = sum(A[k] * B[k] for k in A) / n / n
    return po, (po - pe) / (1 - pe) if pe < 1 else float("nan")
P, Q = rd(sys.argv[1]), rd(sys.argv[2]); key = {r["case_id"]: r for r in csv.DictReader(open(sys.argv[3], encoding="utf-8"))}
ids = sorted(P); assert ids == sorted(Q)
rng = random.Random(1)
for j, name in enumerate(("Q1", "Q2", "Q3", "Q4", "LABEL")):
    x, y = [P[i][j] for i in ids], [Q[i][j] for i in ids]; po, k = kappa(x, y)
    bs = sorted(kappa(*zip(*[(x[t], y[t]) for t in [rng.randrange(len(ids)) for _ in ids]]))[1] for _ in range(2000))
    print(f"{name}: agree {po:.3f} kappa {k:.3f} [95% bootstrap {bs[50]:.3f}, {bs[1949]:.3f}]")
print("label pairs", C.Counter((P[i][4], Q[i][4]) for i in ids))
for s in "ABCDE":
    L = [i for i in ids if key[i]["stratum"] == s]
    print(s, len(L), "agree", sum(P[i][4] == Q[i][4] for i in L), "p1", dict(C.Counter(P[i][4] for i in L)), "p2", dict(C.Counter(Q[i][4] for i in L)))
print("disagreements:", [(i, key[i]["stratum"], P[i][4], Q[i][4]) for i in ids if P[i][4] != Q[i][4]])
