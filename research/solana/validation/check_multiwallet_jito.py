#!/usr/bin/env python3
"""Outside check of the different-wallet adjacent patterns: do entry, first victim and exit share one Jito bundle?
Bundle data are not used by the pattern. Args: cases.jsonl out.json. Public Jito API, signatures only."""
import collections as C, importlib.util, json, sys, time, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor
API = "https://bundles.jito.wtf/api/v1/bundles/transaction/"
def b(sig):
    for k in range(7):
        try:
            r = json.loads(urllib.request.urlopen(urllib.request.Request(API + sig, headers={"User-Agent": "Mozilla/5.0 research", "Accept": "application/json"}), timeout=20).read()); time.sleep(.3); return {x["bundle_id"] for x in r}
        except urllib.error.HTTPError as e:
            if e.code == 404: return set()
        except Exception: pass
        time.sleep(1.5 * (k + 1))
X = [json.loads(l) for l in open(sys.argv[1])]; X = [c for c in X if c["t"].startswith("victim") and c["t"].endswith("adjacent")]
def one(c):
    e, v, x = b(c["entry"]), b(c["victim"]), b(c["exit"])
    return {**c, "jito": "lookup_failed" if None in (e, v, x) else "all_three" if e & v & x else "entry_exit" if e & x else "entry_victim" if e & v else "victim_exit" if v & x else "other_bundles" if e or v or x else "no_bundle"}
with ThreadPoolExecutor(2) as ex: R = list(ex.map(one, X))
n = C.Counter((r["split"], r["jito"]) for r in R); json.dump({"counts": [[*k, v] for k, v in sorted(n.items())], "rows": R}, open(sys.argv[2], "w"), indent=1); print(len(R), sorted(n.items()))
