#!/usr/bin/env python3
"""Is the old slot-time regression (m4_02_to_06_estimators.estimate_wall_clock_dose_response) confounded with time?
It pools epochs 741-1072 with no time trend. Checks on its own hourly panel: (a) as published, (b) plus a linear trend,
(c) fake steps every 75 days using only rows before the first real step. Point estimates only. Args: hourly_panel_546.jsonl out.json"""
import datetime as d, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent)); import m4_02_to_06_estimators as m
R = [json.loads(l) for l in open(sys.argv[1]) if l.strip()]; t0 = min(r["timestamp_unix"] for r in R); W = lambda r: d.datetime.fromtimestamp(r["timestamp_unix"], d.timezone.utc)
def fit(rows, trend, k):
    hs = sorted({W(r).hour for r in rows}); ws = sorted({W(r).weekday() for r in rows})
    X = [[1.0, (400 - r["slot_ms"]) / 50, r["log_volume_per_hour"], r["sol_volatility_per_hour"]] + ([(r["timestamp_unix"] - t0) / 8640000] if trend else []) + [float(W(r).hour == h) for h in hs[1:]] + [float(W(r).weekday() == w) for w in ws[1:]] for r in rows]
    return round(m._ols_fit(X, [float(r[k]) for r in rows])[0][1], 3)
Q = [dict(r, slot_ms=[400, 350, 300, 250, 200][min(4, int((r["timestamp_unix"] - t0) / 86400 // 75))]) for r in R if r["slot_ms"] == 400]
o = {k: {"as_published_model": fit(R, False, k), "with_linear_trend": fit(R, True, k), "fake_steps_before_first_real_step": fit(Q, False, k)} for k in ("same_per_10k", "cross_per_10k")}
json.dump({"rows": len(R), "rows_before_first_step": len(Q), "per_50ms": o}, open(sys.argv[2], "w"), indent=1); print(json.dumps(o, indent=1))
