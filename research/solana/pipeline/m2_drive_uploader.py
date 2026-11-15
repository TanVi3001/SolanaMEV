#!/usr/bin/env python3
"""Resumable M2 dataset uploads to a dedicated Google Drive folder.

This module never loads OAuth files. Production callers must supply a Drive
session created from newly authorized credentials after explicit user
confirmation. Unit tests use an in-memory mock adapter and no credentials.
"""

from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import re
import sqlite3
import argparse
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Iterable, Protocol
from urllib.parse import urlencode


PIPELINE_DIR = Path(__file__).resolve().parent
JOURNAL_SCHEMA = PIPELINE_DIR / "evidence" / "m2-drive-storage" / "upload_journal.schema.sql"
DEFAULT_JOURNAL = PIPELINE_DIR.parent / "data" / "tmp" / "m2_drive_upload_journal.sqlite3"
DRIVE_FILES_URL = "https://www.googleapis.com/drive/v3/files"
DRIVE_UPLOAD_URL = "https://www.googleapis.com/upload/drive/v3/files"
FOLDER_MIME = "application/vnd.google-apps.folder"
FILE_FIELDS = "id,name,mimeType,size,md5Checksum,sha256Checksum,parents,appProperties,webViewLink"
IDEMPOTENCY_APP_PROPERTY = "m2key"
SHA256_APP_PROPERTY = "sha256"
DRIVE_FILE_SCOPE = "https://www.googleapis.com/auth/drive.file"
HEX_SHA256 = re.compile(r"^[0-9a-f]{64}$")
TRANSIENT_STATUSES = {408, 425, 429}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def sha256_file(path: Path, chunk_bytes: int = 8 << 20) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(chunk_bytes), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_json_bytes(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


class M2UploadError(RuntimeError):
    """Base class for safe-to-report upload errors."""


class OAuthConfirmationRequired(M2UploadError):
    pass


class ManifestError(M2UploadError):
    pass


class IdempotencyConflict(M2UploadError):
    pass


class DuplicateRemoteObject(M2UploadError):
    pass


class RemoteObjectMissing(M2UploadError):
    pass


class IntegrityCheckFailed(M2UploadError):
    pass


class DriveAPIError(M2UploadError):
    def __init__(self, status: int, method: str):
        super().__init__(f"Drive API {method} failed with HTTP {status}")
        self.status = status
        self.method = method


class RetryableDriveError(DriveAPIError):
    pass


class ExpiredUploadSession(M2UploadError):
    pass


class FileIdConflict(DriveAPIError):
    pass


@dataclass(frozen=True)
class TransferProgress:
    next_offset: int
    remote_file: dict[str, Any] | None = None


@dataclass(frozen=True)
class VerifiedDestination:
    folder_id: str
    account_email: str
    available_bytes: int | None
    verified_at_utc: str


class DriveAdapter(Protocol):
    def generate_file_id(self) -> str: ...
    def find_by_idempotency_key(self, parent_id: str, key: str) -> list[dict[str, Any]]: ...
    def get_file(self, file_id: str) -> dict[str, Any] | None: ...
    def ensure_folder(self, parent_id: str, name: str, key: str) -> dict[str, Any]: ...
    def begin_resumable_upload(
        self, *, file_id: str, parent_id: str, name: str, mime_type: str,
        size: int, idempotency_key: str, sha256: str,
    ) -> str: ...
    def put_upload_chunk(
        self, session_uri: str, *, start: int, total: int, data: bytes,
    ) -> TransferProgress: ...
    def query_upload(self, session_uri: str, total: int) -> TransferProgress | None: ...
    def iter_download(self, file_id: str, chunk_bytes: int) -> Iterable[bytes]: ...


class UploadJournal:
    """SQLite checkpoint store. Session URIs stay in this ignored local DB only."""

    _MUTABLE_FIELDS = {
        "state", "drive_file_id", "resumable_session_uri",
        "confirmed_byte_offset", "attempt_count", "last_http_status",
        "last_error_class", "next_retry_at_utc", "provider_md5",
        "readback_sha256", "verified_at_utc",
    }

    def __init__(self, path: Path | str, schema_path: Path | str = JOURNAL_SCHEMA):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(
            str(self.path), timeout=30, isolation_level=None,
        )
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA journal_mode = WAL")
        self.connection.execute("PRAGMA synchronous = FULL")
        self.connection.execute("PRAGMA foreign_keys = ON")
        try:
            self.connection.executescript(Path(schema_path).read_text(encoding="utf-8"))
        except Exception:
            self.connection.close()
            raise

    def close(self) -> None:
        self.connection.close()

    def __enter__(self) -> "UploadJournal":
        return self

    def __exit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        self.close()

    def get(self, key: str) -> dict[str, Any] | None:
        row = self.connection.execute(
            "SELECT * FROM upload_objects WHERE idempotency_key = ?", (key,)
        ).fetchone()
        return dict(row) if row else None

    def prepare(
        self, *, key: str, chunk_id: str, logical_path: str,
        role: str, local_path: Path, sha256: str, size_bytes: int,
    ) -> dict[str, Any]:
        now = utc_now()
        self.connection.execute("BEGIN IMMEDIATE")
        try:
            existing = self.connection.execute(
                "SELECT * FROM upload_objects WHERE chunk_id = ? AND logical_path = ?",
                (chunk_id, logical_path),
            ).fetchone()
            if existing:
                current = dict(existing)
                if current["local_sha256"] != sha256 or current["size_bytes"] != size_bytes:
                    raise IdempotencyConflict(
                        f"Chunk artifact changed after journaling: {chunk_id}/{logical_path}"
                    )
                if current["idempotency_key"] != key:
                    raise IdempotencyConflict("Journal key does not match the artifact identity")
                self.connection.execute(
                    "UPDATE upload_objects SET local_path = ?, updated_at_utc = ? WHERE idempotency_key = ?",
                    (str(local_path), now, key),
                )
            else:
                self.connection.execute(
                    """INSERT INTO upload_objects (
                        idempotency_key, chunk_id, logical_path, role, local_path,
                        local_sha256, size_bytes, state, created_at_utc, updated_at_utc
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 'PENDING', ?, ?)""",
                    (key, chunk_id, logical_path, role, str(local_path), sha256, size_bytes, now, now),
                )
            self.connection.commit()
        except Exception:
            self.connection.rollback()
            raise
        self.event(key, "PREPARED", 0, {"role": role, "size_bytes": size_bytes})
        return self.get(key)  # type: ignore[return-value]

    def assign_file_id(self, key: str, candidate: str) -> str:
        self.connection.execute("BEGIN IMMEDIATE")
        try:
            row = self.connection.execute(
                "SELECT drive_file_id FROM upload_objects WHERE idempotency_key = ?", (key,)
            ).fetchone()
            if row is None:
                raise M2UploadError("Upload journal row disappeared")
            value = row["drive_file_id"] or candidate
            self.connection.execute(
                "UPDATE upload_objects SET drive_file_id = ?, updated_at_utc = ? WHERE idempotency_key = ?",
                (value, utc_now(), key),
            )
            self.connection.commit()
            return str(value)
        except Exception:
            self.connection.rollback()
            raise

    def update(self, key: str, event_type: str, attempt: int = 0, **fields: Any) -> None:
        unknown = set(fields) - self._MUTABLE_FIELDS
        if unknown:
            raise ValueError(f"Unsupported journal fields: {sorted(unknown)}")
        assignments = [f"{name} = ?" for name in fields]
        values = list(fields.values())
        assignments.append("updated_at_utc = ?")
        values.extend([utc_now(), key])
        self.connection.execute("BEGIN IMMEDIATE")
        try:
            cursor = self.connection.execute(
                f"UPDATE upload_objects SET {', '.join(assignments)} WHERE idempotency_key = ?",
                values,
            )
            if cursor.rowcount != 1:
                raise M2UploadError("Upload journal row disappeared")
            details = {
                name: value for name, value in fields.items()
                if name not in {"resumable_session_uri", "local_path"}
            }
            self.connection.execute(
                """INSERT INTO upload_events (
                    idempotency_key, event_type, event_at_utc, attempt, details_json
                ) VALUES (?, ?, ?, ?, ?)""",
                (key, event_type, utc_now(), attempt, json.dumps(details, sort_keys=True)),
            )
            self.connection.commit()
        except Exception:
            self.connection.rollback()
            raise

    def event(self, key: str, event_type: str, attempt: int, details: dict[str, Any]) -> None:
        # Never store resumable session URIs, OAuth data, or response bodies in events.
        safe = {
            name: value for name, value in details.items()
            if name not in {"resumable_session_uri", "access_token", "refresh_token", "client_secret"}
        }
        self.connection.execute(
            """INSERT INTO upload_events (
                idempotency_key, event_type, event_at_utc, attempt, details_json
            ) VALUES (?, ?, ?, ?, ?)""",
            (key, event_type, utc_now(), attempt, json.dumps(safe, sort_keys=True)),
        )


class GoogleDriveV3Adapter:
    """Small REST adapter around an already-authorized requests-like session.

    No credential file is opened here. The caller must use
    from_credentials(..., oauth_reauthorized=True) only after the owner has
    confirmed revocation and fresh authorization.
    """

    def __init__(
        self, session: Any, timeout_seconds: float = 60, *,
        oauth_reauthorized: bool = False,
    ):
        if not oauth_reauthorized:
            raise OAuthConfirmationRequired(
                "Only create a live Drive adapter after confirmed OAuth revocation and reauthorization"
            )
        self.session = session
        self.timeout_seconds = timeout_seconds

    @classmethod
    def for_testing(cls, session: Any) -> "GoogleDriveV3Adapter":
        """Construct an adapter for synthetic HTTP mocks only."""
        return cls(session, oauth_reauthorized=True)

    @classmethod
    def from_credentials(
        cls, credentials: Any, *, oauth_reauthorized: bool,
        timeout_seconds: float = 60,
    ) -> "GoogleDriveV3Adapter":
        if not oauth_reauthorized:
            raise OAuthConfirmationRequired(
                "Owner confirmation of OAuth revocation and fresh authorization is required"
            )
        if not bool(getattr(credentials, "valid", False)) or bool(getattr(credentials, "expired", True)):
            raise OAuthConfirmationRequired("Fresh, valid OAuth credentials are required; automatic refresh is disabled")
        has_scopes = getattr(credentials, "has_scopes", None)
        if not callable(has_scopes) or not has_scopes([DRIVE_FILE_SCOPE]):
            raise OAuthConfirmationRequired("Fresh OAuth credentials must include the existing drive.file scope")
        try:
            from google.auth.transport.requests import AuthorizedSession
        except ImportError as exc:
            raise M2UploadError("Install the optional Google Auth transport before using Drive") from exc
        return cls(
            AuthorizedSession(credentials), timeout_seconds,
            oauth_reauthorized=True,
        )

    def _request(self, method: str, url: str, *, headers: dict[str, str] | None = None,
                 data: bytes | None = None, stream: bool = False) -> Any:
        try:
            response = self.session.request(
                method, url, headers=headers or {}, data=data,
                timeout=self.timeout_seconds, stream=stream,
            )
        except Exception as exc:
            if isinstance(exc, (OSError, TimeoutError)) or exc.__class__.__module__.startswith("requests."):
                raise RetryableDriveError(0, method) from None
            if exc.__class__.__module__.startswith("google.auth."):
                raise DriveAPIError(401, method) from None
            raise
        return response

    @staticmethod
    def _raise_status(status: int, method: str) -> None:
        if status in TRANSIENT_STATUSES or 500 <= status <= 599:
            raise RetryableDriveError(status, method)
        if status == 409:
            raise FileIdConflict(status, method)
        if status >= 400:
            raise DriveAPIError(status, method)

    @staticmethod
    def _json(response: Any) -> dict[str, Any]:
        try:
            result = response.json()
        except Exception as exc:
            if type(exc).__name__ in {"JSONDecodeError", "ValueError"}:
                return {}
            raise
        return result if isinstance(result, dict) else {}

    def verify_destination(
        self, *, folder_id: str, expected_email: str,
        backup_root_id: str, expected_name: str = "M2-Dataset",
        expected_root_name: str = "SolanaMEV-Backup",
    ) -> VerifiedDestination:
        query = urlencode({"fields": "user(emailAddress),storageQuota(limit,usage)"})
        about_response = self._request("GET", f"https://www.googleapis.com/drive/v3/about?{query}")
        self._raise_status(about_response.status_code, "about.get")
        about = self._json(about_response)
        email = str(about.get("user", {}).get("emailAddress", ""))
        if not email or email.casefold() != expected_email.casefold():
            raise OAuthConfirmationRequired("OAuth principal does not match the configured backup account")
        backup_root = self.get_file(backup_root_id)
        if (
            not backup_root or backup_root.get("mimeType") != FOLDER_MIME
            or backup_root.get("name") != expected_root_name
        ):
            raise DriveAPIError(404, "backup-root.get")
        folder = self.get_file(folder_id)
        if not folder or folder.get("mimeType") != FOLDER_MIME or folder.get("name") != expected_name:
            raise DriveAPIError(404, "destination.get")
        if backup_root_id not in folder.get("parents", []):
            raise DriveAPIError(403, "destination.parent-check")
        if folder.get("capabilities", {}).get("canAddChildren") is not True:
            raise DriveAPIError(403, "destination.create-permission")
        quota = about.get("storageQuota", {})
        limit = int(quota.get("limit") or 0)
        used = int(quota.get("usage") or 0)
        if folder.get("capabilities", {}).get("canAddChildren") is False:
            raise DriveAPIError(403, "destination.create-permission")
        return VerifiedDestination(
            folder_id=folder_id, account_email=email,
            available_bytes=max(0, limit - used) if limit else None,
            verified_at_utc=utc_now(),
        )

    def generate_file_id(self) -> str:
        query = urlencode({"count": 1, "space": "drive", "type": "files", "fields": "ids"})
        response = self._request("GET", f"{DRIVE_FILES_URL}/generateIds?{query}")
        self._raise_status(response.status_code, "files.generateIds")
        ids = self._json(response).get("ids", [])
        if not ids or not isinstance(ids[0], str):
            raise M2UploadError("Drive did not return a generated file ID")
        return ids[0]

    def get_file(self, file_id: str) -> dict[str, Any] | None:
        query = urlencode({
            "fields": FILE_FIELDS + ",capabilities(canAddChildren)",
            "supportsAllDrives": "true",
        })
        response = self._request(
            "GET", f"{DRIVE_FILES_URL}/{file_id}?{query}",
        )
        if response.status_code == 404:
            return None
        self._raise_status(response.status_code, "files.get")
        return self._json(response)

    def find_by_idempotency_key(self, parent_id: str, key: str) -> list[dict[str, Any]]:
        q = f"'{parent_id}' in parents and appProperties has {{ key='{IDEMPOTENCY_APP_PROPERTY}' and value='{key}' }} and trashed = false"
        files: list[dict[str, Any]] = []
        page_token: str | None = None
        while True:
            params = {
                "q": q, "pageSize": 100,
                "fields": f"nextPageToken,files({FILE_FIELDS})",
                "supportsAllDrives": "true", "includeItemsFromAllDrives": "true",
            }
            if page_token:
                params["pageToken"] = page_token
            response = self._request("GET", f"{DRIVE_FILES_URL}?{urlencode(params)}")
            self._raise_status(response.status_code, "files.list")
            payload = self._json(response)
            files.extend(payload.get("files", []))
            page_token = payload.get("nextPageToken")
            if not page_token:
                return files

    def ensure_folder(self, parent_id: str, name: str, key: str) -> dict[str, Any]:
        matches = self.find_by_idempotency_key(parent_id, key)
        if len(matches) > 1:
            raise DuplicateRemoteObject(f"Multiple Drive folders use the same idempotency key: {key}")
        if matches:
            folder = matches[0]
            if folder.get("mimeType") != FOLDER_MIME or name != folder.get("name"):
                raise IdempotencyConflict("Existing Drive path is not the expected folder")
            if folder.get("parents") and parent_id not in folder["parents"]:
                raise IdempotencyConflict("Existing Drive folder belongs to a different parent")
            return folder
        file_id = self.generate_file_id()
        metadata = {
            "id": file_id, "name": name, "mimeType": FOLDER_MIME,
            "parents": [parent_id],
            "appProperties": {IDEMPOTENCY_APP_PROPERTY: key},
        }
        url = f"{DRIVE_FILES_URL}?{urlencode({'fields': FILE_FIELDS, 'supportsAllDrives': 'true'})}"
        response = self._request(
            "POST", url, headers={"Content-Type": "application/json"},
            data=canonical_json_bytes(metadata),
        )
        try:
            self._raise_status(response.status_code, "files.create-folder")
        except FileIdConflict:
            existing = self.get_file(file_id)
            if existing and existing.get("appProperties", {}).get(IDEMPOTENCY_APP_PROPERTY) == key:
                return existing
            raise
        return self._json(response)

    def begin_resumable_upload(
        self, *, file_id: str, parent_id: str, name: str, mime_type: str,
        size: int, idempotency_key: str, sha256: str,
    ) -> str:
        metadata = {
            "id": file_id, "name": name, "mimeType": mime_type,
            "parents": [parent_id],
            "appProperties": {
                IDEMPOTENCY_APP_PROPERTY: idempotency_key,
                SHA256_APP_PROPERTY: sha256,
            },
        }
        params = urlencode({
            "uploadType": "resumable",
            "fields": FILE_FIELDS,
            "supportsAllDrives": "true",
        })
        response = self._request(
            "POST", f"{DRIVE_UPLOAD_URL}?{params}",
            headers={
                "Content-Type": "application/json; charset=UTF-8",
                "X-Upload-Content-Type": mime_type,
                "X-Upload-Content-Length": str(size),
            },
            data=canonical_json_bytes(metadata),
        )
        self._raise_status(response.status_code, "files.create-resumable")
        location = response.headers.get("Location") or response.headers.get("location")
        if not location:
            raise M2UploadError("Drive did not return a resumable session URI")
        return str(location)

    @staticmethod
    def _next_offset(response: Any) -> int:
        value = response.headers.get("Range") or response.headers.get("range")
        if not value:
            return 0
        match = re.fullmatch(r"bytes=0-(\d+)", str(value).strip())
        if not match:
            raise M2UploadError("Drive returned an invalid resumable Range")
        return int(match.group(1)) + 1

    def put_upload_chunk(
        self, session_uri: str, *, start: int, total: int, data: bytes,
    ) -> TransferProgress:
        if not data or start < 0 or start + len(data) > total:
            raise ValueError("Upload chunk bounds are invalid")
        end = start + len(data) - 1
        response = self._request(
            "PUT", session_uri,
            headers={
                "Content-Length": str(len(data)),
                "Content-Range": f"bytes {start}-{end}/{total}",
            },
            data=data,
        )
        if response.status_code == 308:
            return TransferProgress(self._next_offset(response))
        if response.status_code in {200, 201}:
            return TransferProgress(total, self._json(response))
        if response.status_code in {404, 410}:
            raise ExpiredUploadSession("Drive resumable session expired")
        self._raise_status(response.status_code, "upload.put")
        raise M2UploadError("Drive returned an unexpected resumable upload status")

    def query_upload(self, session_uri: str, total: int) -> TransferProgress | None:
        response = self._request(
            "PUT", session_uri,
            headers={"Content-Length": "0", "Content-Range": f"bytes */{total}"},
            data=b"",
        )
        if response.status_code == 308:
            return TransferProgress(self._next_offset(response))
        if response.status_code in {200, 201}:
            return TransferProgress(total, self._json(response))
        if response.status_code in {404, 410}:
            return None
        self._raise_status(response.status_code, "upload.status")
        raise M2UploadError("Drive returned an unexpected upload status response")

    def iter_download(self, file_id: str, chunk_bytes: int) -> Iterable[bytes]:
        query = urlencode({"alt": "media", "supportsAllDrives": "true"})
        response = self._request(
            "GET", f"{DRIVE_FILES_URL}/{file_id}?{query}", stream=True,
        )
        try:
            self._raise_status(response.status_code, "files.get-media")
            iterator = getattr(response, "iter_content", None)
            if iterator:
                for chunk in iterator(chunk_size=chunk_bytes):
                    if chunk:
                        yield bytes(chunk)
            else:
                content = getattr(response, "content", b"")
                if content:
                    yield bytes(content)
        finally:
            close = getattr(response, "close", None)
            if close:
                close()


def _idempotency_key(chunk_id: str, logical_path: str, sha256: str) -> str:
    source = f"solanamev-m2-v1\n{chunk_id}\n{logical_path}\n{sha256}".encode("utf-8")
    return sha256_bytes(source)


def _validate_manifest(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict) or raw.get("schema_version") != "solanamev.m2.chunk-manifest.v1":
        raise ManifestError("Unsupported M2 chunk manifest schema")
    required = {"dataset", "chunk", "source", "runtime", "qc", "objects", "retention"}
    allowed = required | {"schema_version"}
    if set(raw) - allowed:
        raise ManifestError("M2 chunk manifest contains fields outside the pinned schema")
    if not required.issubset(raw):
        raise ManifestError("M2 chunk manifest is missing required sections")
    dataset, chunk = raw["dataset"], raw["chunk"]
    if not isinstance(dataset, dict) or dataset.get("tier") not in {"A", "B"}:
        raise ManifestError("Manifest tier must be A or B")
    if set(dataset) - {"tier", "sampling_manifest_sha256", "seed", "design_version"}:
        raise ManifestError("Dataset provenance contains fields outside the pinned schema")
    if not {"tier", "sampling_manifest_sha256", "seed"}.issubset(dataset):
        raise ManifestError("Dataset provenance is incomplete")
    if dataset["seed"] is not None and (
        isinstance(dataset["seed"], bool) or not isinstance(dataset["seed"], int)
    ):
        raise ManifestError("Sampling seed must be an integer or null")
    if not HEX_SHA256.fullmatch(str(dataset.get("sampling_manifest_sha256", ""))):
        raise ManifestError("Frozen sampling-manifest SHA-256 is missing or invalid")
    if not isinstance(chunk, dict):
        raise ManifestError("Chunk metadata is invalid")
    if set(chunk) - {
        "chunk_id", "epoch", "start_slot", "end_slot_exclusive",
        "requested_slots", "cluster_id", "is_buffer", "inclusion_probability",
    }:
        raise ManifestError("Chunk metadata contains fields outside the pinned schema")
    if not {"chunk_id", "epoch", "start_slot", "end_slot_exclusive", "requested_slots"}.issubset(chunk):
        raise ManifestError("Chunk metadata is incomplete")
    start, end = chunk.get("start_slot"), chunk.get("end_slot_exclusive")
    requested = chunk.get("requested_slots")
    if any(isinstance(value, bool) or not isinstance(value, int) for value in (start, end, requested)):
        raise ManifestError("Chunk slot boundaries must be integers")
    epoch = chunk.get("epoch")
    if isinstance(epoch, bool) or not isinstance(epoch, int) or epoch < 0:
        raise ManifestError("Chunk epoch must be a non-negative integer")
    if start < 0 or end <= start or end - start != requested:
        raise ManifestError("Chunk range must be a valid half-open interval matching requested_slots")
    if not chunk.get("chunk_id") or not isinstance(raw.get("objects"), list):
        raise ManifestError("Chunk ID and object list are required")
    source, runtime, qc = raw.get("source"), raw.get("runtime"), raw.get("qc")
    retention = raw.get("retention")
    if not isinstance(source, dict) or not isinstance(runtime, dict) or not isinstance(qc, dict):
        raise ManifestError("Source provenance, runtime provenance, and QC are required")
    if not isinstance(retention, dict):
        raise ManifestError("Retention declaration is required")
    if set(source) - {"provider", "url", "car_cid", "published_car_sha256", "source_manifest_sha256"}:
        raise ManifestError("Source provenance contains fields outside the pinned schema")
    if not {"provider", "url", "car_cid", "source_manifest_sha256"}.issubset(source):
        raise ManifestError("Source provenance is incomplete")
    if set(runtime) - {"git_commit", "schema_version", "runtime_image_or_lock_sha256"}:
        raise ManifestError("Runtime provenance contains fields outside the pinned schema")
    if not {"git_commit", "schema_version", "runtime_image_or_lock_sha256"}.issubset(runtime):
        raise ManifestError("Runtime provenance is incomplete")
    if set(qc) - {
        "status", "present_slots", "skipped_slots", "error_slots",
        "produced_blocks", "decoder_coverage", "duplicate_signatures",
    }:
        raise ManifestError("QC contains fields outside the pinned schema")
    if not {"status", "present_slots", "skipped_slots", "error_slots", "produced_blocks"}.issubset(qc):
        raise ManifestError("QC summary is incomplete")
    if set(retention) - {"policy_id", "approved", "local_cleanup_allowed"}:
        raise ManifestError("Retention declaration contains fields outside the pinned schema")
    if not {"policy_id", "approved", "local_cleanup_allowed"}.issubset(retention):
        raise ManifestError("Retention declaration is incomplete")
    if not isinstance(raw.get("qc"), dict) or raw["qc"].get("status") != "PASS":
        raise ManifestError("Only QC-PASS chunks may be uploaded")
    if retention.get("local_cleanup_allowed") is not False:
        raise ManifestError("Local cleanup must remain disabled in the upload manifest")
    if not HEX_SHA256.fullmatch(str(source.get("source_manifest_sha256", ""))):
        raise ManifestError("Source-manifest SHA-256 is missing or invalid")
    if not HEX_SHA256.fullmatch(str(runtime.get("runtime_image_or_lock_sha256", ""))):
        raise ManifestError("Runtime image/lock SHA-256 is missing or invalid")
    if source.get("published_car_sha256") is not None and not HEX_SHA256.fullmatch(str(source["published_car_sha256"])):
        raise ManifestError("Published CAR SHA-256 is invalid")
    probability = chunk.get("inclusion_probability")
    if probability is not None and (isinstance(probability, bool) or not isinstance(probability, (int, float)) or not 0 < probability <= 1):
        raise ManifestError("Inclusion probability must be in (0, 1]")
    if chunk.get("is_buffer") is not None and not isinstance(chunk["is_buffer"], bool):
        raise ManifestError("Chunk buffer flag must be a boolean or null")
    for name in ("provider", "url", "source_manifest_sha256"):
        if not isinstance(source.get(name), str) or not source[name]:
            raise ManifestError(f"Source field is missing: {name}")
    for name in ("git_commit", "schema_version"):
        if not isinstance(runtime.get(name), str) or not runtime[name]:
            raise ManifestError(f"Runtime provenance field is missing: {name}")
    for name in ("present_slots", "skipped_slots", "error_slots", "produced_blocks"):
        value = qc.get(name)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ManifestError(f"QC count must be a non-negative integer: {name}")
    if qc.get("decoder_coverage") is not None and (
        isinstance(qc["decoder_coverage"], bool)
        or not isinstance(qc["decoder_coverage"], (int, float))
        or not 0 <= qc["decoder_coverage"] <= 1
    ):
        raise ManifestError("Decoder coverage must be in [0, 1]")
    if qc.get("duplicate_signatures") is not None and (
        isinstance(qc["duplicate_signatures"], bool)
        or not isinstance(qc["duplicate_signatures"], int)
        or qc["duplicate_signatures"] < 0
    ):
        raise ManifestError("Duplicate signature count must be a non-negative integer")
    if not isinstance(retention.get("approved"), bool):
        raise ManifestError("Retention approved flag must be boolean")
    if retention.get("policy_id") is not None and not isinstance(retention["policy_id"], str):
        raise ManifestError("Retention policy ID must be a string or null")

    paths: set[str] = set()
    for item in raw["objects"]:
        if not isinstance(item, dict):
            raise ManifestError("Every artifact entry must be an object")
        allowed_object = {
            "logical_path", "local_path", "role", "bytes", "sha256", "row_count",
            "drive_file_id", "upload_state", "attempt_count", "provider_md5",
            "remote_readback_sha256", "restore_verified", "verified_at_utc",
        }
        if set(item) - allowed_object:
            raise ManifestError("Artifact contains fields outside the pinned schema")
        for key in ("logical_path", "local_path", "role", "bytes", "sha256"):
            if key not in item:
                raise ManifestError(f"Artifact field is required: {key}")
        logical = item["logical_path"]
        local = item["local_path"]
        if not isinstance(logical, str) or not isinstance(local, str):
            raise ManifestError("Artifact paths must be strings")
        logical_path = PurePosixPath(logical)
        local_path = PurePosixPath(local.replace("\\", "/"))
        if (logical_path.is_absolute() or ".." in logical_path.parts or not logical_path.parts
                or re.match(r"^[a-zA-Z]:/", logical.replace("\\", "/"))
                or logical.replace("\\", "/").startswith("//")):
            raise ManifestError("Logical artifact path must be relative and traversal-free")
        if (local_path.is_absolute() or ".." in local_path.parts or not local_path.parts
                or re.match(r"^[a-zA-Z]:/", local.replace("\\", "/"))
                or local.replace("\\", "/").startswith("//")):
            raise ManifestError("Local artifact path must be relative and traversal-free")
        if logical in paths:
            raise ManifestError(f"Duplicate logical artifact path: {logical}")
        paths.add(logical)
        if item["role"] not in {"parquet", "manifest", "qc", "retained_raw_response", "checksum"}:
            raise ManifestError("Unsupported M2 artifact role")
        if item.get("upload_state") not in {
            "PENDING", "UPLOADING", "REMOTE_UPLOADED", "RESTORE_VERIFIED", "FAILED",
        }:
            raise ManifestError("Artifact upload_state is missing or invalid")
        if not isinstance(item.get("restore_verified"), bool):
            raise ManifestError("Artifact restore_verified must be a boolean")
        if item.get("drive_file_id") is not None and not isinstance(item["drive_file_id"], str):
            raise ManifestError("Artifact drive_file_id must be a string or null")
        if item.get("provider_md5") is not None and not isinstance(item["provider_md5"], str):
            raise ManifestError("Artifact provider_md5 must be a string or null")
        if item.get("remote_readback_sha256") is not None and not HEX_SHA256.fullmatch(
            str(item["remote_readback_sha256"])
        ):
            raise ManifestError("Artifact read-back SHA-256 is invalid")
        if item.get("attempt_count") is not None and (
            isinstance(item["attempt_count"], bool) or not isinstance(item["attempt_count"], int)
            or item["attempt_count"] < 0
        ):
            raise ManifestError("Artifact attempt_count must be a non-negative integer")
        if "row_count" in item and item["row_count"] is not None and (
            isinstance(item["row_count"], bool) or not isinstance(item["row_count"], int) or item["row_count"] < 0
        ):
            raise ManifestError("Artifact row_count must be a non-negative integer")
        if not isinstance(item["bytes"], int) or item["bytes"] <= 0:
            raise ManifestError("Artifact size must be a positive integer")
        if not HEX_SHA256.fullmatch(str(item["sha256"])):
            raise ManifestError("Artifact SHA-256 is missing or invalid")
        if item["role"] == "retained_raw_response" and retention.get("approved") is not True:
            raise ManifestError("Raw response upload requires an approved retention policy")
    return raw


def _resolve_local(root: Path, relative: str) -> Path:
    root = root.resolve(strict=True)
    candidate = (root / Path(*PurePosixPath(relative.replace("\\", "/")).parts)).resolve(strict=True)
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise ManifestError("Local artifact resolves outside the chunk directory") from exc
    if not candidate.is_file():
        raise ManifestError("Local artifact path is not a regular file")
    return candidate


def _remote_name(logical_path: str) -> str:
    normalized = logical_path.replace("\\", "/").strip("/")
    suffix = sha256_bytes(normalized.encode("utf-8"))[:12]
    return f"{normalized.replace('/', '__')}--{suffix}"


def _mime_type(role: str, path: Path) -> str:
    if role in {"manifest", "qc"} or path.suffix.lower() == ".json":
        return "application/json"
    if path.suffix.lower() == ".parquet":
        return "application/vnd.apache.parquet"
    if role == "retained_raw_response" and path.suffix.lower() in {".gz", ".gzip"}:
        return "application/gzip"
    return mimetypes.guess_type(path.name)[0] or "application/octet-stream"


class M2DatasetUploader:
    """Upload one QC-passing chunk; never deletes local data or checkpoints."""

    def __init__(
        self, adapter: DriveAdapter, journal: UploadJournal, *,
        chunk_bytes: int = 8 << 20, max_retries: int = 5,
        retry_base_seconds: float = 1.0, sleep: Callable[[float], None] = time.sleep,
    ):
        if chunk_bytes < 256 * 1024 or chunk_bytes % (256 * 1024):
            raise ValueError("chunk_bytes must be a multiple of 256 KiB")
        if max_retries < 0 or retry_base_seconds < 0:
            raise ValueError("Retry settings must be non-negative")
        self.adapter = adapter
        self.journal = journal
        self.chunk_bytes = chunk_bytes
        self.max_retries = max_retries
        self.retry_base_seconds = retry_base_seconds
        self.sleep = sleep

    def upload_manifest(
        self, manifest_path: Path | str, destination: VerifiedDestination,
        *, receipt_path: Path | str | None = None,
    ) -> dict[str, Any]:
        if not isinstance(destination, VerifiedDestination):
            raise OAuthConfirmationRequired("Verify the fresh OAuth identity, folder, and quota before upload")
        try:
            verified_at = datetime.fromisoformat(destination.verified_at_utc.replace("Z", "+00:00"))
        except ValueError as exc:
            raise OAuthConfirmationRequired("Drive destination verification timestamp is invalid") from exc
        if verified_at.tzinfo is None:
            raise OAuthConfirmationRequired("Drive destination verification timestamp must include a timezone")
        if (datetime.now(timezone.utc) - verified_at).total_seconds() > 900:
            raise OAuthConfirmationRequired("Drive destination verification is older than 15 minutes")
        manifest_path = Path(manifest_path).resolve(strict=True)
        try:
            raw = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ManifestError(f"Cannot read chunk manifest ({type(exc).__name__})") from exc
        manifest = _validate_manifest(raw)
        if destination.available_bytes is None:
            raise M2UploadError("Drive did not report an available quota; upload is blocked")
        required_bytes = sum(int(item["bytes"]) for item in manifest["objects"]) + manifest_path.stat().st_size
        if destination.available_bytes < required_bytes:
            raise M2UploadError("Drive quota is below the manifest's required upload bytes")
        chunk = manifest["chunk"]
        chunk_id = str(chunk["chunk_id"])
        tier_folder = self.adapter.ensure_folder(
            destination.folder_id, f"tier-{manifest['dataset']['tier'].lower()}",
            _idempotency_key("folder", f"tier/{manifest['dataset']['tier'].lower()}", manifest["dataset"]["sampling_manifest_sha256"]),
        )
        epoch_folder = self.adapter.ensure_folder(
            tier_folder["id"], f"epoch={int(chunk['epoch'])}",
            _idempotency_key(chunk_id, f"folder/epoch={int(chunk['epoch'])}", manifest["dataset"]["sampling_manifest_sha256"]),
        )
        range_folder = self.adapter.ensure_folder(
            epoch_folder["id"], f"range={chunk_id}",
            _idempotency_key(chunk_id, "folder/range", manifest["dataset"]["sampling_manifest_sha256"]),
        )

        root = manifest_path.parent
        specifications: list[dict[str, Any]] = []
        for item in manifest["objects"]:
            path = _resolve_local(root, item["local_path"])
            specifications.append(self._artifact_spec(
                chunk_id, root, path, str(item["logical_path"]), str(item["role"]),
                int(item["bytes"]), str(item["sha256"]),
            ))
        manifest_logical = f"control/{_remote_name(manifest_path.name)}"
        if not any(spec["local_path"] == manifest_path for spec in specifications):
            manifest_hash = sha256_file(manifest_path)
            specifications.append(self._artifact_spec(
                chunk_id, root, manifest_path, manifest_logical, "manifest",
                manifest_path.stat().st_size, manifest_hash,
            ))

        uploaded: list[dict[str, Any]] = []
        for spec in specifications:
            uploaded.append(self._upload_one(spec, range_folder["id"]))
        receipt = {
            "schema_version": "solanamev.m2.upload-receipt.v1",
            "status": "PASS" if all(x["upload_state"] == "RESTORE_VERIFIED" for x in uploaded) else "PARTIAL",
            "dataset_tier": manifest["dataset"]["tier"],
            "sampling_manifest_sha256": manifest["dataset"]["sampling_manifest_sha256"],
            "chunk_id": chunk_id,
            "epoch": int(chunk["epoch"]),
            "slot_range": [int(chunk["start_slot"]), int(chunk["end_slot_exclusive"])],
            "manifest_sha256": sha256_file(manifest_path),
            "drive_folder_ids": {
                "dataset": destination.folder_id,
                "tier": tier_folder["id"],
                "epoch": epoch_folder["id"],
                "range": range_folder["id"],
            },
            "objects": uploaded,
            "local_cleanup_allowed": False,
            "created_at_utc": utc_now(),
        }
        if receipt_path is not None:
            self.write_receipt(Path(receipt_path), receipt)
        return receipt

    @staticmethod
    def write_receipt(path: Path, receipt: dict[str, Any]) -> None:
        """Write an additive receipt; refuse to overwrite an existing report."""
        path = Path(path)
        if path.exists():
            raise FileExistsError(f"Refusing to overwrite an existing upload receipt: {path.name}")
        path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = path.with_name(path.name + ".partial")
        payload = canonical_json_bytes(receipt)
        with temp_path.open("xb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_path, path)

    @staticmethod
    def _artifact_spec(
        chunk_id: str, root: Path, path: Path, logical_path: str,
        role: str, expected_bytes: int, expected_sha256: str,
    ) -> dict[str, Any]:
        actual_bytes = path.stat().st_size
        actual_hash = sha256_file(path)
        if actual_bytes != expected_bytes or actual_hash != expected_sha256:
            raise IntegrityCheckFailed(f"Local artifact does not match manifest: {logical_path}")
        if role == "retained_raw_response":
            # _validate_manifest has already checked the explicit retention approval.
            pass
        return {
            "chunk_id": chunk_id,
            "logical_path": logical_path,
            "role": role,
            "local_path": path,
            "size_bytes": actual_bytes,
            "sha256": actual_hash,
            "mime_type": _mime_type(role, path),
            "remote_name": _remote_name(logical_path),
        }

    def _upload_one(self, spec: dict[str, Any], parent_id: str) -> dict[str, Any]:
        chunk_id = spec["chunk_id"]
        logical_path = spec["logical_path"]
        local_path: Path = spec["local_path"]
        size = spec["size_bytes"]
        digest = spec["sha256"]
        key = _idempotency_key(chunk_id, logical_path, digest)
        row = self.journal.prepare(
            key=key, chunk_id=chunk_id, logical_path=logical_path,
            role=spec["role"], local_path=local_path, sha256=digest, size_bytes=size,
        )
        matches = self.adapter.find_by_idempotency_key(parent_id, key)
        if len(matches) > 1:
            raise DuplicateRemoteObject(f"Drive contains multiple objects for {logical_path}")
        remote: dict[str, Any] | None = None
        if matches:
            remote = matches[0]
            if row.get("drive_file_id") and row["drive_file_id"] != remote.get("id"):
                raise DuplicateRemoteObject(f"Drive object conflicts with the journal for {logical_path}")
            self.journal.update(
                key, "REMOTE_FOUND", drive_file_id=remote["id"],
                state="REMOTE_UPLOADED", confirmed_byte_offset=size,
            )
        else:
            remote, row = self._transfer_missing(spec, parent_id, key, row)
        self._validate_remote(remote, key, digest, size, logical_path)

        readback_sha: str | None = None
        read_bytes = 0
        for verify_attempt in range(self.max_retries + 1):
            remote_digest = hashlib.sha256()
            read_bytes = 0
            try:
                for content in self.adapter.iter_download(str(remote["id"]), self.chunk_bytes):
                    if not isinstance(content, bytes):
                        content = bytes(content)
                    read_bytes += len(content)
                    remote_digest.update(content)
                readback_sha = remote_digest.hexdigest()
                break
            except RetryableDriveError as error:
                row = self.journal.get(key) or {}
                attempts = int(row.get("attempt_count") or 0) + 1
                self.journal.update(
                    key, "READBACK_RETRY", attempt=attempts,
                    state="REMOTE_UPLOADED", attempt_count=attempts,
                    last_http_status=error.status or None,
                    last_error_class=type(error).__name__,
                )
                if verify_attempt >= self.max_retries:
                    raise
                self.sleep(self.retry_base_seconds * (2 ** verify_attempt))
        if readback_sha is None:
            raise M2UploadError("Remote read-back did not complete")
        if read_bytes != size or readback_sha != digest:
            self.journal.update(
                key, "RESTORE_VERIFICATION_FAILED",
                state="FAILED", readback_sha256=readback_sha,
                last_error_class="IntegrityCheckFailed",
            )
            raise IntegrityCheckFailed(f"Remote read-back hash or size mismatch: {logical_path}")
        if sha256_file(local_path) != digest or local_path.stat().st_size != size:
            self.journal.update(
                key, "LOCAL_CHANGED_DURING_UPLOAD",
                state="FAILED", last_error_class="IntegrityCheckFailed",
            )
            raise IntegrityCheckFailed(f"Local artifact changed during upload: {logical_path}")
        verified_at = utc_now()
        provider_md5 = remote.get("md5Checksum")
        self.journal.update(
            key, "RESTORE_VERIFIED", state="RESTORE_VERIFIED",
            confirmed_byte_offset=size, provider_md5=provider_md5,
            readback_sha256=readback_sha, verified_at_utc=verified_at,
            last_error_class=None, next_retry_at_utc=None,
        )
        final_row = self.journal.get(key) or {}
        return {
            "logical_path": logical_path,
            "role": spec["role"],
            "bytes": size,
            "sha256": digest,
            "drive_file_id": remote["id"],
            "provider_md5": provider_md5,
            "upload_state": "RESTORE_VERIFIED",
            "restore_verified": True,
            "remote_readback_sha256": readback_sha,
            "attempt_count": int(final_row.get("attempt_count") or 0),
            "verified_at_utc": verified_at,
        }

    def _transfer_missing(
        self, spec: dict[str, Any], parent_id: str, key: str,
        row: dict[str, Any],
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        size = spec["size_bytes"]
        file_id = row.get("drive_file_id")
        if row.get("state") == "RESTORE_VERIFIED" and file_id:
            raise RemoteObjectMissing(f"Previously verified Drive object is missing: {spec['logical_path']}")
        if file_id:
            existing = self.adapter.get_file(str(file_id))
            if existing:
                return existing, row
        else:
            file_id = self.journal.assign_file_id(key, self.adapter.generate_file_id())
            row = self.journal.get(key) or row

        session_uri = row.get("resumable_session_uri")
        offset = int(row.get("confirmed_byte_offset") or 0)
        if session_uri:
            try:
                progress = self.adapter.query_upload(str(session_uri), size)
            except ExpiredUploadSession:
                progress = None
            if progress is None:
                existing = self.adapter.get_file(str(file_id))
                if existing:
                    return existing, row
                session_uri = None
                offset = 0
                self.journal.update(
                    key, "SESSION_EXPIRED", state="PENDING",
                    resumable_session_uri=None, confirmed_byte_offset=0,
                )
            elif progress.remote_file:
                return progress.remote_file, row
            else:
                offset = progress.next_offset
                if offset < 0 or offset > size:
                    raise M2UploadError("Drive returned an out-of-range resumable offset")
                self.journal.update(
                    key, "RESUME_OFFSET_CONFIRMED", state="UPLOADING",
                    confirmed_byte_offset=offset,
                )

        if not session_uri:
            session_uri, completed = self._start_session(spec, parent_id, key, str(file_id))
            if completed:
                return completed, self.journal.get(key) or row
            assert session_uri is not None
            offset = 0
            self.journal.update(
                key, "SESSION_CREATED", state="UPLOADING",
                resumable_session_uri=session_uri, confirmed_byte_offset=0,
            )

        failures = 0
        remote: dict[str, Any] | None = None
        while offset < size:
            with spec["local_path"].open("rb") as stream:
                stream.seek(offset)
                data = stream.read(min(self.chunk_bytes, size - offset))
            if not data:
                raise IntegrityCheckFailed(f"Unexpected EOF in local artifact: {spec['logical_path']}")
            try:
                progress = self.adapter.put_upload_chunk(
                    str(session_uri), start=offset, total=size, data=data,
                )
                failures = 0
                row = self.journal.get(key) or row
                attempts = int(row.get("attempt_count") or 0) + 1
                offset = progress.next_offset
                if offset > size or offset < 0:
                    raise M2UploadError("Drive returned an out-of-range upload offset")
                if progress.remote_file:
                    remote = progress.remote_file
                    offset = size
                elif offset <= int(row.get("confirmed_byte_offset") or 0) and offset < size:
                    raise M2UploadError("Drive made no forward progress on a resumable upload")
                self.journal.update(
                    key, "CHUNK_ACKNOWLEDGED", attempt=attempts,
                    state="UPLOADING", confirmed_byte_offset=offset,
                    attempt_count=attempts, last_http_status=None,
                    last_error_class=None,
                )
            except ExpiredUploadSession:
                failures += 1
                existing = self.adapter.get_file(str(file_id))
                if existing:
                    remote = existing
                    offset = size
                    continue
                row = self.journal.get(key) or row
                attempts = int(row.get("attempt_count") or 0) + 1
                self.journal.update(
                    key, "SESSION_EXPIRED", attempt=attempts,
                    state="UPLOADING", attempt_count=attempts,
                    last_error_class="ExpiredUploadSession",
                )
                if failures > self.max_retries:
                    self.journal.update(
                        key, "RETRY_LIMIT_REACHED", attempt=attempts,
                        state="FAILED", last_error_class="ExpiredUploadSession",
                    )
                    raise
                session_uri, completed = self._start_session(spec, parent_id, key, str(file_id))
                if completed:
                    remote = completed
                    offset = size
                    continue
                assert session_uri is not None
                offset = 0
                self.journal.update(
                    key, "SESSION_RESTARTED", attempt=attempts, state="UPLOADING",
                    resumable_session_uri=session_uri, confirmed_byte_offset=0,
                )
                self.sleep(self.retry_base_seconds * (2 ** (failures - 1)))
            except RetryableDriveError as error:
                row = self.journal.get(key) or row
                failures += 1
                attempts = int(row.get("attempt_count") or 0) + 1
                self.journal.update(
                    key, "TRANSIENT_FAILURE", attempt=attempts,
                    state="UPLOADING", attempt_count=attempts,
                    last_http_status=error.status or None,
                    last_error_class=type(error).__name__,
                )
                if failures > self.max_retries:
                    self.journal.update(
                        key, "RETRY_LIMIT_REACHED", attempt=attempts,
                        state="FAILED", last_error_class=type(error).__name__,
                    )
                    raise
                try:
                    progress = self.adapter.query_upload(str(session_uri), size)
                except RetryableDriveError:
                    progress = TransferProgress(offset)
                if progress is None:
                    existing = self.adapter.get_file(str(file_id))
                    if existing:
                        remote = existing
                        offset = size
                    else:
                        session_uri, completed = self._start_session(
                            spec, parent_id, key, str(file_id),
                        )
                        if completed:
                            remote = completed
                            offset = size
                            continue
                        assert session_uri is not None
                        offset = 0
                        self.journal.update(
                            key, "SESSION_RESTARTED", attempt=attempts,
                            state="UPLOADING", resumable_session_uri=session_uri,
                            confirmed_byte_offset=0,
                        )
                elif progress.remote_file:
                    remote = progress.remote_file
                    offset = size
                else:
                    offset = progress.next_offset
                    self.journal.update(
                        key, "RESUME_OFFSET_CONFIRMED", attempt=attempts,
                        state="UPLOADING", confirmed_byte_offset=offset,
                    )
                if remote is None:
                    self.sleep(self.retry_base_seconds * (2 ** (failures - 1)))
        if remote is None:
            remote = self.adapter.get_file(str(file_id))
        if not remote:
            raise M2UploadError("Resumable upload ended without a remote file resource")
        return remote, self.journal.get(key) or row

    def _start_session(
        self, spec: dict[str, Any], parent_id: str, key: str, file_id: str,
    ) -> tuple[str | None, dict[str, Any] | None]:
        for retry_index in range(self.max_retries + 1):
            try:
                session_uri = self.adapter.begin_resumable_upload(
                    file_id=file_id, parent_id=parent_id,
                    name=spec["remote_name"], mime_type=spec["mime_type"],
                    size=spec["size_bytes"], idempotency_key=key,
                    sha256=spec["sha256"],
                )
                return session_uri, None
            except FileIdConflict:
                existing = self.adapter.get_file(file_id)
                if existing:
                    return None, existing
                raise
            except RetryableDriveError as error:
                row = self.journal.get(key) or {}
                attempts = int(row.get("attempt_count") or 0) + 1
                self.journal.update(
                    key, "SESSION_START_RETRY", attempt=attempts,
                    state="PENDING", attempt_count=attempts,
                    last_http_status=error.status or None,
                    last_error_class=type(error).__name__,
                )
                if retry_index >= self.max_retries:
                    self.journal.update(
                        key, "RETRY_LIMIT_REACHED", attempt=attempts,
                        state="FAILED", last_error_class=type(error).__name__,
                    )
                    raise
                self.sleep(self.retry_base_seconds * (2 ** retry_index))
        raise M2UploadError("Could not create a resumable upload session")

    @staticmethod
    def _validate_remote(
        remote: dict[str, Any] | None, key: str, sha256: str,
        size: int, logical_path: str,
    ) -> None:
        if not remote or not remote.get("id"):
            raise IntegrityCheckFailed(f"Drive did not return metadata for {logical_path}")
        app_properties = remote.get("appProperties", {})
        if app_properties.get(IDEMPOTENCY_APP_PROPERTY) != key:
            raise IdempotencyConflict(f"Remote idempotency marker differs for {logical_path}")
        if app_properties.get(SHA256_APP_PROPERTY) != sha256:
            raise IdempotencyConflict(f"Remote SHA-256 marker differs for {logical_path}")
        remote_size = remote.get("size")
        if remote_size is not None and int(remote_size) != size:
            raise IntegrityCheckFailed(f"Remote size differs for {logical_path}")


def build_authorized_session(credentials: Any, *, oauth_reauthorized: bool) -> Any:
    """Create an HTTP session only after explicit fresh-OAuth confirmation.

    This function does not load, refresh, print, or persist credentials.
    """
    return GoogleDriveV3Adapter.from_credentials(
        credentials, oauth_reauthorized=oauth_reauthorized,
    ).session


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Upload one QC-passing SolanaMEV M2 chunk to its dedicated Drive folder.")
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--token-file", required=True, type=Path)
    parser.add_argument("--expected-account", required=True)
    parser.add_argument("--dataset-folder-id", required=True)
    parser.add_argument("--backup-root-folder-id", required=True)
    parser.add_argument("--journal", type=Path, default=DEFAULT_JOURNAL)
    parser.add_argument("--receipt", type=Path)
    parser.add_argument("--chunk-bytes", type=int, default=8 << 20)
    parser.add_argument("--max-retries", type=int, default=5)
    parser.add_argument(
        "--oauth-reauthorized", action="store_true",
        help="Required owner confirmation: old OAuth consent was revoked and a fresh grant was issued.",
    )
    args = parser.parse_args(argv)
    if not args.oauth_reauthorized:
        print(
            "BLOCKED: first revoke the old OAuth grant, authorize the correct Drive account, "
            "then rerun with --oauth-reauthorized.",
            file=sys.stderr,
        )
        return 2
    try:
        from google.oauth2.credentials import Credentials
        credentials = Credentials.from_authorized_user_file(
            str(args.token_file), scopes=[DRIVE_FILE_SCOPE],
        )
        adapter = GoogleDriveV3Adapter.from_credentials(
            credentials, oauth_reauthorized=True,
        )
        destination = adapter.verify_destination(
            folder_id=args.dataset_folder_id,
            expected_email=args.expected_account,
            backup_root_id=args.backup_root_folder_id,
        )
        with UploadJournal(args.journal) as journal:
            uploader = M2DatasetUploader(
                adapter, journal, chunk_bytes=args.chunk_bytes,
                max_retries=args.max_retries,
            )
            receipt = uploader.upload_manifest(
                args.manifest, destination, receipt_path=args.receipt,
            )
        print(json.dumps(receipt, ensure_ascii=False, indent=2))
        return 0 if receipt["status"] == "PASS" else 1
    except Exception as exc:
        # Do not print provider bodies, OAuth data, session URIs, or file contents.
        print(f"ERROR: {type(exc).__name__}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
