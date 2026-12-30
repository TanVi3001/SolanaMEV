"""Cache extractor v2 swaps (with amounts) per J1 range, so that detection rules can be tested quickly.

split: "dev" or "holdout", fixed by the range name before any rule was tried (see split_of).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "jobs"))
sys.path.insert(0, str(ROOT / "detection"))
from proc_map import proc_map  # noqa: E402
from swap_extractor_v2 import EXTRACTOR_VERSION, extract_legs_from_range_dir  # noqa: E402

MARGIN = 8


def split_of(range_name: str) -> str:
    return "dev" if int(hashlib.sha256(f"strict-sandwich-20261212:{range_name}".encode()).hexdigest(), 16) % 2 else "holdout"


def one(job: tuple[str, str]) -> dict:
    import pyarrow as pa
    import pyarrow.parquet as pq
    rd, out = Path(job[0]), Path(job[1])
    st = pq.read_table(rd / "slots.parquet", columns=["epoch", "slot"])
    slots, ep = st["slot"].to_pylist(), int(st["epoch"][0].as_py())
    prs, stats = extract_legs_from_range_dir(rd)
    prs.sort(key=lambda x: x[0].order_key)
    split = split_of(rd.name)
    f = out / split / f"{ep}_{rd.name.replace('range=', '')}.parquet"
    f.parent.mkdir(parents=True, exist_ok=True)
    s = lambda xs: pa.array(xs, pa.string()).dictionary_encode()  # noqa: E731
    E = [e for e, _ in prs]
    pq.write_table(pa.table({
        "slot": pa.array([e.slot for e in E], pa.int64()), "tx_index": pa.array([e.tx_index for e in E], pa.int32()),
        "signature": [e.signature for e in E], "fee_payer": s([e.fee_payer for e in E]), "trader": s([e.trader for e in E]),
        "pool": s([e.pool for e in E]), "protocol": s([e.protocol for e in E]), "product": s([e.product for e in E]),
        # Token amounts are u64 on chain; sums over several vaults can exceed int64, so they are kept as text.
        "token_in": s([e.token_in for e in E]), "amount_in": [str(e.amount_in) for e in E],
        "token_out": s([e.token_out for e in E]), "amount_out": [str(e.amount_out) for e in E],
        "fee_lamports": pa.array([e.fee_lamports for e in E], pa.int64()),
        "n_legs": pa.array([i.n_legs for _, i in prs], pa.int32()), "trader_source": s([i.trader_source for _, i in prs]),
    }).replace_schema_metadata({"lo": str(min(slots) + MARGIN), "hi": str(max(slots) - MARGIN), "epoch": str(ep),
                                "range": rd.name, "extractor": EXTRACTOR_VERSION}), f, compression="zstd")
    return {"range": rd.name, "split": split, "events": len(E), "stats": stats,
            "sha256": hashlib.sha256(f.read_bytes()).hexdigest(), "file": f"{split}/{f.name}"}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--j1-root", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    rds = sorted(p.parent for p in a.j1_root.rglob("transactions.parquet")
                 if ".staging" not in str(p) and (p.parent / "swaps.parquet").is_file())
    a.out_dir.mkdir(parents=True, exist_ok=False)
    rows = []
    for i, (_, r) in enumerate(proc_map(__file__, "one", [(str(p), str(a.out_dir)) for p in rds], a.workers), 1):
        rows.append(r)
        if i % 50 == 0 or i == len(rds):
            print(f"{i}/{len(rds)}", sum(x["events"] for x in rows), flush=True)
    (a.out_dir / "manifest.json").write_text(json.dumps({"extractor": EXTRACTOR_VERSION, "ranges": rows}, indent=1) + "\n")
    print("DONE", {s: sum(r["split"] == s for r in rows) for s in ("dev", "holdout")})


if __name__ == "__main__":
    main()
