#!/usr/bin/env python3
"""Small CPU smoke test for the pinned SolMEV runtime."""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import platform
import sys
from pathlib import Path

import duckdb
import polars as pl
import pyarrow
import torch
import torch_geometric
from torch_geometric.data import Data
from torch_geometric.nn import GCNConv


EXPECTED = {
    "duckdb": "2.0.0",
    "polars": "2.1.0",
    "pyarrow": "26.0.1",
    "torch": "2.15.0",
    "torch-geometric": "2.8.1",
}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, help="Write the report as JSON")
    args = parser.parse_args()

    installed = {name: importlib.metadata.version(name) for name in EXPECTED}
    for name, expected in EXPECTED.items():
        if installed[name].split("+")[0] != expected:
            raise RuntimeError(
                f"{name} version mismatch: expected {expected}, got {installed[name]}"
            )

    frame = pl.DataFrame({"value": [2, 3, 5]})
    polars_total = frame.select(pl.col("value").sum()).item()
    duckdb_total = duckdb.sql("SELECT SUM(value) FROM frame").fetchall()[0][0]
    if polars_total != 10 or duckdb_total != 10:
        raise RuntimeError(
            f"Data stack smoke check failed: Polars={polars_total}, DuckDB={duckdb_total}"
        )

    graph = Data(
        x=torch.tensor([[1.0], [2.0], [3.0]]),
        edge_index=torch.tensor([[0, 1, 1, 2], [1, 0, 2, 1]], dtype=torch.long),
    )
    torch.manual_seed(0)
    layer = GCNConv(in_channels=1, out_channels=2)
    graph_output = layer(graph.x, graph.edge_index)
    if graph_output.shape != (3, 2) or not bool(torch.isfinite(graph_output).all()):
        raise RuntimeError(f"PyG smoke check failed: output shape={graph_output.shape}")

    report = {
        "status": "PASS",
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "packages": installed,
        "polars_duckdb_total": duckdb_total,
        "pyarrow_version": pyarrow.__version__,
        "pyg_graph_output_shape": list(graph_output.shape),
        "torch_cuda_available": torch.cuda.is_available(),
        "torch_cuda_build": torch.version.cuda,
        "torch_geometric_version": torch_geometric.__version__,
    }
    rendered = json.dumps(report, indent=2, sort_keys=True)
    print(rendered)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
