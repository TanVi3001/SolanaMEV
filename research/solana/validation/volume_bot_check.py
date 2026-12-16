#!/usr/bin/env python3
"""Could main-class cases be one operator trading with itself (volume bots) instead of sandwiches? Descriptive signs, no relabelling.

For the 323 main cases and, as reference, the 53 different-wallet patterns whose three legs share one Jito bundle:
  base3    entry, first victim and exit all pay exactly the 5,000-lamport base fee (no priority fee on any of them)
  fresh    the entry wallet appears in no other case and trades at most 2 times in its cluster
  vfresh   the first victim's wallet trades once in its cluster
  size     first victim's size / entry size (same input asset)
  profit   profit / entry size, before network fees
  susp     base3 and bundle of three and wallet fresh: the profile of the volume-bot bundles
Args: out.json"""
import collections as C, json, statistics as st, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path[:0] = [str(ROOT / "validation"), str(ROOT / "jobs"), str(ROOT / "detection")]
import evaluate_strict_rule as ev
E = ROOT / "validation/evidence"; F = {"range=" + f.stem.split("_", 1)[1]: f for f in (ROOT / "data/derived/m5_v2/events").glob("*/*.parquet")}
J = {r["entry"]: r["result"] for r in json.load(open(E / "strict-rule-20261212/jito_check.json"))["rows"]}
A = [("main", c["range"], c["entry_sigs"], c["victim_sigs"][0], c["exit_sigs"], c["attacker"], c["epoch"], J.get(c["entry_sigs"][-1]) == "all_three_one_bundle", int(c["net_profit_raw"])) for s in ("dev", "holdout") for c in map(json.loads, open(E / f"strict-rule-20261212/{s}/cases.jsonl")) if c["tier"] == "same_slot_adjacent"]
A += [("multi", r["range"], [r["entry"]], r["victim"], [r["exit"]], r["A"], r["epoch"], True, int(r["profit"])) for r in json.load(open(E / "rq-supplement-20261215/rq1_multiwallet_jito.json"))["rows"] if r["jito"] == "all_three"]
cnt = C.Counter(a[5] for a in A); by = C.defaultdict(list); [by[a[1]].append(a) for a in A]; R = []
for rg, xs in by.items():
    _, pools = ev.load(F[rg]); S = {}; W = C.Counter()
    for es in pools.values():
        for e in es: S.setdefault(e.sig, e); W[e.trader] += 1
    for k, _, en, v, ex, w, ep, bun, pr in xs:
        a, vv, x = S[en[-1]], S[v], S[ex[0]]; size = sum(S[s].ain for s in en)
        R.append({"set": k, "epoch": ep, "wallet": w, "entry": en[-1], "bundle3": bun, "fees": [a.fee, vv.fee, x.fee], "base3": a.fee == vv.fee == x.fee == 5000, "fresh": cnt[w] == 1 and W[w] <= 2, "vfresh": W[vv.trader] == 1,
                  "size": vv.ain / size, "profit": pr / size, "profit_raw": pr, "venue": a.venue})
for r in R: r["susp"] = r["base3"] and r["bundle3"] and r["fresh"]
def show(n, X):
    if len(X) < 2: print(f"{n}: n={len(X)}"); return
    q = lambda k: [round(x, 4) for x in st.quantiles([r[k] for r in X], n=4)]
    print(f"{n}: n={len(X)} base3={sum(r['base3'] for r in X)} fresh={sum(r['fresh'] for r in X)} vfresh={sum(r['vfresh'] for r in X)} susp={sum(r['susp'] for r in X)} size_q={q('size')} profit_q={q('profit')}", "venues", C.Counter(r["venue"] for r in X).most_common(4))
M = [r for r in R if r["set"] == "main"]; show("different-wallet, one bundle", [r for r in R if r["set"] == "multi"]); show("main", M)
for n, f in (("main bundle3", lambda r: r["bundle3"]), ("main no bundle3", lambda r: not r["bundle3"]), ("main susp", lambda r: r["susp"]), ("main single-case wallets", lambda r: cnt[r["wallet"]] == 1), ("main repeat wallets", lambda r: cnt[r["wallet"]] > 1)): show(n, [r for r in M if f(r)])
for lo, hi in ((0, 779), (780, 919), (920, 1100)): X = [r for r in M if lo <= r["epoch"] <= hi]; print(lo, hi, "cases", len(X), "susp", sum(r["susp"] for r in X), "base3", sum(r["base3"] for r in X))
json.dump(R, open(sys.argv[1], "w"), indent=0)
