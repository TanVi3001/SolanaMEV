# Deviations from the RQ2 pre-registration

## D1 (2026-12-14): fetch robustness in pipeline/car_reader.py

What happened. In the first 17.5 h of the confirmatory fetch (jobs 392751-392753), 492 of 2,233 units ended with
status "retry". The causes were transient: HTTP 429 (rate limiting) from files.old-faithful.net while reading
epoch metadata (220 attempts with a recorded error line), faithful-cli failing to open a remote index with
status 429 and then serving "Epoch N is not available" for the whole window (243 units, exit code 2, spread over
all epochs), and a few network errors (unreachable, TLS timeout, 503, 520). Failures peaked between 02:00 and
05:00 local time (up to 100% per hour) and stayed near 10% otherwise.

Change. pipeline/car_reader.py only (not listed in CODE.sha256):
- http_bytes retries HTTP 429/5xx and network errors up to 6 times with back-off (Retry-After or 15 s doubling,
  cap 300 s, +/-30% jitter); 404 and other client errors are not retried.
- start_faithful_rpc waits until the epoch index is loaded (log line "Loaded N blocks from blocks index") and
  restarts faithful-cli up to 4 times with back-off (45 s doubling, cap 600 s) when the log reports that the epoch
  could not be created, when the process exits, or when the start times out. If the RPC answers and neither marker
  appears within 120 s, it proceeds as before.

Effect on results. None intended: the same bytes are read from the same source; only failed attempts are repeated.
Units already completed are not re-run. Units in status "retry" are re-run by the chain job (rq2c_next.sbatch) up to
max-attempts 3, as planned. run_pilot.py and all analysis code are unchanged (hashes in CODE.sha256 still match).

Files. car_reader.py before: sha256 60a714a8270d8b86ecb5dcb9ed3efec3c27c40200c905e6e8066577e8df59504 (copy: car_reader.before_backoff.py.txt); after: sha256 b30969b66f82768ef06c3d0ba5d58b65edf45e58d65bff5aa7cccc8c31b79ce6.
Deployed on HPC 2026-12-14 ~11:20 +07; the old copy is kept as pipeline/car_reader.py.bak_20261214 on HPC.
Test: fake faithful process (fail then succeed) and fake 429/404 responses; one real failed unit (task 2067) re-run.

## Note N1 (2026-12-14, no change made): partial units after D1

Since D1 (11:20 +07), 141 of 1,506 units ended in status "retry", all with run status "partial" (64 slots, 49-63
blocks). In each, faithful-cli logged "failed to read remote file ... unexpected EOF" from files.old-faithful.net
(Cloudflare; a 2 KB range read took up to 16 s at 21:20), after which the same slots kept failing inside that
faithful-cli process through both recovery rounds (about 7 min). Test: a fresh faithful-cli for epoch 969 served all
five failed slots of unit 2372 (418884424-426, 418884478-479) on the second try; the first try hit the same EOF.
So the archive data are intact and the failures are transient. They are handled by the planned unit re-run with a new
faithful-cli (max-attempts 3). No code was changed: run_pilot.py is listed in CODE.sha256, and the re-run costs about
9% more fetch time. Expected loss if attempts were independent: about 0.1% of clusters.

## D2 (2026-12-16): fewer clusters fetched at once in the re-runs

What happened. On 2026-12-16 the failure rate of the first pass rose from about 5% (01:00-08:00 +07) to 100% from 12:00
on. The archive host files.old-faithful.net answered some requests from the compute node with HTTP 429 (one of two probes
at 16:57). At 16:54 the state was: 8,428 units done, 1,429 ended with status "retry", 143 without a result. In units.csv the
failures by stratum were 482 of 2,000 clusters before epoch 964 and 947 of 8,000 from epoch 964; epochs 957 and 1080-1082
had no completed cluster and epoch 956 had five. Three worker jobs with 10 clusters each were running.

Change. jobs/rq2_confirm_fetch.sbatch only (not listed in CODE.sha256): default PAR, the number of clusters fetched at once
per worker, from 10 to 4. Made at 17:08 +07, before the first re-run round. The running first-pass jobs are not affected.
sha256 before: 2e07dd1edc96c76826af994f06ec3e0e8a2e80d015bbd676fd4592f721b32062; after:
cca7dd9ca72480ddeff17581c01440e8f6b2d4d20297cafa70a81c3ca6e26509. Old copy on HPC: rq2_confirm_fetch.sbatch.bak_par10_20261216.

Effect on results. None intended: same plan, same source, same QC, same limit of three attempts. Only the fetch speed
changes. No outcome of the confirmatory sample was read for this decision; it rests on fetch status alone.
