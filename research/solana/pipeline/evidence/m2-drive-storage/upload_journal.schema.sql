-- Runtime schema used by m2_drive_uploader.py.
-- Store this database under the ignored E: project state/tmp path, never in Git.
-- Reapplying this DDL is safe; resumable session URIs remain local-only.
PRAGMA journal_mode = WAL;
PRAGMA synchronous = FULL;

CREATE TABLE IF NOT EXISTS upload_objects (
    idempotency_key TEXT PRIMARY KEY,
    chunk_id TEXT NOT NULL,
    logical_path TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('parquet','manifest','qc','retained_raw_response','checksum')),
    local_path TEXT NOT NULL,
    local_sha256 TEXT NOT NULL CHECK (length(local_sha256) = 64),
    size_bytes INTEGER NOT NULL CHECK (size_bytes >= 0),
    state TEXT NOT NULL CHECK (state IN ('PENDING','UPLOADING','REMOTE_UPLOADED','RESTORE_VERIFIED','FAILED')),
    drive_file_id TEXT,
    resumable_session_uri TEXT,
    confirmed_byte_offset INTEGER NOT NULL DEFAULT 0 CHECK (confirmed_byte_offset >= 0),
    attempt_count INTEGER NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
    last_http_status INTEGER,
    last_error_class TEXT,
    next_retry_at_utc TEXT,
    provider_md5 TEXT,
    readback_sha256 TEXT,
    verified_at_utc TEXT,
    created_at_utc TEXT NOT NULL,
    updated_at_utc TEXT NOT NULL,
    UNIQUE (chunk_id, logical_path)
);

CREATE TABLE IF NOT EXISTS upload_events (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    idempotency_key TEXT NOT NULL REFERENCES upload_objects(idempotency_key),
    event_type TEXT NOT NULL,
    event_at_utc TEXT NOT NULL,
    attempt INTEGER NOT NULL,
    details_json TEXT NOT NULL DEFAULT '{}'
);

CREATE INDEX IF NOT EXISTS upload_objects_state_retry_idx ON upload_objects(state, next_retry_at_utc);
CREATE INDEX IF NOT EXISTS upload_events_key_time_idx ON upload_events(idempotency_key, event_at_utc);
