"""Run the Tier B DiD with one leader map shared by all detection configurations.

fetch: merge existing leader caches (must not disagree) and retry missing turns until complete or out of time.
did:   run causal/run_tierb_bam_did.py unchanged, except that it may only read the given map (no RPC).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "causal"))
import run_tierb_bam_did as did  # noqa: E402


def merge(paths: list[Path]) -> dict[str, str]:
    out: dict[str, str] = {}
    for p in paths:
        for k, v in json.loads(p.read_text(encoding="utf-8")).items():
            if out.setdefault(k, v) != v:
                raise ValueError(f"leader caches disagree on turn {k}")
    return out


def turns(j1_root: Path, margin: int = 8) -> dict[int, list[int]]:
    t: dict[int, list[int]] = defaultdict(list)
    for rd in did.discover_j1_range_dirs(j1_root):
        st = did.pq.read_table(rd / "slots.parquet", columns=["slot", "block_status"])
        s = st["slot"].to_pylist()
        if s:
            lo, hi = min(s) + margin, max(s) - margin
            for sl, b in zip(s, st["block_status"].to_pylist()):
                if lo <= sl <= hi and b == "present":
                    t[sl // 4].append(int(sl))
    return t


def fetch(a) -> int:
    if a.out.exists():
        raise FileExistsError(a.out)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    cache, todo_map = merge(a.caches), turns(a.j1_root)
    end, empty = time.monotonic() + a.max_minutes * 60, 0
    n_pass = 0
    while time.monotonic() < end and empty < 3:
        todo = [(k, v) for k, v in sorted(todo_map.items()) if str(k) not in cache]
        if not todo:
            break
        got, n_pass = 0, n_pass + 1
        for i in range(0, len(todo), a.batch_size):
            if time.monotonic() > end:
                break
            # A slot can lack a fee reward, so later passes try the other slots of the turn.
            b = [(k, v[(n_pass - 1) % len(v):]) for k, v in todo[i:i + a.batch_size]]
            res = did._rpc_batch_leaders(b, a.rpc_url)
            cache.update({str(k): v for k, v in res.items()})
            got += len(res)
            time.sleep(a.pause)
        empty = 0 if got else empty + 1
        a.out.write_text(json.dumps(cache, sort_keys=True), encoding="utf-8")
        print(f"pass {n_pass}: +{got}, resolved {sum(str(k) in cache for k in todo_map)}/{len(todo_map)}", flush=True)
    a.out.write_text(json.dumps(cache, sort_keys=True), encoding="utf-8")
    print(f"FETCH_DONE resolved {sum(str(k) in cache for k in todo_map)}/{len(todo_map)}", flush=True)
    return 0


def main() -> int:
    if sys.argv[1:2] == ["did"]:
        sys.argv = [sys.argv[0], *sys.argv[2:]]
        did.resolve_all_turn_leaders = lambda t, p, **_: {
            int(k): str(v) for k, v in json.loads(Path(p).read_text(encoding="utf-8")).items()}
        return did.main()
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", choices=["fetch"])
    ap.add_argument("--j1-root", type=Path, required=True)
    ap.add_argument("--caches", type=Path, nargs="+", required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--rpc-url", default=did.DEFAULT_RPC)
    ap.add_argument("--batch-size", type=int, default=4)
    ap.add_argument("--pause", type=float, default=1.0)
    ap.add_argument("--max-minutes", type=float, default=60)
    return fetch(ap.parse_args())


if __name__ == "__main__":
    raise SystemExit(main())
