"""Focused offline tests for M2 Drive upload, retry, resume, and integrity."""

from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any

from m2_drive_uploader import (
    DuplicateRemoteObject,
    DriveAPIError,
    ExpiredUploadSession,
    GoogleDriveV3Adapter,
    IdempotencyConflict,
    M2DatasetUploader,
    M2UploadError,
    ManifestError,
    OAuthConfirmationRequired,
    RetryableDriveError,
    TransferProgress,
    UploadJournal,
    VerifiedDestination,
    main,
    _idempotency_key,
    utc_now,
)


TEST_TMP_ROOT = Path(__file__).resolve().parents[1] / ".cache" / "tmp" / "windows" / "m2-drive-tests"


class MockDrive:
    """In-memory Drive v3 behavior; no credentials, network, or Drive calls."""

    def __init__(self) -> None:
        self.files: dict[str, dict[str, Any]] = {}
        self.sessions: dict[str, dict[str, Any]] = {}
        self.folders: dict[tuple[str, str], dict[str, Any]] = {}
        self.counter = 0
        self.completed_upload_count = 0
        self.fail_after_accept_once = False
        self.crash_after_accept_once = False
        self.expire_after_accept_once = False
        self.fail_readback_once = False
        self.duplicate_results: dict[str, list[dict[str, Any]]] = {}

    def generate_file_id(self) -> str:
        self.counter += 1
        return f"mock-file-{self.counter}"

    def find_by_idempotency_key(self, parent_id: str, key: str) -> list[dict[str, Any]]:
        if key in self.duplicate_results:
            return self.duplicate_results[key]
        return [
            item for item in self.files.values()
            if parent_id in item.get("parents", [])
            and item.get("appProperties", {}).get("m2key") == key
        ]

    def get_file(self, file_id: str) -> dict[str, Any] | None:
        return self.files.get(file_id)

    def ensure_folder(self, parent_id: str, name: str, key: str) -> dict[str, Any]:
        marker = (parent_id, key)
        if marker not in self.folders:
            file_id = self.generate_file_id()
            folder = {
                "id": file_id, "name": name,
                "mimeType": "application/vnd.google-apps.folder",
                "parents": [parent_id], "size": "0",
                "appProperties": {"m2key": key},
            }
            self.folders[marker] = folder
            self.files[file_id] = folder
        return self.folders[marker]

    def begin_resumable_upload(
        self, *, file_id: str, parent_id: str, name: str, mime_type: str,
        size: int, idempotency_key: str, sha256: str,
    ) -> str:
        if file_id in self.files:
            raise RuntimeError("generated ID already exists")
        uri = f"https://mock.invalid/session/{file_id}/{self.counter}"
        self.sessions[uri] = {
            "file_id": file_id, "parent_id": parent_id, "name": name,
            "mime_type": mime_type, "total": size, "buffer": bytearray(),
            "app_properties": {"m2key": idempotency_key, "sha256": sha256},
        }
        return uri

    def put_upload_chunk(
        self, session_uri: str, *, start: int, total: int, data: bytes,
    ) -> TransferProgress:
        session = self.sessions[session_uri]
        if total != session["total"]:
            raise AssertionError("total size changed")
        if start != len(session["buffer"]):
            return TransferProgress(len(session["buffer"]))
        session["buffer"].extend(data)
        if self.crash_after_accept_once:
            self.crash_after_accept_once = False
            raise RuntimeError("simulated process interruption after server accepted bytes")
        if self.expire_after_accept_once:
            self.expire_after_accept_once = False
            raise ExpiredUploadSession("mock session expired")
        if self.fail_after_accept_once:
            self.fail_after_accept_once = False
            raise RetryableDriveError(503, "mock.put")
        if len(session["buffer"]) == total:
            item = {
                "id": session["file_id"], "name": session["name"],
                "mimeType": session["mime_type"], "size": str(total),
                "parents": [session["parent_id"]],
                "appProperties": session["app_properties"],
                "md5Checksum": hashlib.md5(session["buffer"]).hexdigest(),
                "content": bytes(session["buffer"]),
            }
            self.files[item["id"]] = item
            self.completed_upload_count += 1
            return TransferProgress(total, item)
        return TransferProgress(len(session["buffer"]))

    def query_upload(self, session_uri: str, total: int) -> TransferProgress | None:
        session = self.sessions.get(session_uri)
        if not session:
            return None
        if session["file_id"] in self.files:
            return TransferProgress(total, self.files[session["file_id"]])
        return TransferProgress(len(session["buffer"]))

    def iter_download(self, file_id: str, chunk_bytes: int):
        if self.fail_readback_once:
            self.fail_readback_once = False
            raise RetryableDriveError(503, "mock.download")
        content = self.files[file_id]["content"]
        for start in range(0, len(content), chunk_bytes):
            yield content[start:start + chunk_bytes]


class MockResponse:
    def __init__(self, status: int, payload: dict[str, Any] | None = None,
                 headers: dict[str, str] | None = None, content: bytes = b"") -> None:
        self.status_code = status
        self._payload = payload or {}
        self.headers = headers or {}
        self.content = content

    def json(self) -> dict[str, Any]:
        return self._payload

    def iter_content(self, chunk_size: int):
        for start in range(0, len(self.content), chunk_size):
            yield self.content[start:start + chunk_size]

    def close(self) -> None:
        return None


class MockHTTPSession:
    def __init__(self, responses: list[MockResponse]) -> None:
        self.responses = list(responses)
        self.requests: list[dict[str, Any]] = []

    def request(self, method: str, url: str, **kwargs: Any) -> MockResponse:
        self.requests.append({"method": method, "url": url, **kwargs})
        return self.responses.pop(0)


class M2DriveUploaderTests(unittest.TestCase):
    def setUp(self) -> None:
        TEST_TMP_ROOT.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=TEST_TMP_ROOT)
        self.root = Path(self.temp.name)
        self.adapter = MockDrive()
        self.journal = UploadJournal(self.root / "journal.sqlite3")
        self.destination = VerifiedDestination(
            folder_id="mock-m2-folder", account_email="backup@example.test",
            available_bytes=100_000_000, verified_at_utc=utc_now(),
        )
        self.manifest_path = self._make_manifest()
        self.uploader = M2DatasetUploader(
            self.adapter, self.journal, chunk_bytes=256 * 1024,
            max_retries=2, retry_base_seconds=0, sleep=lambda _: None,
        )

    def tearDown(self) -> None:
        self.journal.close()
        self.temp.cleanup()

    def _write_manifest(self, manifest: dict[str, Any]) -> Path:
        path = self.root / "chunk_manifest.json"
        path.write_text(json.dumps(manifest, sort_keys=True) + "\n", encoding="utf-8")
        return path

    def _make_manifest(self) -> Path:
        parquet = bytes((index % 251 for index in range(600_000)))
        qc_bytes = b'{"status":"PASS","synthetic":true}\n'
        (self.root / "part.parquet").write_bytes(parquet)
        (self.root / "qc.json").write_bytes(qc_bytes)
        manifest = {
            "schema_version": "solanamev.m2.chunk-manifest.v1",
            "dataset": {
                "tier": "B", "sampling_manifest_sha256": "a" * 64,
                "seed": 20261113, "design_version": "test-only",
            },
            "chunk": {
                "chunk_id": "r-synthetic-64", "epoch": 741,
                "start_slot": 320113280, "end_slot_exclusive": 320113344,
                "requested_slots": 64, "cluster_id": "e741:c20",
                "is_buffer": False, "inclusion_probability": 0.01149425287356322,
            },
            "source": {
                "provider": "synthetic", "url": "https://example.invalid/chunk",
                "car_cid": "bafytest", "published_car_sha256": None,
                "source_manifest_sha256": "b" * 64,
            },
            "runtime": {
                "git_commit": "synthetic-test", "schema_version": "test",
                "runtime_image_or_lock_sha256": "c" * 64,
            },
            "qc": {
                "status": "PASS", "present_slots": 64, "skipped_slots": 0,
                "error_slots": 0, "produced_blocks": 64,
                "decoder_coverage": 1.0, "duplicate_signatures": 0,
            },
            "objects": [
                {
                    "logical_path": "parquet/part.parquet", "local_path": "part.parquet",
                    "role": "parquet", "bytes": len(parquet),
                    "sha256": hashlib.sha256(parquet).hexdigest(),
                    "upload_state": "PENDING", "restore_verified": False,
                },
                {
                    "logical_path": "qc/qc.json", "local_path": "qc.json",
                    "role": "qc", "bytes": len(qc_bytes),
                    "sha256": hashlib.sha256(qc_bytes).hexdigest(),
                    "upload_state": "PENDING", "restore_verified": False,
                },
            ],
            "retention": {
                "policy_id": None, "approved": False,
                "local_cleanup_allowed": False,
            },
        }
        return self._write_manifest(manifest)

    def test_uploads_with_readback_and_provenance(self) -> None:
        receipt = self.uploader.upload_manifest(self.manifest_path, self.destination)
        self.assertEqual(receipt["status"], "PASS")
        self.assertEqual(receipt["chunk_id"], "r-synthetic-64")
        self.assertEqual(len(receipt["objects"]), 3)  # parquet, QC, and input manifest
        self.assertTrue(all(item["restore_verified"] for item in receipt["objects"]))
        self.assertEqual(self.adapter.completed_upload_count, 3)
        self.assertTrue(all(item["upload_state"] == "RESTORE_VERIFIED" for item in receipt["objects"]))

    def test_retry_after_lost_ack_and_repeated_run_create_no_duplicates(self) -> None:
        self.adapter.fail_after_accept_once = True
        first = self.uploader.upload_manifest(self.manifest_path, self.destination)
        self.assertEqual(first["status"], "PASS")
        created = self.adapter.completed_upload_count
        second = self.uploader.upload_manifest(self.manifest_path, self.destination)
        self.assertEqual(second["status"], "PASS")
        self.assertEqual(self.adapter.completed_upload_count, created)
        self.assertEqual(len(self.adapter.files), 6)  # three folders plus three files

    def test_resume_from_sqlite_after_interrupted_process(self) -> None:
        self.adapter.crash_after_accept_once = True
        with self.assertRaisesRegex(RuntimeError, "simulated process interruption"):
            self.uploader.upload_manifest(self.manifest_path, self.destination)
        rows = self.journal.connection.execute(
            "SELECT COUNT(*) FROM upload_objects WHERE state = 'UPLOADING' AND resumable_session_uri IS NOT NULL"
        ).fetchone()[0]
        self.assertEqual(rows, 1)
        self.journal.close()
        self.journal = UploadJournal(self.root / "journal.sqlite3")
        self.uploader = M2DatasetUploader(
            self.adapter, self.journal, chunk_bytes=256 * 1024,
            max_retries=2, retry_base_seconds=0, sleep=lambda _: None,
        )
        receipt = self.uploader.upload_manifest(self.manifest_path, self.destination)
        self.assertEqual(receipt["status"], "PASS")
        self.assertEqual(self.adapter.completed_upload_count, 3)

    def test_duplicate_remote_idempotency_keys_stop_without_writing(self) -> None:
        local_hash = hashlib.sha256((self.root / "part.parquet").read_bytes()).hexdigest()
        key = _idempotency_key("r-synthetic-64", "parquet/part.parquet", local_hash)
        one = {
            "id": "existing-1", "name": "part.parquet", "size": "600000",
            "parents": ["mock-range-folder"],
            "appProperties": {"m2key": key, "sha256": local_hash},
        }
        self.adapter.duplicate_results[key] = [one, dict(one, id="existing-2")]
        with self.assertRaises(DuplicateRemoteObject):
            self.uploader.upload_manifest(self.manifest_path, self.destination)
        self.assertEqual(self.adapter.completed_upload_count, 0)

    def test_journal_rejects_changed_content_at_same_logical_path(self) -> None:
        self.uploader.upload_manifest(self.manifest_path, self.destination)
        changed = b"replacement bytes\n"
        (self.root / "part.parquet").write_bytes(changed)
        manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        manifest["objects"][0]["bytes"] = len(changed)
        manifest["objects"][0]["sha256"] = hashlib.sha256(changed).hexdigest()
        self._write_manifest(manifest)
        with self.assertRaises(IdempotencyConflict):
            self.uploader.upload_manifest(self.manifest_path, self.destination)

    def test_raw_response_requires_approved_retention(self) -> None:
        raw = b"synthetic raw response\n"
        (self.root / "raw.json").write_bytes(raw)
        manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        manifest["objects"].append({
            "logical_path": "raw/response.json", "local_path": "raw.json",
            "role": "retained_raw_response", "bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "upload_state": "PENDING", "restore_verified": False,
        })
        self._write_manifest(manifest)
        with self.assertRaisesRegex(ManifestError, "approved retention policy"):
            self.uploader.upload_manifest(self.manifest_path, self.destination)
        self.assertEqual(self.adapter.completed_upload_count, 0)

    def test_retention_approval_rejects_integer_truthy_value(self) -> None:
        manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        manifest["retention"]["approved"] = 1
        self._write_manifest(manifest)
        with self.assertRaisesRegex(ManifestError, "approved flag must be boolean"):
            self.uploader.upload_manifest(self.manifest_path, self.destination)
        self.assertEqual(self.adapter.completed_upload_count, 0)

    def test_quota_gate_stops_before_folder_or_file_creation(self) -> None:
        low_quota = VerifiedDestination(
            folder_id="mock-m2-folder", account_email="backup@example.test",
            available_bytes=1, verified_at_utc=utc_now(),
        )
        with self.assertRaisesRegex(M2UploadError, "quota"):
            self.uploader.upload_manifest(self.manifest_path, low_quota)
        self.assertEqual(self.adapter.completed_upload_count, 0)
        self.assertEqual(len(self.adapter.files), 0)

    def test_expired_session_restarts_with_same_drive_file_id(self) -> None:
        self.adapter.expire_after_accept_once = True
        receipt = self.uploader.upload_manifest(self.manifest_path, self.destination)
        self.assertEqual(receipt["status"], "PASS")
        parquet_rows = self.journal.connection.execute(
            "SELECT drive_file_id, state FROM upload_objects WHERE logical_path = 'parquet/part.parquet'"
        ).fetchone()
        self.assertEqual(parquet_rows["state"], "RESTORE_VERIFIED")
        self.assertTrue(parquet_rows["drive_file_id"].startswith("mock-file-"))
        self.assertEqual(self.adapter.completed_upload_count, 3)

    def test_transient_remote_readback_failure_retries(self) -> None:
        self.adapter.fail_readback_once = True
        receipt = self.uploader.upload_manifest(self.manifest_path, self.destination)
        self.assertEqual(receipt["status"], "PASS")
        self.assertTrue(all(item["restore_verified"] for item in receipt["objects"]))

    def test_old_oauth_is_not_accepted_without_explicit_confirmation(self) -> None:
        with self.assertRaises(OAuthConfirmationRequired):
            GoogleDriveV3Adapter.from_credentials(object(), oauth_reauthorized=False)
        with self.assertRaises(OAuthConfirmationRequired):
            GoogleDriveV3Adapter(object())

    def test_cli_does_not_read_token_file_before_owner_confirmation(self) -> None:
        missing_token = self.root / "must-not-be-opened.json"
        result = main([
            "--manifest", str(self.manifest_path),
            "--token-file", str(missing_token),
            "--expected-account", "backup@example.test",
            "--dataset-folder-id", "mock-m2-folder",
            "--backup-root-folder-id", "mock-backup-root",
        ])
        self.assertEqual(result, 2)
        self.assertFalse(missing_token.exists())


class GoogleDriveRestAdapterTests(unittest.TestCase):
    def test_generated_id_resumable_upload_and_status_query(self) -> None:
        remote = {
            "id": "generated-id", "size": "8",
            "appProperties": {"m2key": "a" * 64, "sha256": "b" * 64},
        }
        session = MockHTTPSession([
            MockResponse(200, {"ids": ["generated-id"]}),
            MockResponse(200, headers={"Location": "https://mock.invalid/upload/session"}),
            MockResponse(308, headers={"Range": "bytes=0-3"}),
            MockResponse(200, remote),
        ])
        adapter = GoogleDriveV3Adapter.for_testing(session)
        file_id = adapter.generate_file_id()
        self.assertEqual(file_id, "generated-id")
        uri = adapter.begin_resumable_upload(
            file_id=file_id, parent_id="m2-folder", name="test.bin",
            mime_type="application/octet-stream", size=8,
            idempotency_key="a" * 64, sha256="b" * 64,
        )
        progress = adapter.put_upload_chunk(uri, start=0, total=8, data=b"1234")
        self.assertEqual(progress.next_offset, 4)
        complete = adapter.query_upload(uri, 8)
        self.assertEqual(complete.remote_file["id"], "generated-id")
        self.assertEqual(session.requests[2]["headers"]["Content-Range"], "bytes 0-3/8")
        self.assertEqual(session.requests[3]["headers"]["Content-Range"], "bytes */8")

    def test_destination_identity_folder_permission_and_quota_are_checked(self) -> None:
        session = MockHTTPSession([
            MockResponse(200, {
                "user": {"emailAddress": "backup@example.test"},
                "storageQuota": {"limit": "5000", "usage": "1000"},
            }),
            MockResponse(200, {
                "id": "backup-root", "name": "SolanaMEV-Backup",
                "mimeType": "application/vnd.google-apps.folder",
                "parents": [],
            }),
            MockResponse(200, {
                "id": "m2-folder", "name": "M2-Dataset",
                "mimeType": "application/vnd.google-apps.folder",
                "parents": ["backup-root"],
                "capabilities": {"canAddChildren": True},
            }),
        ])
        verified = GoogleDriveV3Adapter.for_testing(session).verify_destination(
            folder_id="m2-folder", expected_email="backup@example.test",
            backup_root_id="backup-root",
        )
        self.assertEqual(verified.folder_id, "m2-folder")
        self.assertEqual(verified.available_bytes, 4000)
        self.assertEqual(session.requests[0]["method"], "GET")

    def test_destination_identity_mismatch_is_rejected(self) -> None:
        session = MockHTTPSession([
            MockResponse(200, {
                "user": {"emailAddress": "other@example.test"},
                "storageQuota": {"limit": "5000", "usage": "1000"},
            }),
        ])
        with self.assertRaises(OAuthConfirmationRequired):
            GoogleDriveV3Adapter.for_testing(session).verify_destination(
                folder_id="m2-folder", expected_email="backup@example.test",
                backup_root_id="backup-root",
            )
        self.assertEqual(len(session.requests), 1)

    def test_destination_without_create_permission_is_rejected(self) -> None:
        session = MockHTTPSession([
            MockResponse(200, {
                "user": {"emailAddress": "backup@example.test"},
                "storageQuota": {"limit": "5000", "usage": "1000"},
            }),
            MockResponse(200, {
                "id": "backup-root", "name": "SolanaMEV-Backup",
                "mimeType": "application/vnd.google-apps.folder",
                "parents": [],
            }),
            MockResponse(200, {
                "id": "m2-folder", "name": "M2-Dataset",
                "mimeType": "application/vnd.google-apps.folder",
                "parents": ["backup-root"],
                "capabilities": {"canAddChildren": False},
            }),
        ])
        with self.assertRaises(DriveAPIError):
            GoogleDriveV3Adapter.for_testing(session).verify_destination(
                folder_id="m2-folder", expected_email="backup@example.test",
                backup_root_id="backup-root",
            )


if __name__ == "__main__":
    unittest.main()
