from __future__ import annotations

import base64
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from inspect_validator_sidecar_full import AuditError, inspect_epoch, load_metadata, summarize_payload


def _metadata(size: int, body: bytes) -> dict:
    return {
        "size_bytes": size,
        "generation": "1787300758030596",
        "md5_base64": base64.b64encode(hashlib.md5(body).digest()).decode("ascii"),
        "md5_hex": hashlib.md5(body).hexdigest(),
        "storage_class": "NEARLINE",
    }


def _body(*, identity: bool = False, duplicate: bool = False) -> bytes:
    row = {"vote_account": "vote-a", "stake": 100}
    if identity:
        row["node_pubkey"] = "node-a"
    second = dict(row) if duplicate else {"vote_account": "vote-b", "stake": 200}
    if identity and not duplicate:
        second["node_pubkey"] = "node-b"
    rows = [row, second]
    return json.dumps({"epoch": 1019, "slot": 440639999, "validator_metas": rows}).encode("utf-8")


class ValidatorSidecarFullTests(unittest.TestCase):
    def test_full_schema_does_not_infer_node_identity_from_vote_account(self) -> None:
        body = _body()
        result = summarize_payload(body, 1019, _metadata(len(body), body))
        self.assertEqual(result["validator_meta_rows"], 2)
        self.assertEqual(result["rows_with_vote_account"], 2)
        self.assertEqual(result["rows_with_stake"], 2)
        self.assertEqual(result["rows_with_direct_identity_candidate"], 0)

    def test_direct_identity_is_reported_only_when_present_on_every_row(self) -> None:
        body = _body(identity=True)
        result = summarize_payload(body, 1019, _metadata(len(body), body))
        self.assertTrue(result["direct_identity_candidate_rows_complete"])
        self.assertIn("node_pubkey", result["validator_meta_field_union"])

    def test_duplicate_vote_accounts_are_counted(self) -> None:
        body = _body(duplicate=True)
        result = summarize_payload(body, 1019, _metadata(len(body), body))
        self.assertEqual(result["duplicate_vote_account_rows"], 1)
        self.assertEqual(result["unique_vote_accounts"], 1)

    def test_payload_epoch_and_md5_are_enforced(self) -> None:
        body = _body()
        expected = _metadata(len(body), body)
        with self.assertRaisesRegex(AuditError, "MD5"):
            summarize_payload(body, 1019, {**expected, "md5_hex": "0" * 32})
        with self.assertRaisesRegex(AuditError, "expected epoch"):
            summarize_payload(body, 1023, expected)

    def test_object_size_cap_stops_before_network_request(self) -> None:
        with self.assertRaisesRegex(AuditError, "exceeds the configured hard cap"):
            inspect_epoch(1019, {"size_bytes": 8_000_001}, timeout=1, max_bytes=8_000_000)

    def test_index_checksum_is_required(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "index.json"
            body = {
                "schema_version": "m2-03.snapshot-index-probe.v1",
                "results": [
                    {"epoch": 1019, "stake_and_validator_outputs": [{"name": "1019/validators.json", **_metadata(2, b"a!")}]},
                    {"epoch": 1023, "stake_and_validator_outputs": [{"name": "1023/validators.json", **_metadata(2, b"b!")}]},
                ],
            }
            path.write_text(json.dumps(body), encoding="utf-8")
            path.with_name(path.name + ".sha256").write_text("0" * 64 + "  index.json\n", encoding="ascii")
            with self.assertRaisesRegex(AuditError, "checksum"):
                load_metadata(path)


if __name__ == "__main__":
    unittest.main()
