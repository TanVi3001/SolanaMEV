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

## D3 (2026-12-17, 00:27 +07): six clusters at once per worker in the running re-run

What happened. From 22:30 on 2026-12-16 every unit of the re-run succeeded with 4 clusters per worker and no HTTP 429 was logged in the last hour checked.
Change. jobs/rq2c_extra_worker.sh (new) adds two units at once inside each of the running jobs 436668-436670 (18 in total instead of 12), with
the command, settings and attempt limit of rq2_confirm_fetch.sbatch. It stops by itself if 4 of the last 20 units failed. rq2_confirm_fetch.sbatch is unchanged.
sha256: cddbd898a3345e20d8f62dcd04112a7fff10f6a3e3f9599d15ecc46fa198e504
Effect on results. None intended: only the fetch speed changes. The decision used fetch status alone; no outcome was read.

## D4 (2026-12-17, 06:31 +07): fetch paused, storage quota reached

What happened. From about 05:00 the shared HPC account could no longer write to /datastore ("Disk quota exceeded"), and clusters in progress failed.
The extra workers stopped by themselves at 05:00 to 05:05 (5 of the last 20 units failed). The three batch workers went on failing until the pause.
Action. At 06:31 the 303 units not yet claimed were given placeholder claims so that no worker would start them, and the follow-up job 436671 was
held. The workers then ended. No data was deleted.
State at the pause. 9,382 of 10,000 clusters are done; all 9,382 open from both compute nodes (parquet metadata and leader file). 618 are pending:
239 with 1 or 2 recorded attempts from before the outage, 1 with a failed second attempt after it began, 248 with a second attempt that began after
about 04:30 and whose end could not be recorded, 30 still marked running from an earlier first attempt, 100 with no recorded attempt.
No cluster has three recorded attempts, so none has been dropped.
Open point. Attempts lost to the quota say nothing about the source data. How they count toward the three-attempt limit has to be settled and
written here before any cluster is dropped.
Effect on results: none so far; no confirmatory outcome has been read.

## D5 (2026-12-17, 08:12 to 08:17 +07): temporary folders deleted, fetch resumed with a stop guard

Action. With the user's approval the 1,788 folders of failed fetch attempts under data/derived/j1_ranges/.staging (about 7.3 GB, partial output that no step
reads) were deleted for good. Names and dates are kept on HPC in /home/dungtrt/rq2c_staging_deleted_20261217.txt. About 7.2 GB could then be written.
Round 3 started at 08:16 with the 618 pending clusters.
Change. jobs/rq2_confirm_fetch.sbatch only (not in CODE.sha256): default PAR from 4 to 6 (18 clusters at once, as in D3), and before each claim the
job stops taking units if 300 MB cannot be written or if 8 of its last 20 units failed. The extra worker of D3 is not used in this round.
sha256 before: cca7dd9ca72480ddeff17581c01440e8f6b2d4d20297cafa70a81c3ca6e26509
sha256 after:  c4b9af3a064161306f55bf0b2d39de2d4bf9c41bb7f088dbd06bd46d1f18d9e1
Effect on results: none intended. Same plan, source, QC and attempt limit; no confirmatory outcome has been read.

Note (2026-12-17, 08:3x +07). The post step needs about 8 GB (estimate from the 546 exploratory clusters) and the early sample about 23 GB, more than the quota
leaves. To keep them from starting on a full disk, the marker file post_submitted was set by hand (the post step has NOT been submitted) and the
early-sample gate job 445602 was held. Both are to be started by hand when space allows. No step, setting or order of analysis changed.

Note (2026-12-17, 10:34 +07). By 10:22 round 3 had 324 ended attempts: 315 clusters done, 9 failed.
Quota errors, 6 clusters: 7344, 8418, 8746, 8939 (failed before the attempt was counted; 2 attempts recorded) and 9637, 9643 (3 recorded). These came although
the 300 MB write check passed, so the free space still drops to zero at times; the cause is not known.
Source errors, 3 clusters: 8431, 8477, 9531 (3 recorded attempts). The last attempt ended "partial": the archive returned RPC error -32603 for 2, 2 and 1 of the
64 slots. Their second attempts ran during the outage of D4 (folders dated 05:34 to 06:00).
Five clusters therefore have no attempt left in the fetch code. None has been dropped: the open point of D4 is not settled.

## D6 (2026-12-17, 12:4x +07): fetch finished; five clusters were completed on a fourth attempt

State. Round 4 (jobs 447829 to 447831, 12:08 to 12:15) fetched the 10 clusters still pending; round 5 (job 447832) found 0 pending. All 10,000
unit checkpoints have status "done"; none is "failed". Nothing was dropped. The post step has not been submitted (marker of the 08:3x note).
Deviation. The fetch code limits attempts per range but not per unit, so a unit marked "failed" after 3 attempts was run again when its claim was
cleared. Five clusters were completed on attempt 4: 8431, 8477 (stratum rq2c-post-e1061), 9531 (rq2c-post-e1077), 9637, 9643 (rq2c-post-e1079).
Each of the five had at least one attempt during the quota outage: attempt 2 of 8431, 8477, 9531 (staging folders dated 05:34 to 06:00) and attempts
2 and 3 of 9637, 9643 (06:14 to 06:16; attempt 3 ended "Disk quota exceeded" in 4 to 5 s). Their other failed attempts ended "partial" (archive
RPC error -32603 for 1 or 2 of 64 slots). If attempts lost to the quota do not count, each has at most 3 counted attempts and is kept; if every
attempt counts, the five are dropped. Which reading applies is to be decided before the post step runs. No confirmatory outcome has been read.

Note (2026-12-17, 15:4x +07). Space: with the user's approval, /datastore/dungtrt/solanamev_tier_a (1,492 files, 39,445,467,735 bytes; exploratory
data of 12 to 13 December, read by no confirmatory step) was copied to a Google Drive backup (rclone check: 1,492 matching, 0 differences) and then
deleted on HPC; the file list is in /home/dungtrt/backup_logs/tiera_filelist_deleted_20261217.txt. At least 12 GB could then be written.
The post step was submitted once by hand as job 449610 (post_submitted updated). The QOS mig2-35 now caps a job at 8 CPUs, so the pending job was
moved to QOS mig3-71 (16 CPUs, 64 GB as requested); jobs/rq2_confirm_post.sbatch is unchanged. The fourth-attempt question of D6 is still open;
the confirmatory analysis will not be run before it is settled.

## D7 (2026-12-17, 16:2x +07): decision on attempts lost to the quota

Decision (by the user, before any confirmatory outcome was read). An attempt that failed because the account's storage quota was full (outage of D4,
or "Disk quota exceeded" in the unit log) says nothing about the source data and does not count toward the three-attempt limit of the plan. All
other failed attempts count. Under this rule the five clusters of D6 (8431, 8477, 9531, 9637, 9643) have at most three counted attempts and are
kept. No cluster is dropped: 10,000 of 10,000 clusters enter the post step, 0 dropped in every stratum.

Note (2026-12-17, 16:3x +07). The single analysis is run by a job, not by hand: jobs/rq2_confirm_analysis_once.sbatch (sha256 3d08b1dc...3c42), job
450026, dependency afterok on the post job 449610. It stops if the result file or its lock folder exists, if post_outputs.sha256 or CODE.sha256 do not
verify (CODE.sha256 checked on HPC at 16:2x: 8 of 8 OK), then runs causal/rq2_confirm_analysis.py once with --pool panel_596.csv --draws 999 and
records input and output hashes in /datastore/dungtrt/solanamev_rq2c/confirm_analysis. Pooled sensitivity (c): the exploratory panel of 546 + 50
clusters (panel_596.csv, built 13 December with the same build_strict_turn_panel.py, hash a1bbfca2...) was restored from the Drive backup to
/datastore/dungtrt/solanamev_rq2_exploratory. Exploratory turns take their BAM status from the confirmatory snapshot, as the plan fixes one snapshot.
Fee and launch extraction for the two secondary plans (job 450027) waits for the analysis job to finish; it computes no estimate.

Note (2026-12-17, 16:28 to 16:33 +07). Jobs 450026 and 450139 ran the checks (post outputs and CODE.sha256 OK) and then stopped at line 8 of
rq2_confirm_analysis.py, "import numpy", because the solmev-py312 environment has no numpy. No data was read and no estimate was computed; their
folders are kept as confirm_analysis_failed_import_450026 and confirm_analysis_failed_import_450139. 450139 was a resubmission of the unchanged job
after a failed edit. The job now uses /datastore/dungtrt/zkfl-guard/venv/bin/python (Python 3.12.13, numpy 2.5.5); sha256 of the job file
655a6b9c46bf80b742ad90027d9361bc54d25fdc9f04c4363abfc5c228362da5. The single analysis run is job 450151 (started 16:31); fee extraction is 450152.

Record (2026-12-17, 16:49 +07). The single analysis run, job 450151, finished with rc=0 in 17 min 45 s. Copies of its outputs are in
confirm_run_450151/ (rq2_confirm_result.json sha256 2bb10c8ebb8757434e4dc3fadf18e6643cc59dbc38c3f0cfc173ec3f89904d7c, same as outputs.sha256 on HPC).
verdict_by_plan: "bound: BAM did not reduce the rate by more than 36%". No further run of the primary analysis will be made.

Note 2026-12-17 18:4x. Fee and launch extraction (job 450152) finished: 10,000 of 10,000 clusters, 8 turn files (119,811 rows without headers), 10,000 launch files.
BAM_SECONDARY_PLAN run once by job 451408 (`secondary_code/bam_secondary_once.sbatch`, sha256 a10e4a65...; stops if the result file exists;
frozen hashes of rq2_bam_secondary.py and the plan checked OK; epochs from 940, 999 placebo draws; turn files joined with one header).
The tip outcome in that plan has no code in rq2_bam_secondary.py and is not run. SLOT_TIME_FEE_LAUNCH_PLAN has no frozen analysis script:
boundary_fee_launch_analysis.py is the Tier A boundary design and slot_time_precision.py only computes expected errors. Not run yet.

Note 2026-12-17 19:0x. Slot-time script written on the user's instruction, before any fee or launch outcome of the sample was read:
causal/slot_time_fee_launch_analysis.py, sha256 4e3f890dd11d2b26c7d7b1293bc997631874ae8fbed96200540b4f4d27ed52a4 (tested only on synthetic data). Choices the plan leaves open: unit = cluster,
fees from the turn files (interior slots), priority share 1 - 5000 ok / fee sum, slot time measured per cluster, hour and weekday from the
cluster's median block time (UTC), CR1 epoch-clustered errors with t(epochs - 1), Holm separately for the step and for Alpenglow, placebo
steps fitted on epochs 964-1019 (starts 965-986). An Alpenglow placebo (single indicator, epochs 966-1018) is added as descriptive only.
Run once by a job that stops if the result exists.

Note 2026-12-17 20:0x. rq2c backed up to the temporary Drive (job 450403): 9 tar parts, 117,821,675,520 bytes, md5 9/9 equal to the md5 of
the streams, all 181,769 listed files inside the tars. Parallel uploads had made 4 folders with the same name; merged with rclone dedupe
(skip mode, folders only), then checked. confirm_analysis* folders copied separately to solanamev_rq2c_analysis. Nothing deleted on HPC.
Note 2026-12-17 20:1x. On the user's instruction, solanamev_rq2c/data (161,701 files, 101 GB, all in the verified Drive tars; list in
~/backup_logs/rq2c_data_filelist_deleted_20261217.txt) is deleted by job 452401 on a compute node (login node gives stale handles).
Kept on HPC: panel, BAM map, events, strict, hashes, analysis folders. M5 (m5v21_after_rq2c) reads events and strict only.

Note 2026-12-17 20:2x. Slot-time analysis ran once (job 451469, 28 s, rc=0; evidence in slot_time_run_451469/). 8,000 clusters in epochs
964-1084; 3,720 launches dropped for less than 1 s left. BAM secondary job 451408 stopped at `from rq2_confirm_analysis import load_bam`
(module not on the path) before reading any data; folder kept as bam_secondary_failed_import_451408. Job fixed (PYTHONPATH to the repo's
causal/, whose rq2_confirm_analysis.py matches CODE.sha256; partition normal, 3 h), sha256 f01734cd..., resubmitted once as 452502.
Earlier jobs 451408, 451469 and 452401 had landed in the default partition defq and waited there; moved to normal.

Note 2026-12-17 21:3x. BAM secondary ran once (job 452502, 6 min, rc=0; evidence in bam_secondary_run_452502/, result sha256 6d98bd2d...).
The script reports estimate, se, normal 95% interval, placebo central 95% and the Wald statistic of the two leads, but no p values.
p (normal, from estimate/se), Holm over the three outcomes and the lead p (chi-square, 2 df) were computed from those numbers to apply
the plan's rule: log10_fee +0.0051 [-0.0007, 0.0109], Holm 0.174, lead p 0.021; failed_share -0.0112 [-0.0192, -0.0033], Holm 0.017,
inside placebo [-0.0120, -0.0051], lead p 0.70; launch_s0 -0.0025 [-0.0236, 0.0186], Holm 0.82, lead p 0.25. No outcome meets the rule;
all reported as bounds; the lead test fails for log10_fee, so the word causal is not used for it. The tip outcome has no code and is not run.
rq2c/data deleted (job 452401, rc=0, 20:31); gate 445602 released and ran; M5 main job 452645 and early jobs 452717-452721 submitted.
Note 2026-12-17 21:5x. The gate resubmitted the fee extraction (452717). Extraction was already complete and rq2c/data deleted, so a rerun would only empty rq2c.lst; cancelled (own job), list backed up as rq2c.lst.bak_20261217.

Note 2026-12-17 23:0x (M5, not RQ2). On the user's instruction to train on GPU: M5 job 452645 (CPU only, 15 min, still in the bands step,
no output written) cancelled; split into m5v21_cpu.sbatch (bands, build, seq, importance, hardneg, botneg; job 454258) and
m5v21_gpu.sbatch (dual_train std and hard with M5_DEVICE=cuda on a MIG 1g.18gb slice, values, SHA256SUMS; job 454259, afterok).
Same code (CODE_COPY.sha256 checked in both), same steps and arguments; only the device for training changes. Early fetch jobs set to start
after the GPU job starts.
Note 2026-12-17 23:3x (M5). Timing benchmark job 454346 (m5_gpu_bench.sbatch, sha256 1792b877...): protocol B of m5v2_dual_train.py (same code, CODE_COPY checked) on the 14/12 input m5v2/seq_v1 on MIG 1g.18gb, 4 CPU, output in m5v21/gpu_bench_seqv1. For time and agreement with the 14/12 CPU run only; not a new result.

## 2026-12-18 07:5x (+07) — M5 v2.1 band step on rq2c events: no band passes
- Job 454258 (m5v21_cpu) COMPLETED 18:44 min. strict_controls_by_epoch.py (sha e6f204cf…) on 10,000 rq2c files, reps 5.
  Criterion unchanged: main class observed >= 10 and > 5.0 x max(label mean, order mean).
  same_slot_adjacent observed / label mean / order mean: 940-963 111/11.2/145.6; 964-999 132/29.6/201.0; 1000-1039 279/18.2/177.0; 1040-1084 234/11.2/123.4. pass_bands = [].
- As written in the frozen job, M5 stays on the exploratory clusters (x546 bands 0-779, 780-919). Job 454259 (GPU training) exited 0 without training ("cpu part did not build"). No rule, band or threshold changed; no rerun.
- Note: on all four confirmatory bands the observed count is below the order-shuffle control mean.

## 2026-12-18 (+07) — Post-freeze finding: validity of the outcome measure on the confirmatory epochs
- ANALYSIS_PLAN.md defines Y as the count of frozen strict-rule cases (`m3_09`, `same_slot_adjacent`) and does not test
  the rule against controls on the confirmatory data. Its "Known limits" do not mention measurement validity.
- The M5 v2.1 band step (job 454258, entry above) ran this test on the same 10,000 rq2c clusters. In both bands used by
  RQ2 the observed count is below the order-shuffle control mean: 940-963 111 vs 145.6; 964-999 132 vs 201.0
  (label control means 11.2 and 29.6). The later bands also fail (1000-1039 279 vs 177.0; 1040-1084 234 vs 123.4,
  below the 5x criterion).
- Consequence for reporting, not for the analysis: the primary result is unchanged and not rerun
  (-8.5% [-36.1%, +31.0%], p = 0.626). The bound is stated as a bound on the strict-rule case rate, not on the
  sandwich rate: "BAM did not reduce the strict-rule case rate by more than 36% (95%)". The power inputs (8 cases in
  2,124 turns) are counts of the same unvalidated measure.
- The band test belongs to the M5 plan, not to this plan. Using it to qualify RQ2 is a post-freeze judgement and is
  reported as such.


## 2026-12-28–2026-12-29 (+07) — Round 2 (`v2.2.0-tdsc` → `v2.3.1-tdsc`) disclosure & post-review v3 verification scripts
- **Omitted secondary bundle-share / tip outcome:** As noted in the 2026-12-17 entry above, the Jito tip / bundle-share secondary outcome mentioned in `BAM_SECONDARY_PLAN` was never implemented in the frozen `rq2_bam_secondary.py` (Old Faithful CAR archives do not contain off-ledger Jito bundle metadata) and was therefore omitted from the confirmatory run. This omission is now explicitly disclosed in Appendix B and Section VII-B.
- **Planned epoch-only sensitivity (`+0.35%`):** Reported explicitly alongside the primary FE Poisson bound (`-8.54%`) in `scripts/reproduce_tables.py` and Section VI-C.
- **Post-review v3 verification scripts (all 34 pre-frozen `CODE.sha256` scripts untouched):**
  - `research/solana/replay/m6_replay_v3.py`, `replay/m6_replay_v3_joint_audit.py`, & `replay/m6_replay_v3_grid_cu_audit.py` (parity-fixed out-of-sample replay, common-sample loss, execution transitions, slot-clustered CIs, paired attacker-bootstrap CIs, R3 alignment, terminal-price drift, earlier-case hindsight, dataset/CLMM residual/router-limit audits, joint multi-case `(pool, slot)` replay across all 56 overlapping pairs, dense 101-point `[0, 16]` scale-grid check, and Solana 12M-CU hot-vault write-lock & copy-cap audit).
  - `research/solana/jobs/hpc_v3/hpc_v3_rq1.py`, `hpc_v3_rq1_patch.py`, and `research/solana/validation/rq1_tier_a_p09_p10_audit.py` (Lemma 1 boundary truncation, complete unbroken 39-range Tier A multi-thousand-slot vs. 64-slot slicing across 4 grid shifts, full 8-bin mod-64 uniformity & shifted 64-slot grid audit, distinct-pool <=4-tx Jito controls, real slot t+1 continuation).
  - `research/solana/jobs/hpc_v3/hpc_v3_rq2.py`, `research/solana/causal/rq2_rr_full_horizon_v3.py`, `research/solana/causal/rq2_sun_abraham_reg_v3.py`, & `research/solana/causal/rq2_simd_multisig_4steps_v3.py` (BAM disconnect audit, per-scheduled-turn FE Poisson, joint-cov Rambachan-Roth FLCI on both `[0, 23]` and full `[0, 125]` CS-DiD swap-weighted horizon, saturated cohort-by-relative-time Sun-Abraham IW regression + compositional-mix audit, SIMD HAC/calendar-time/local-window robustness, and 14-epoch / 3,605-block multi-signature audit across all four SIMD-0525 transitions and Alpenglow on all-nonvote, `compact_dex_mode`, and DEX+LP registry populations).
  - `research/solana/jobs/hpc_v3/hpc_v3_rq4.py`, `hpc_v3_rq4_bot.py`, & `research/solana/fingerprint/rq4_otherbot_leakfree_v3.py` (tie-fixed weighted AP, Holm multiplicity, fold reuse, wallet-weighted chance, in-fold z-score scaling, 2x2 learner-by-feature cross, proposed models on `highfee`, and feature-separation audit + leak-free masked proposed models on `otherbot`).
  - `scripts/reproduce_tables.py` (direct one-command reproduction of Tables VI–XI from locked JSON inputs).
