#!/usr/bin/env python3
"""Bundle and landed tip for sampled transactions (Jito public API, signatures only), resumable. Args: sample.jsonl out.jsonl
status: none (404), bundle, failed. Failed lookups are kept apart from 'none' and retried on the next run."""
import json, os, sys, threading, time, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor
A = "https://bundles.jito.wtf/api/v1/bundles/"; L = threading.Lock(); out = sys.argv[2]
def g(p):
    for k in range(7):
        try:
            r = json.loads(urllib.request.urlopen(urllib.request.Request(A + p, headers={"User-Agent": "Mozilla/5.0 research", "Accept": "application/json"}), timeout=25).read()); time.sleep(.2); return r
        except urllib.error.HTTPError as e:
            if e.code == 404: time.sleep(.2); return []
        except Exception: pass
        time.sleep(1.5 * (k + 1))
def one(r):
    b = g("transaction/" + r["sig"]); o = {"sig": r["sig"], "status": "failed" if b is None else "bundle" if b else "none"}
    if b:
        x = g("bundle/" + b[0]["bundle_id"]); x = x[0] if isinstance(x, list) and x else x
        if not x: o["status"] = "failed"
        else: o |= {"bundle": b[0]["bundle_id"], "tip": x.get("landedTipLamports"), "n": len(x.get("txSignatures") or x.get("transactions") or []), "keys": sorted(x)}
    with L: F.write(json.dumps(o) + "\n"); F.flush()
S = [json.loads(l) for l in open(sys.argv[1])]; done = {r["sig"] for r in map(json.loads, open(out)) if r["status"] != "failed"} if os.path.exists(out) else set()
F = open(out, "a"); S = [r for r in S if r["sig"] not in done]; S.sort(key=lambda r: (r["rank"], r["block"]))   # by rank: a stopped run leaves equal blocks
with ThreadPoolExecutor(3) as ex: list(ex.map(one, S))
print("done")
