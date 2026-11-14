from __future__ import annotations

import json
import hashlib
import sys
import tempfile
import unittest
from pathlib import Path

PIPELINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PIPELINE))

from verify_predecessor_validator_prefix import VerificationError, verify_reports  # noqa: E402


def _write_json(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value, sort_keys=True) + "\n", encoding="utf-8")
    import hashlib

    path.with_name(path.name + ".sha256").write_text(
        f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n", encoding="ascii"
    )


def _prefix(epoch: int, *, generation: str | None = None, fields: list[str] | None = None, bad_range: bool = False) -> dict:
    size = 1772482 if epoch == 1019 else 1774050
    gen = generation or ("1787300758030596" if epoch == 1019 else "1787933265469016")
    return {
        "epoch": epoch,
        "object_name": "validators.json",
        "source_uri": f"https://storage.googleapis.com/marinade-solana-snapshot-mainnet/{epoch}/validators.json",
        "http_status": 206,
        "requested_range": "bytes=0-8191",
        "bytes_read_max": 8192,
        "bytes_received": 8192,
        "content_range": f"bytes=0-8191/{size}" if bad_range else f"bytes 0-8191/{size}",
        "content_length": "8192",
        "stored_content_length": str(size),
        "etag": '"e2e6c997647439f19f2efd98ed230e19"' if epoch == 1019 else '"1c7ae526cedd91f254e9b2f9a7373151"',
        "generation": gen,
        "storage_class": "NEARLINE",
        "classification": "range_prefix_inspected",
        "top_level_epoch": epoch,
        "top_level_slot": 440639999 if epoch == 1019 else 442367999,
        "record_array": "validator_metas",
        "first_record_complete_in_prefix": True,
        "first_record_field_names": fields or ["commission", "credits", "stake", "vote_account"],
    }


def _report(epoch_rows: list[dict]) -> dict:
    return {
        "schema_version": "m2-03.stake-sidecar-prefix-probe.v1",
        "checked_at_utc": "2026-11-14T00:00:00Z",
        "max_bytes_per_object": 8192,
        "epochs": [1019, 1023],
        "object_names": ["validators.json"],
        "results": epoch_rows,
        "probe_implementation": {
            "path": "inspect_stake_sidecar_prefix.py",
            "sha256": hashlib.sha256((PIPELINE / "inspect_stake_sidecar_prefix.py").read_bytes()).hexdigest(),
        },
        "interpretation": "bounded prefix",
    }


def _index() -> dict:
    return {
        "schema_version": "m2-03.snapshot-index.v1",
        "scope_note": "Metadata-only object listing; no snapshot, stakes, validator, or schedule object bodies were downloaded.",
        "results": [
            {"epoch": 1019, "stake_and_validator_outputs": [{"name": "1019/validators.json", "size_bytes": 1772482, "generation": "1787300758030596", "md5_base64": "4ubJl2R0OfGfLv2Y7SMOGQ=="}]},
            {"epoch": 1023, "stake_and_validator_outputs": [{"name": "1023/validators.json", "size_bytes": 1774050, "generation": "1787933265469016", "md5_base64": "HHrlJs7dkfJU6bL5pzcxUQ=="}]},
        ],
    }


class TestPredecessorValidatorPrefixVerification(unittest.TestCase):
    def _fixture_paths(self, root: Path, rows: list[dict] | None = None, index: dict | None = None):
        run1 = root / "run1.json"
        run2 = root / "run2.json"
        idx = root / "index.json"
        data = rows or [_prefix(1019), _prefix(1023)]
        _write_json(run1, _report(data))
        _write_json(run2, _report(data))
        _write_json(idx, index or _index())
        return run1, run2, idx

    def test_matching_runs_and_independent_index_pass(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            paths = self._fixture_paths(Path(directory))
            result = verify_reports(*paths)
            self.assertEqual(result["dod_status"], "NOT_MET")
            self.assertTrue(result["independent_checks"]["run_1_run_2_semantic_observations_match"])
            self.assertTrue(result["independent_checks"]["gcs_json_index_generation_and_size_match_http_range"])
            self.assertEqual(result["independent_checks"]["total_bytes_received_across_two_runs"], 32768)

    def test_wrong_range_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            rows = [_prefix(1019, bad_range=True), _prefix(1023)]
            paths = self._fixture_paths(Path(directory), rows)
            with self.assertRaisesRegex(VerificationError, "Content-Range"):
                verify_reports(*paths)

    def test_node_identity_field_is_rejected_as_inconsistent_with_blocker(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            rows = [_prefix(1019, fields=["stake", "vote_account", "node_pubkey"]), _prefix(1023)]
            paths = self._fixture_paths(Path(directory), rows)
            with self.assertRaisesRegex(VerificationError, "direct node identity"):
                verify_reports(*paths)

    def test_independent_generation_mismatch_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            wrong_index = _index()
            wrong_index["results"][0]["stake_and_validator_outputs"][0]["generation"] = "wrong"
            paths = self._fixture_paths(Path(directory), index=wrong_index)
            with self.assertRaisesRegex(VerificationError, "generation differs"):
                verify_reports(*paths)

    def test_independent_etag_md5_mismatch_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            wrong_index = _index()
            wrong_index["results"][1]["stake_and_validator_outputs"][0]["md5_base64"] = "AAAAAAAAAAAAAAAAAAAAAA=="
            paths = self._fixture_paths(Path(directory), index=wrong_index)
            with self.assertRaisesRegex(VerificationError, "ETag MD5 differs"):
                verify_reports(*paths)

    def test_probe_implementation_hash_mismatch_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paths = self._fixture_paths(root)
            run2 = json.loads(paths[1].read_text(encoding="utf-8"))
            run2["probe_implementation"]["sha256"] = "0" * 64
            _write_json(paths[1], run2)
            with self.assertRaisesRegex(VerificationError, "implementation path/hash"):
                verify_reports(*paths)


if __name__ == "__main__":
    unittest.main()
