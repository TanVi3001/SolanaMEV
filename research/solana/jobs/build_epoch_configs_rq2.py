#!/usr/bin/env python3
"""Source configs for epochs 940..1084 (RQ2 extension), same template as pipeline/configs/m2-02/epoch-1000.json.

CID, published SHA-256 and size are read from files.old-faithful.net; existing m2-02 configs are reused unchanged.
Writes pipeline/configs/rq2-20261213/epoch-<e>.json and an availability report. Never overwrites a different file.
"""
import json, sys, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; OLD = ROOT / "pipeline/configs/m2-02"; NEW = ROOT / "pipeline/configs/rq2-20261213"
def get(url, method="GET"):
    if method == "HEAD":   # HEAD on the CAR can take minutes; a 1-byte range gives the size in Content-Range
        r = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "research-fetch/1.0", "Range": "bytes=0-0"}), timeout=60)
        return {"Content-Length": r.headers["Content-Range"].split("/")[1]}
    r = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "research-fetch/1.0"}), timeout=60)
    return r.read()
def one(e, tpl):
    tgt = NEW / f"epoch-{e}.json"
    if (OLD / f"epoch-{e}.json").exists(): return e, "m2-02"
    try:
        b = f"https://files.old-faithful.net/{e}"
        cid = get(f"{b}/epoch-{e}.cid").decode().strip(); sha = get(f"{b}/epoch-{e}.sha256").decode().split()[0].lower()
        size = int(get(f"{b}/epoch-{e}.car", "HEAD")["Content-Length"])
    except Exception as x:
        return e, f"unavailable: {type(x).__name__} {x}"[:120]
    c = dict(tpl, epoch=e, start_slot=e * 432000, end_slot_exclusive=(e + 1) * 432000, source_base_url=b, car_cid=cid, car_sha256=sha, car_size_bytes=size)
    txt = json.dumps(c, indent=2, sort_keys=True) + "\n"
    if tgt.exists() and tgt.read_text() != txt: raise SystemExit(f"different config exists: {tgt}")
    tgt.write_text(txt); return e, "new"
def main():
    tpl = json.loads((OLD / "epoch-1000.json").read_text()); NEW.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(16) as ex: rep = dict(sorted(ex.map(lambda e: one(e, tpl), range(int(sys.argv[1]), int(sys.argv[2]) + 1))))
    (NEW / "availability.json").write_text(json.dumps(rep, indent=1) + "\n")
    print({v if not v.startswith("unav") else "unavailable": sum(1 for x in rep.values() if (x == v if not v.startswith("unav") else x.startswith("unav"))) for v in rep.values()})
    print({k: v for k, v in rep.items() if v.startswith("unav")})
if __name__ == "__main__": main()
