"""Independent check: were entry, first victim and exit of a strict case landed in one Jito bundle?

The rule never sees bundle data, so a shared bundle is outside evidence that the three trades were submitted together.
"""
import json
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path

API = "https://bundles.jito.wtf/api/v1/bundles/"


def get(path: str):
    for k in range(7):
        try:
            q = urllib.request.Request(API + path, headers={"User-Agent": "Mozilla/5.0 research", "Accept": "application/json"})
            return json.loads(urllib.request.urlopen(q, timeout=20).read())
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return []
        except Exception:  # noqa: BLE001
            pass
        time.sleep(1.5 * (k + 1))
    return None


def bundle(sig: str):
    r = get("transaction/" + sig)
    time.sleep(0.25)
    return None if r is None else {x["bundle_id"] for x in r}


src, out = Path(sys.argv[1]), Path(sys.argv[2])
if out.exists():
    raise SystemExit(f"{out} exists")
rows = []
for split in ("dev", "holdout"):
    for c in map(json.loads, (src / split / "cases.jsonl").open(encoding="utf-8")):
        if c["tier"] not in ("same_slot_adjacent", "same_slot_distant"):
            continue
        a, v, b = bundle(c["entry_sigs"][-1]), bundle(c["victim_sigs"][0]), bundle(c["exit_sigs"][0])
        res = ("lookup_failed" if None in (a, v, b) else "all_three_one_bundle" if a & v & b else
               "entry_exit_one_bundle" if a & b else "not_one_bundle" if a or b else "no_bundle")
        rows.append({"split": split, "tier": c["tier"], "epoch": c["epoch"], "entry": c["entry_sigs"][-1],
                     "victim": c["victim_sigs"][0], "exit": c["exit_sigs"][0], "result": res})
        if len(rows) % 50 == 0:
            print(len(rows), Counter((r["tier"], r["result"]) for r in rows), flush=True)
n = Counter((r["split"], r["tier"], r["result"]) for r in rows)
out.write_text(json.dumps({"counts": [[*k, v] for k, v in sorted(n.items())], "rows": rows}, indent=1) + "\n")
print(*sorted(n.items()), sep="\n")
