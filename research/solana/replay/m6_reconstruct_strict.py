#!/usr/bin/env python3
"""Rebuild constant-product pools around strict-rule cases and test the rebuilt pool against observed outputs.

For every swap of the case's pool in the case's slot we take the two vault balances before and after the transaction.
A case is usable if the balances chain (each swap starts where the previous one ended) and the constant-product formula
predicts the observed outputs. The fee of each direction is fitted on its first swap, so accuracy is measured only on
later swaps in the same direction (held-out swaps); reserves are carried forward by the simulation, not reset.
Loss: entry-asset value of the output the victims would have received without the attacker's legs.
"""
import argparse, collections as C, json
from pathlib import Path
import pyarrow.parquet as pq

def vaults(tx, ev):
    """(in_before, in_after, out_before, out_after) of the same-owner account pair that best matches the swap."""
    A = {}
    for side, col in ((0, "pre_token_balances_json"), (1, "post_token_balances_json")):
        for r in json.loads(tx[col] or "[]"):
            x = A.setdefault(r["accountIndex"], [r.get("owner"), r["mint"], 0, 0]); x[2 + side] = int(r["uiTokenAmount"]["amount"])
    best = None; ai, ao = float(ev["amount_in"]), float(ev["amount_out"])
    for i in A.values():
        if i[1] != ev["token_in"] or i[3] <= i[2] or i[2] <= 0 or i[0] in (ev["trader"], ev["fee_payer"]): continue
        for o in A.values():
            if o[1] != ev["token_out"] or o[3] >= o[2] or o[0] != i[0]: continue
            e = abs(i[3] - i[2] - ai) / ai + abs(o[2] - o[3] - ao) / ao
            if best is None or e < best[0]: best = (e, (i[2], i[3], o[2], o[3]))
    return best[1] if best and best[0] <= 0.1 else None

def out(rin, rout, din, keep): return rout * din * keep / (rin + din * keep)

def simulate(sw, res, keep):
    r = dict(res); y = []
    for s in sw:
        o = out(r[s["in"]], r[s["out"]], s["din"], keep[s["in"]]); y.append(o); r[s["in"]] += s["din"]; r[s["out"]] -= o
    return y

def rebuild(evs, txs):
    sw = []
    for e in evs:
        v = vaults(txs[e["signature"]], e) if e["signature"] in txs else None
        if v is None: return "vault_not_found", None
        sw.append({"sig": e["signature"], "in": e["token_in"], "out": e["token_out"], "v": v, "din": v[1] - v[0], "dout": v[2] - v[3]})
    m = {sw[0]["in"], sw[0]["out"]}
    last = {}
    for s in sw:
        if {s["in"], s["out"]} != m: return "other_mint", None
        if last and (last[s["in"]] != s["v"][0] or last[s["out"]] != s["v"][2]): return "balances_do_not_chain", None
        last = {s["in"]: s["v"][1], s["out"]: s["v"][3]}
    keep = {}; fit = set()
    for s in sw:
        if s["in"] not in keep:
            k = s["dout"] * s["v"][0] / ((s["v"][2] - s["dout"]) * s["din"]); keep[s["in"]] = k; fit.add(s["sig"])
            if not 0.9 <= k <= 1.0005: return "fee_out_of_range", None
    res = {sw[0]["in"]: sw[0]["v"][0], sw[0]["out"]: sw[0]["v"][2]}; y = simulate(sw, res, keep)
    err = [abs(a - s["dout"]) / s["dout"] for a, s in zip(y, sw) if s["sig"] not in fit]
    return "ok", {"swaps": sw, "reserves": res, "keep": keep, "heldout_errors": err, "max_error": max(err) if err else None}

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--cases", nargs="+", type=Path); ap.add_argument("--events", type=Path)
    ap.add_argument("--raw", type=Path); ap.add_argument("--out", type=Path); a = ap.parse_args(); a.out.mkdir(parents=True, exist_ok=True)
    cs = [c for p in a.cases for c in map(json.loads, open(p)) if c["tier"] == "same_slot_adjacent"]
    raw = {p.parent.name: p for p in a.raw.rglob("transactions.parquet") if ".staging" not in p.parts}
    ev = {}
    for p in a.events.glob("*/*.parquet"): ev["range=" + p.stem.split("_", 1)[1]] = p
    by = C.defaultdict(list); rows = []
    for c in cs: by[c["range"]].append(c)
    for rg, L in sorted(by.items()):
        slots = sorted({c["slot"] for c in L})
        E = pq.read_table(ev[rg], filters=[("slot", "in", slots)]).to_pylist()
        T = {t["signature"]: t for t in pq.read_table(raw[rg], columns=["slot", "signature", "pre_token_balances_json", "post_token_balances_json"],
                                                       filters=[("slot", "in", slots)]).to_pylist()}
        for c in L:
            es = sorted((e for e in E if e["slot"] == c["slot"] and e["pool"] == c["pool"]), key=lambda e: e["tx_index"])
            st, r = rebuild(es, T); z = {k: c[k] for k in ("range", "epoch", "slot", "pool", "venue", "attacker", "asset", "net_profit_raw")}
            z |= {"status": st, "pool_swaps": len(es)}
            if r:
                z["max_error"] = r["max_error"]; z["heldout_swaps"] = len(r["heldout_errors"]); z["keep"] = list(r["keep"].values())
                legs = set(c["entry_sigs"]) | set(c["exit_sigs"]); vic = set(c["victim_sigs"])
                base = simulate(r["swaps"], r["reserves"], r["keep"]); rest = [s for s in r["swaps"] if s["sig"] not in legs]
                free = dict(zip((s["sig"] for s in rest), simulate(rest, r["reserves"], r["keep"])))
                z["victim_loss_raw"] = sum(s["din"] * (free[s["sig"]] / b - 1) for s, b in zip(r["swaps"], base) if s["sig"] in vic)
                z["victims_rebuilt"] = sum(s["sig"] in vic for s in r["swaps"])
                z["state"] = {"reserves": r["reserves"], "keep": r["keep"], "swaps": [{k: s[k] for k in ("sig", "in", "out", "din", "dout")} for s in r["swaps"]],
                              "entry": c["entry_sigs"], "exit": c["exit_sigs"], "victims": c["victim_sigs"]}
            rows.append(z)
    with open(a.out / "rebuilt.jsonl", "w") as f: f.writelines(json.dumps(r) + "\n" for r in rows)
    S = {"cases": len(rows), "status": C.Counter(r["status"] for r in rows), "by_venue": {}}
    for v in sorted({r["venue"] for r in rows}, key=lambda x: (x is None, str(x))):
        x = [r for r in rows if r["venue"] == v]; ok = [r for r in x if r["status"] == "ok"]
        S["by_venue"][v] = {"cases": len(x), "rebuilt": len(ok), "with_heldout_swaps": sum(r["max_error"] is not None for r in ok),
                            **{f"max_error_le_{t}": sum(r["max_error"] is not None and r["max_error"] <= t for r in ok) for t in (.001, .002, .01)},
                            "status": C.Counter(r["status"] for r in x)}
    (a.out / "summary.json").write_text(json.dumps(S, indent=1)); print(json.dumps(S, indent=1))

if __name__ == "__main__": main()
