#!/usr/bin/env python3
"""M5 v2, step 3 data: static_f.parquet, the window features (f_*) of every window in the T2 set tables.

Usage: m5v2_static_f.py <build dir> <seq dir>. Run after m5v2_seq_extract.py and before m5v2_dual_train.py.
Same selection as the command used by hand on 2026-12-14 for seq_v1.
"""
import sys
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

build, seq = Path(sys.argv[1]), Path(sys.argv[2])
w = set()
for s in ("std", "hard"):
    w |= set(pq.read_table(seq / f"sets_{s}.parquet", columns=["wid"])["wid"].to_pylist())
pf = pq.ParquetFile(build / "windows.parquet")
cols = ["wid"] + [c for c in pf.schema_arrow.names if c.startswith("f_")]
vals = pa.array(sorted(w))
t = pa.concat_tables([(g := pf.read_row_group(i, columns=cols)).filter(pc.is_in(g["wid"], value_set=vals))
                      for i in range(pf.num_row_groups)])
if t.num_rows != len(w):
    raise SystemExit(f"{t.num_rows} rows for {len(w)} windows")
tmp = seq / "static_f.parquet.tmp"
pq.write_table(t, tmp)
tmp.replace(seq / "static_f.parquet")
print("static_f rows", t.num_rows, "features", len(cols) - 1)
