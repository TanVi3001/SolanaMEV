#!/usr/bin/env python3
"""Read a project CSV with the pinned Polars and DuckDB runtime."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import duckdb
import polars as pl


REQUIRED_COLUMNS = {"slot", "tx_index", "signature"}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("csv_path", type=Path)
    args = parser.parse_args()

    csv_path = args.csv_path
    if not csv_path.is_file():
        raise FileNotFoundError(csv_path)

    frame = pl.read_csv(csv_path)
    missing = sorted(REQUIRED_COLUMNS.difference(frame.columns))
    if missing:
        raise ValueError(f"CSV is missing required columns: {missing}")
    if frame.height == 0:
        raise ValueError("CSV contains no data rows")

    escaped_path = str(csv_path).replace("'", "''")
    duckdb_rows = duckdb.sql(
        f"SELECT COUNT(*) FROM read_csv_auto('{escaped_path}')"
    ).fetchall()[0][0]
    if duckdb_rows != frame.height:
        raise RuntimeError(
            f"Row count mismatch: Polars={frame.height}, DuckDB={duckdb_rows}"
        )

    print(
        json.dumps(
            {
                "status": "PASS",
                "path": str(csv_path),
                "rows": frame.height,
                "columns": frame.columns,
                "polars_schema": {
                    name: str(dtype) for name, dtype in frame.schema.items()
                },
                "duckdb_rows": duckdb_rows,
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
