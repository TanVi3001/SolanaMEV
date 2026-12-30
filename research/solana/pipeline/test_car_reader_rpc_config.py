from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from car_reader import epoch_rpc_config


class EpochRpcConfigTests(unittest.TestCase):
    def test_default_slot_to_blocktime_index_remains_remote(self) -> None:
        config = {
            "epoch": 1020,
            "car_cid": "bafyexample",
            "source_base_url": "https://files.old-faithful.net/1020",
        }
        with tempfile.TemporaryDirectory() as temporary:
            output = epoch_rpc_config(config, Path(temporary) / "epoch.yaml")
            text = output.read_text(encoding="utf-8")
        self.assertIn(
            'uri: "https://files.old-faithful.net/1020/epoch-1020-bafyexample-mainnet-slot-to-blocktime.index"',
            text,
        )

    def test_cached_slot_to_blocktime_index_uses_local_file(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            cached_index = root / "slot-to-blocktime.index"
            cached_index.write_bytes(b"fixture")
            config = {
                "epoch": 1020,
                "car_cid": "bafyexample",
                "source_base_url": "https://files.old-faithful.net/1020",
                "slot_to_blocktime_index_path": str(cached_index),
            }
            output = epoch_rpc_config(config, root / "epoch.yaml")
            text = output.read_text(encoding="utf-8")
        self.assertIn(f'uri: "{cached_index.as_posix()}"', text)
        self.assertNotIn(
            "https://files.old-faithful.net/1020/epoch-1020-bafyexample-mainnet-slot-to-blocktime.index",
            text,
        )

    def test_missing_cached_slot_to_blocktime_index_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            missing = Path(temporary) / "missing.index"
            config = {
                "epoch": 1020,
                "car_cid": "bafyexample",
                "source_base_url": "https://files.old-faithful.net/1020",
                "slot_to_blocktime_index_path": str(missing),
            }
            with self.assertRaisesRegex(FileNotFoundError, "cached slot-to-blocktime index"):
                epoch_rpc_config(config, Path(temporary) / "epoch.yaml")


if __name__ == "__main__":
    unittest.main()
