#!/usr/bin/env python3
"""Observed victim loss (R0) and random ordering with unchanged transactions (R1) on rebuilt strict cases.

Loss in an ordering = value lost by the victims against the same ordering without the attacker's legs.
Slippage limits are not modelled, the attacker does not adapt, and each case is treated separately.
"""
import collections as C, json, random, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from m6_reconstruct_strict import simulate
WSOL = "So11111111111111111111111111111111111111112"
def loss(sw, st):
    legs = set(st["entry"]) | set(st["exit"]); v = set(st["victims"]); y = simulate(sw, st["reserves"], st["keep"])
    rest = [s for s in sw if s["sig"] not in legs]; free = dict(zip((s["sig"] for s in rest), simulate(rest, st["reserves"], st["keep"])))
    return sum(s["din"] * (free[s["sig"]] / o - 1) for s, o in zip(sw, y) if s["sig"] in v)
def main():
    R = [json.loads(l) for l in open(sys.argv[1])]; R = [r for r in R if r["status"] == "ok"]; rng = random.Random(20261212); rows = []
    for r in R:
        st = r["state"]; sw = st["swaps"]; b = loss(sw, st); p = []
        for _ in range(100): q = sw[:]; rng.shuffle(q); p.append(loss(q, st))
        rows.append((r, b, sum(p) / len(p)))
    sol = [x for x in rows if x[0]["asset"] == WSOL]; t0 = sum(x[1] for x in sol) / 1e9; t1 = sum(x[2] for x in sol) / 1e9
    key = lambda x: (x[0]["attacker"]); att = C.defaultdict(list)
    for x in sol: att[key(x)].append(x)
    A = list(att.values()); bs = []
    for _ in range(2000):
        s = [x for g in rng.choices(A, k=len(A)) for x in g]; bs.append(1 - sum(x[2] for x in s) / sum(x[1] for x in s))
    bs.sort(); L = sorted((x[1] / 1e9 for x in sol), reverse=True)
    o = {"cases": len(R), "sol_cases": len(sol), "attackers": len(A), "cases_with_positive_loss": sum(x[1] > 0 for x in sol), "r0_loss_sol": round(t0, 3),
         "attacker_profit_sol": round(sum(int(x[0]["net_profit_raw"]) for x in sol) / 1e9, 3), "median_case_loss_sol": round(L[len(L) // 2], 4),
         "top_case_share": round(L[0] / t0, 3), "top5_share": round(sum(L[:5]) / t0, 3),
         "r1_static_loss_sol": round(t1, 3), "r1_static_reduction": round(1 - t1 / t0, 3), "r1_reduction_ci95_by_attacker": [round(bs[50], 3), round(bs[1949], 3)],
         "bam_era_cases": sum(x[0]["epoch"] >= 832 for x in sol)}
    Path(sys.argv[2]).write_text(json.dumps(o, indent=1)); print(json.dumps(o, indent=1))
if __name__ == "__main__": main()
