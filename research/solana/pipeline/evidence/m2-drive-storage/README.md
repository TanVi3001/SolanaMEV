# M2 Google Drive storage and uploader evidence

**Checked:** 2026-11-15
**Scope:** secure OAuth recovery and a separate M2 dataset upload path. No OAuth check, live Drive upload, research-data transfer, CAR/RPC/HPC, scheduler change, Notion change, or dataset mutation was performed in this turn.

## Security incident and impact

A broad local search in an earlier session emitted the contents of these ignored local files into one assistant tool output:

- SolanaMEV-Backup/config/token.json
- SolanaMEV-Backup/config/credentials.json

Treat the OAuth refresh credential and OAuth client configuration as exposed. No values are repeated here. The output is part of the conversation/tool trace and cannot be purged by this project. Git did not track either file, and 16 local backup logs checked did not contain OAuth markers.

After that output, the only remote operation was one 183-byte synthetic probe upload and read-back using the existing backup OAuth configuration. No research data, CAR, or Parquet was transferred. That call may have refreshed the old OAuth token. No credential has been read or used in this turn. The old grant must not be used for further upload. No access has been revoked because that could interrupt the existing backup.

**Current security status: HOLD.** Before any new Drive call, revoke the old app grant and issue fresh consent for the correct backup account. See oauth-recovery.md. Do not run the old drive_test.py: it automatically refreshes an expired token.

## Historical storage probe

| Check | Historical result | Limit |
|---|---|---|
| Account and folder | Correct backup OAuth account; M2-Dataset child under SolanaMEV-Backup | Must recheck only after fresh authorization |
| Quota | 5,489,619,526,472 bytes were available at probe time | Historical; not current quota or full-dataset capacity |
| Synthetic upload | 183-byte JSON probe uploaded | No research data |
| Restore/read-back | SHA-256 matched; provider MD5 matched | Proves only this tiny historical probe |
| Existing backup policy | Preserved; no filter or exclusion changed | Scheduler remains Disabled |
| Retention cleanup | Not approved; no files removed | Cleanup stays disabled |

The public-safe historical probe summary (without internal Drive folder/file IDs) is in drive_storage_probe_summary_v1.json. The original local probe result is preserved unmodified and is not included in the public commit because it contains internal Drive identifiers. The historical Drive session used for that probe is not authority to access Drive now.

The frozen Tier-B sampling manifest remains SHA-256 365e3abc630f050cb4479fc4fdd1541c89ec193aba93316953e40061cc65024f. Candidate epoch 741 remains range [320113280,320113344), ID r-455441b9302193db. No sampling manifest, checkpoint, or dataset was changed.

## Uploader implementation

The new m2_drive_uploader.py is independent of SolanaMEV-Backup and never changes the existing code/docs backup filters. It accepts only completed QC-PASS chunk manifests, hashes every local artifact, uploads Parquet/manifest/QC and raw responses only when retention is explicitly approved, and leaves CAR bodies as remote Old Faithful references unless the research retention plan changes.

The uploader uses:

- A durable SQLite journal with WAL/FULL sync; the journal schema is applied idempotently.
- A stable idempotency key derived from chunk ID, logical path, and SHA-256.
- A generated Drive file ID saved before transfer; resumable upload state and session URI stay in the ignored local journal.
- Bounded exponential retry, offset query, resume after interruption, and same-ID restart after an expired session.
- Duplicate detection and hard conflict on changed content; no overwrite or delete.
- Streamed Drive read-back with byte-count and SHA-256 verification before RESTORE_VERIFIED.
- A sanitized additive receipt; local cleanup always remains disabled.
- A CLI gate that refuses to read a token file unless the explicit --oauth-reauthorized owner-confirmation flag is supplied. The code does not refresh credentials intentionally, print token material, or write credentials.

Offline focused tests use synthetic bytes and mock Drive responses only: **16/16 PASS**. They cover upload/read-back, retry after lost acknowledgement, SQLite resume, repeated idempotent runs, duplicates/conflicts, expired session, remote-read retry, retention gate, quota gate, OAuth gate, account/folder permission, generated IDs, resumable status, and CLI refusal before reading a token file.

**Uploader result: LOCAL MOCK PASS / LIVE DRIVE BLOCKED.** No new OAuth consent, live destination check, current quota check, or live M2 upload/read-back has been verified. Mock tests do not substitute for this live check.

## OAuth recovery sequence

1. Sign in to the Google account used by the existing SolanaMEV-Backup OAuth setup. The account is recorded redacted in the historical probe result and may differ from the Drive plugin account.
2. In Google Account → Security → third-party connections, remove access for the app associated with this backup OAuth client. Do this when no backup is running; removal can interrupt existing backup features. Google documents this revocation flow at https://support.google.com/accounts/answer/13533235?hl=en-A.
3. Because OAuth configuration appeared in output, rotate/recreate the Desktop OAuth client in Google Cloud Console if appropriate. Keep replacement client configuration and tokens local, ignored, and out of chat/Git.
4. Grant fresh user consent to the intended backup account and the existing least-privilege drive.file scope. Store the new token in a new local file.
5. The backup repo currently has no safe interactive reauthorization command. Do not run drive_test.py, because it loads the prior token with automatic refresh enabled. Do not manually inspect or paste secret values.
6. Only after the owner confirms old-grant revocation and fresh authorization may OAuth be inspected. Then run one tiny synthetic live upload/read-back to the M2 folder first. The uploader's --oauth-reauthorized flag is an explicit confirmation gate; it does not itself revoke or authorize anything.

Google resumable upload behavior and session recovery are documented at https://developers.google.com/workspace/drive/api/guides/manage-uploads. This uploader's live behavior remains unverified until the safe synthetic check above is complete.

## Local resource gate for epoch 741

Resource snapshot after the focused tests on 2026-11-15:

| Gate | Measured | Required | Result |
|---|---:|---:|---|
| C: free space | 0.23 GiB | C: not critical | FAIL |
| E: free space | 27.29 GiB | at least 5 GiB | PASS |
| Free RAM | 1.15 GiB | at least 2.05 GiB | FAIL |
| Current shell TEMP/TMP | C:\TEMP | process helper must route to E: | FAIL in this shell |
| Active ingest process | None found (only this PowerShell matched) | None | PASS |

No new ingest was attempted. The helper is process-scoped and was used for the focused test run; it was not made a system-wide change. Current resource gates and OAuth hold both block the prepared range. Recheck resources immediately before any future run. Do not delete data, logs, cache, checkpoint, raw data, or Parquet to force a pass.

## Reproduction and tracked files

From the repository root in PowerShell:

~~~powershell
. .\research\solana\environment\activate-solana-env.ps1
py -3.11 -B -m unittest discover -s research/solana/pipeline -p test_m2_drive_uploader.py -v
~~~

This test command performs no OAuth or network access. Expected result: 16 tests, all passing.

- m2_chunk_manifest.schema.json — chunk provenance and upload/read-back contract.
- drive_storage_probe_summary_v1.json — redacted historical synthetic-probe result; internal Drive IDs omitted.
- upload_journal.schema.sql — persistent journal schema used by the uploader.
- m2_drive_uploader_validation_v1.json — local test and live status record.
- oauth-recovery.md — operator checklist with no credential values.
- SHA256SUMS.txt — hashes of tracked implementation and evidence, relative to the repository root.

The synthetic probe's historical upload/read-back evidence is retained as-is. No raw blocks, CAR, Parquet dataset, credentials, or OAuth token files are included.
