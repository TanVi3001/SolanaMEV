# Changes after FROZEN.sha256 (early extension sample)

## E1 (2026-12-16, 23:25 +07): fewer clusters fetched at once

Change. jobs/early/early_fetch.sbatch only: default PAR, the number of clusters fetched at once per worker, from 10 to 4.
Reason: the same setting of 10 was in use when files.old-faithful.net limited the RQ2 fetch on 2026-12-16 (see D2 in
../rq2-prereg-20261213/DEVIATIONS.md). Made before any early-extension job was submitted or any of its clusters fetched,
apart from the earlier 3-cluster smoke test.

sha256 before: abfe2787bd32672f29a359b998d1572f4c9785466303112265d9ee3c8039e34b (still listed in FROZEN.sha256, which is not edited)
sha256 after:  e75098fa08056c25732890232cc89a3f62610ec8d5897b55317644d70530abad (listed in CODE_EARLY.sha256 on HPC, 11 of 11 OK)
Old copies on HPC: early_fetch.sbatch.bak_par10_20261216, CODE_EARLY.sha256.bak_par10_20261216.

Effect on results: none intended. Same plan, source, QC and analysis; only the fetch speed changes.

## E2 (2026-12-17, 00:28 +07): CPUs and clusters per worker

Change. jobs/early/early_fetch.sbatch only: --cpus-per-task from 8 to 4, default PAR from 4 to 6 (18 clusters at once over three workers).
Reason: the fetch waits on the network and hardly uses CPU; with 4 CPUs two workers fit beside the 16-CPU RQ2 post step.
Made before any early-extension job was submitted. Effect on results: none intended.
sha256 before: e75098fa08056c25732890232cc89a3f62610ec8d5897b55317644d70530abad
sha256 after:  4de9336df260f455e81afd51724e0f648d711e0cd4599e2f56a81a374c7106d2

## E3 (2026-12-17, 00:34 +07): path of one hash check

Change. jobs/early/early_post.sbatch, one line: the check of the M5 code copy is now run from the directory its paths refer to. In the old form
the check could not find the files and the job would have stopped at once. No analysis step, rule, threshold or order changed. The same line is fixed in
jobs/m5v21_after_rq2c.sbatch (sha256 e8b9d06d00fa687c04bb26f655cff330247a80d7620bcd67f7c3009ca50eb4f5 to 7c5905b3602c962b56acb971f85889ab6658d36668718c57439f4bbecc92594b).
sha256 before: 993517b2d9e8af215c688751be21de334dd984d74e0d1dfe24c92524179946c8
sha256 after:  92626b8ef89bb23444c942234565ba8297c83323f54ff3600860339e624d2966

## Note (2026-12-17): analysis jobs

jobs/early/early_analysis.sbatch (RQ1 outside checks, RQ3) and jobs/early/early_m5.sbatch (M5 v2.1, new clusters alone and pooled) were written before
any early cluster was fetched. They call the existing scripts unchanged. Run on the 546 exploratory clusters, early_analysis reproduced the
saved rebuild, timing, limits, replay, real-limit, many-copies and victim-limit files with no numerical difference (run time aside).

## Note (2026-12-17, about 02:35 +07): missing step in the two M5 jobs

Found by a test on the 546 exploratory clusters. m5v2_dual_train.py reads seq/static_f.parquet (the window features of the windows in the set
tables). On 2026-12-14 that file had been made with a command typed by hand, and neither M5 job made it, so both would have stopped at training.
The command is now fingerprint/m5v2_static_f.py (sha256 e2ba9260fd33132b41f6eee1291f70f95cd980763c1e7f91112bb38b3b169a66). Run on the
exploratory build, it gives a table equal to the 2026-12-14 file (16,678 rows, 34 features). It is called after m5v2_seq_extract.py in:
- jobs/m5v21_after_rq2c.sbatch, sha256 7c5905b3602c962b56acb971f85889ab6658d36668718c57439f4bbecc92594b to ebf9a02fa9a4cc015baf8ecb02d8423671cbd10165ad1cbbc4924cfb0c4579a2
- jobs/early/early_m5.sbatch, sha256 0afa5f5d08ad609027002c0184d644d9c5d66c6dcd4aaec13e175138417b71da to 0610da6033306ebc1722d0809f3da2be791c78bcd53ffffdd86965cd11c30e1f
CODE_COPY.sha256 and CODE_ANALYSIS.sha256 on HPC updated. No model, feature, set, rule or band changed. No new data had been read.

## E4 (2026-12-18, 23:18 +07): two clusters with zero-fee blocks in QC; post steps continued without editing frozen scripts

What happened. All 2,000 early-extension clusters completed fetch (`rc=0: 2000`, 0 missing). Job 468931 (`early_post.sbatch`,
TimeLimit lowered to `02:00:00` via `scontrol update` with user approval) ran `check_early_fetch.py` and exited 1 after 25 s:
`1,998 / 2,000` clusters passed all checks; 2 clusters (`0.1%`, below the 0.5% / 10-cluster cap in `EARLY_SAMPLE_PLAN.md`)
failed solely on the `leaders` count check:
- `early-e869-b1214` (`r-78d4a0a16b974268`): `leaders 51/55` — slots `375485740–375485743` have `fee_rewards: 0`, `leader: None`.
- `early-e908-b6507` (`r-6032c0813bf1129f`): `leaders 61/64` — slots `392672453–392672455` have `fee_rewards: 0`, `leader: None`.
Both clusters passed every block-count, slot-count, fetch-error, duplicate-signature, Parquet row-count, and SHA-256 check;
the 7 blocks genuinely have zero on-chain `Fee` rewards rather than missing data.

Decision (with user approval before any early-sample outcome was read). Keep all 2,000 clusters (no cluster dropped or replaced),
leave frozen `early_post.sbatch`, `check_early_fetch.py`, and `CODE_EARLY.sha256` untouched, and run a separate continuation
script `/datastore/dungtrt/solanamev_early/early_post_after_qc.sbatch` (sha256
`dea23220357fc9b76a1ca36b5bccc32997241619fdc94db70b70f3137515648e`, submitted once with `-p normal` as job **469032**) that
re-verifies `CODE_EARLY.sha256` and `CODE_COPY.sha256`, checks `qc_report.json` from job 468931, and executes the remaining
four steps of `early_post.sbatch` unchanged (`cache_tierb_events_v2.py`, `evaluate_strict_rule.py` `--reps 5`,
`strict_controls_by_epoch.py` `--reps 5`, and writing `post_outputs.sha256`).

## Note (2026-12-19, 00:08 +07): post completed, bands passed, analysis and M5 jobs submitted once

- Job 469032 (`solmev_epost2`) completed with `rc=0` in `00:16:32`, writing `post_outputs.sha256` and `bands/bands.json`
  (`sha256 593236d223d4b21d31ceca084b222f071fb9e7aa30f89d46313565548f404352`, 2,000 ranges: 1,001 dev / 999 holdout,
  13,077,015 swaps).
- `bands/bands.json` read first: **both bands pass** (`pass_bands = ["0-779", "780-919"]`):
  - `0-779` (436 ranges, 2,722,376 swaps): 820 observed vs label mean 57.0 / order mean 81.2 (ratio `10.10x`, PASS).
  - `780-919` (1,564 ranges, 10,354,639 swaps): 544 observed vs label mean 39.0 / order mean 108.0 (ratio `5.04x`, PASS).
- With user approval, the three frozen analysis jobs were submitted **once** each on `-p normal` (CPU, unchanged frozen scripts):
  - **469187**: `early_analysis.sbatch` (RQ1 Jito/victim checks + RQ3 replay).
  - **469188**: `early_m5.sbatch` with `MODE=new`.
  - **469189**: `early_m5.sbatch` with `MODE=pooled`.

## E5 (2026-12-19, 00:30 +07): one-line None-safe venue sort fix in `replay/m6_reconstruct_strict.py`

What happened. Job 469187 (`early_analysis.sbatch`) completed `prepare` (`2,000` passing clusters, `31,950` turns, `0` conflicting)
and wrote `rebuilt.jsonl` (`3,382,149 B`), then exited 1 at line 88 of `replay/m6_reconstruct_strict.py` while building
`summary.json`: `for v in sorted({r["venue"] for r in rows}):` raised `TypeError: '<' not supported between instances of 'str' and 'NoneType'`
because at least one case in the 2,000 early clusters has `venue=None`. No analysis outcome was read.

Change (with user approval). One-line summary-sort fix in `replay/m6_reconstruct_strict.py` line 88 only:
`sorted({r["venue"] for r in rows}, key=lambda x: (x is None, str(x)))`. No rule, threshold, or reconstruction math changed.
- `sha256` before: `b272382cb3894e73bc2d274bb94a0ef1e374c7d2365675d35676b9d0f418bc57` (backup `.bak_20261219` kept on HPC).
- `sha256` after:  `dee45c9af5681aac4c7d20e557d7fb8907a2d898f37aaa1254d9e1d20f91caaf` (`CODE_ANALYSIS.sha256` updated, 19/19 OK; backup `.bak_20261219` kept on HPC).
- Resubmitted `early_analysis.sbatch` once with `-p normal --time=03:00:00` as job **469223**.
- Also lowered `TimeLimit` of pending M5 jobs **469188** (`MODE=new`) and **469189** (`MODE=pooled`) from `2-00:00:00` to `12:00:00` via `scontrol update` to improve backfill eligibility.

## Note (2026-12-19, 09:58 +07): `m5_new` (469188) completed & archived; `early_analysis` resubmitted after 3h timeout

- **469188 (`early_m5 MODE=new`):** Completed with `rc=0` in `09:06:03`. Copied `out/`, `SHA256SUMS` (11/11 verified OK), and
  Slurm logs to `validation/evidence/early-sample-20261215/m5_new_469188/`.
- **469223 (`early_analysis`):** Hit the 3h `TimeLimit` (`TIMEOUT` at `03:30:57`) during `fetch_transactions_rpc.py`
  (`6,095` signatures); `prepare`, `rebuild` (1,296 cases), `timing`, and `sigs.txt` are already checkpointed on disk.
  With user approval, resubmitted `early_analysis.sbatch` unchanged once with `-p normal --time=12:00:00` as job **469857**.
- **469189 (`early_m5 MODE=pooled`):** Still `RUNNING` (`09:28:34 / 12:00:00`) on final fold 4 of `dualB_hard`.

## Note (2026-12-19, 13:59 +07): `m5_pooled` (469189) completed & archived

- **469189 (`early_m5 MODE=pooled`):** Completed with `rc=0` in `10:20:33` (ended `10:51:03`). Copied `out/`, `SHA256SUMS`
  (11/11 verified OK), and Slurm logs to `validation/evidence/early-sample-20261215/m5_pooled_469189/` (`2,314` clusters,
  `8.83M` windows, `2,996` sets, `330` attacker wallets).

## Note (2026-12-19, 17:49 +07): `early_analysis` (469857) completed & archived

- **469857 (`early_analysis.sbatch`):** Completed with `rc=0` in `05:52:12` (ended `17:22:18`). All 9 files in
  `analysis/SHA256SUMS` plus `post_meta/{bands.json,post_outputs.sha256,qc_report.json,analysis_469857.{out,err}}` copied to
  `validation/evidence/early-sample-20261215/analysis_469857/` and verified (`SHA256SUMS` 9/9 OK; `qc_report.json` & `bands.json`
  match `post_outputs.sha256`).
- Note on `victim_slack_check.py`: exited 1 (`ZeroDivisionError` on the empty `920–1100` band loop inside the `741–919` early
  sample); handled by `|| echo` in `early_analysis.sbatch` without affecting any other step (`jito.json`, `limits.json`,
  `replay_r0_r4.json`, `real_limits.json`, `spam_attacker.json` all completed with `rc=0`).
