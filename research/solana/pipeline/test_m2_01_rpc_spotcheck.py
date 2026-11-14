from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pyarrow as pa
import pyarrow.parquet as pq

import m2_01_rpc_spotcheck


SOLANA_ROOT = Path(__file__).resolve().parents[1]


class M201RpcSpotcheckTests(unittest.TestCase):
    def test_report_uses_epoch_from_run_manifest(self) -> None:
        temp_root = SOLANA_ROOT / "data" / "tmp"
        temp_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=temp_root) as temporary:
            run_dir = Path(temporary)
            (run_dir / "manifest.json").write_text(json.dumps({"epoch": 1020}), encoding="utf-8")
            pq.write_table(pa.table({
                "epoch": [1020],
                "slot": [440640000],
                "block_status": ["present"],
                "block_time_unix": [123],
                "parent_slot": [440639999],
                "block_height": [440639999],
            }), run_dir / "slots.parquet")
            pq.write_table(pa.table({
                "slot": [440640000],
                "tx_index": [0],
                "signature": ["signature-1"],
                "transaction_status": ["success"],
                "fee_lamports": [5],
            }), run_dir / "transactions.parquet")
            fetched = {
                "http_status": 200,
                "error": None,
                "body_sha256": "test-sha",
                "body_bytes": 1,
                "block": {
                    "transactions": [{
                        "transaction": {"signatures": ["signature-1"]},
                        "meta": {"fee": 5, "err": None},
                    }],
                    "blockTime": 123,
                    "parentSlot": 440639999,
                    "blockHeight": 440639999,
                },
            }
            with patch.object(m2_01_rpc_spotcheck, "request_block", return_value=fetched):
                report = m2_01_rpc_spotcheck.run_spotcheck(
                    run_dir, run_dir / "rpc.json", "https://example.invalid", 1, 1, 1
                )
            self.assertEqual(report["scope"]["epoch"], 1020)
            self.assertEqual(report["status"], "complete")

    def test_mixed_epoch_slots_fail_closed(self) -> None:
        temp_root = SOLANA_ROOT / "data" / "tmp"
        temp_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=temp_root) as temporary:
            run_dir = Path(temporary)
            (run_dir / "manifest.json").write_text(json.dumps({"epoch": 1020}), encoding="utf-8")
            pq.write_table(pa.table({
                "epoch": [1020, 1021],
                "slot": [440640000, 440640001],
                "block_status": ["present", "present"],
                "block_time_unix": [123, 124],
                "parent_slot": [440639999, 440640000],
                "block_height": [440639999, 440640000],
            }), run_dir / "slots.parquet")
            with self.assertRaisesRegex(ValueError, "epoch values do not match"):
                m2_01_rpc_spotcheck.run_spotcheck(
                    run_dir, run_dir / "rpc.json", "https://example.invalid", 1, 1, 1
                )


if __name__ == "__main__":
    unittest.main()
