# OAuth credential recovery for SolanaMEV M2

## Why this is required

OAuth material from the local SolanaMEV-Backup token and client-configuration files appeared in an assistant tool output during an earlier session. Treat the refresh credential and client configuration as exposed. The existing token must not be used for another Drive call. The project cannot erase conversation/tool history.

No credential was revoked or checked during the current task. The only remote operation after the disclosure was one 183-byte synthetic probe upload/read-back; no CAR, Parquet, or research data was sent.

## Revoke the old grant

1. Wait until SolanaMEV-Backup has no sync/restore operation running. Revocation can interrupt that backup.
2. In a browser signed into the exact Google account used by SolanaMEV-Backup, open Google Account → Security → third-party connections:
   https://myaccount.google.com/connections
3. Find the app associated with the backup Desktop OAuth client and remove its access. The app may be displayed as SolanaMEV Drive Backup or by the OAuth consent-screen name.
4. Do not delete Drive folders, files, backup manifests, or local state as part of revocation.
5. Keep the backup scheduler Disabled until a fresh token has been issued and the owner decides what to do next.

Google's account help explains how to remove third-party app access and notes that some app features may stop working:
https://support.google.com/accounts/answer/13533235?hl=en-A

## Issue fresh consent safely

1. If rotating the Desktop OAuth client, do it in the Google Cloud project that owns the backup integration. Download the replacement client configuration directly to the local ignored config folder. Never paste it in chat or commit it.
2. Reauthorize the intended backup Google account with only the existing drive.file scope. Confirm the account selected in the browser before accepting.
3. The current backup repository has no safe interactive authorization command. Its drive_test.py calls the existing credential builder with automatic refresh enabled, so do not run it against the old token.
4. Save the newly authorized token to a new local file under the ignored config directory. Do not overwrite the old token until the fresh consent is complete; do not print or inspect secret fields in terminal output.
5. Confirm to Codex that the old grant has been revoked and a fresh grant has been issued. Only then may the new token be read for a metadata check or used by the M2 uploader.

## First permitted M2 check after confirmation

Start with a tiny synthetic artifact, not epoch data. The M2 uploader checks the Google account, backup root, M2-Dataset folder, create permission, and reported quota before transfer. Confirm the displayed account matches the intended backup identity. Require the remote read-back byte count and SHA-256 to match before considering the storage path usable.

The uploader flag --oauth-reauthorized is an owner-attestation gate only; it does not perform revocation or create consent. Do not use it until both actions above are complete. No live OAuth check or M2 upload has been run in this task.