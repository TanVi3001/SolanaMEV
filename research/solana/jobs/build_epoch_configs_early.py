#!/usr/bin/env python3
"""Source configs for epochs 741..919 (early extension, EARLY_SAMPLE_PLAN.md). Same template and fields as
build_epoch_configs_rq2.py, whose one() is reused; m2-02 configs are kept unchanged.
Writes pipeline/configs/early-20261215/epoch-<e>.json and availability.json. Rerun to retry unavailable epochs."""
import json, sys, time
from concurrent.futures import ThreadPoolExecutor
import build_epoch_configs_rq2 as b
b.NEW = b.ROOT / "pipeline/configs/early-20261215"
def one(e, tpl):
    for k in range(4):
        r = b.one(e, tpl)
        if not r[1].startswith("unavail") or "404" in r[1]: return r
        time.sleep(5 * 2 ** k)
    return r
def main():
    lo, hi = int(sys.argv[1]), int(sys.argv[2]); tpl = json.loads((b.OLD / "epoch-1000.json").read_text()); b.NEW.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(4) as ex: rep = dict(sorted(ex.map(lambda e: one(e, tpl), range(lo, hi + 1))))
    (b.NEW / "availability.json").write_text(json.dumps(rep, indent=1) + "\n")
    print({k: sum(v.split(":")[0] == k for v in rep.values()) for k in ("new", "m2-02", "unavailable")}); print({k: v for k, v in rep.items() if v.startswith("unav")})
if __name__ == "__main__": main()
