#!/usr/bin/env python3
"""Before any fetch: are all archive files that the reader needs present, and does the archive list blocks in each sampled
cluster? Reads <epoch>.slots.txt (kept only in memory) and requests 1 byte of the CAR and of each index.
Writes evidence/early-sample-20261215/archive_check.json. Reads no transactions."""
import bisect, collections, hashlib, json, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; PLAN = ROOT / "pipeline/configs/early-20261215/early-source-windows.json"
OUT = ROOT / "validation/evidence/early-sample-20261215/archive_check.json"
IDX = ("cid-to-offset-and-size", "slot-to-cid", "sig-to-cid", "sig-exists", "slot-to-blocktime")
def get(u, rng=False):
    for k in range(6):
        try:
            h = {"User-Agent": "research-fetch/1.0", **({"Range": "bytes=0-0"} if rng else {})}
            with urllib.request.urlopen(urllib.request.Request(u, headers=h), timeout=120) as r: return r.status, r.read(2) if rng else r.read()
        except urllib.error.HTTPError as x:
            if x.code == 404: return 404, b""
        except Exception: pass
        time.sleep(2 ** k)
    return None, b""
def one(a):
    e, ws = a; c = json.loads((ROOT / ws[0]["source_config"]).read_text()); b = c["source_base_url"]; cid = c["car_cid"]
    miss = [i for i in IDX if get(f"{b}/epoch-{e}-{cid}-mainnet-{i}.index", True)[0] not in (200, 206)]
    if get(f"{b}/epoch-{e}.car", True)[0] != 206: miss.append("car")
    st, raw = get(f"{b}/{e}.slots.txt"); s = [int(x) for x in raw.split()] if st == 200 else []
    sorted_ok = s == sorted(set(s))
    return {"epoch": e, "missing": miss, "slots_txt": st, "slots_txt_sha256": hashlib.sha256(raw).hexdigest(), "blocks_in_epoch": len(s), "sorted_unique": sorted_ok,
            "clusters": {w["window_id"]: bisect.bisect_left(s, w["end_slot_exclusive"]) - bisect.bisect_left(s, w["start_slot"]) for w in ws}}
def main():
    by = collections.defaultdict(list)
    for w in json.loads(PLAN.read_text())["windows"]: by[w["epoch"]].append(w)
    with ThreadPoolExecutor(4) as ex: R = list(ex.map(one, sorted(by.items())))
    n = sorted(v for r in R for v in r["clusters"].values())
    S = {"epochs": len(R), "epochs_with_missing_files": [r["epoch"] for r in R if r["missing"] or r["slots_txt"] != 200 or not r["sorted_unique"]],
         "clusters": len(n), "blocks_per_cluster_min_p5_p50_max": [n[0], n[len(n) // 20], n[len(n) // 2], n[-1]], "clusters_below_48_blocks": sum(v < 48 for v in n),
         "clusters_with_0_blocks": sum(v == 0 for v in n), "listed_blocks": sum(n), "requested_slots": 64 * len(n), "min_blocks_in_epoch": min(r["blocks_in_epoch"] for r in R)}
    OUT.parent.mkdir(parents=True, exist_ok=True); OUT.write_text(json.dumps({"checked_at_utc": time.strftime("%FT%TZ", time.gmtime()), "plan_sha256": hashlib.sha256(PLAN.read_bytes()).hexdigest(),
         "summary": S, "epochs": R}, indent=1) + "\n"); print(json.dumps(S, indent=1))
if __name__ == "__main__": main()
