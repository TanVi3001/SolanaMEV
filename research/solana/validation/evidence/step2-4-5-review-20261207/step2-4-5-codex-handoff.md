# SolanaMEV Step 2 / 4 / 5 — Audit & Handoff

**Generated:** 2026-12-07  **Source evidence commit:** `b17a918`  **Status:** PARTIAL / BLOCKED

## Executive result

Step 2 solo-rater summaries were independently recalculated from the existing 1,000/100 label files. Step 4 code now has an hourly controlled dose-response path, within-epoch flow-balance calculation, and fail-closed covariance audit; current project artifacts lack the necessary hourly panel, token/pool mix, and covariance, so those estimands remain unmeasured. Step 5 R2 was corrected and tested on synthetic fixtures, but no real replay ran because the available sample has no verified pre-slot vault-state witness and R0 has not passed.

No CAR/RPC/HPC/data collection ran. `values.tex` was read-only and its required SHA-256 is preserved. Existing raw/Parquet data were inventory-checked only; no files were changed.

## Step 2 — Detection and solo-rater evidence

| Metric | Verified result | Independent check / scope |
| --- | --- | --- |
| Pass 1 labels | 1000 | 1,000 unique IDs; source file hash listed below |
| Blind retest | 100 | 100 unique IDs, subset of Pass 1; same annotator |
| Three-class κ | 0.804118 → 0.80 | Intra-rater only; not inter-rater reliability |
| Weighted precision | 73.2938% → 73.3% | Recomputed from 769 definitive labels |
| Weighted recall | 100.0000% → 100.0% | Zero sampled FN; does not prove population recall |

| Paper key | Status | Value | Reason / scope |
| --- | --- | --- | --- |
| e0_kappa | PROVISIONAL_SOLO | 0.80 | 100-item blind same-rater retest; intra-rater only, not two-reviewer agreement. |
| e1_heim_loss | UNMEASURED | — | No comparable baseline loss estimate. |
| e1_heim_n | UNMEASURED | — | No separately implemented and deduplicated Heimbach baseline output is present; H3/cross-slot heuristic counts are not equivalent to its benchmark count. |
| e1_heim_p | UNMEASURED | — | Separate Heimbach baseline precision is not available. |
| e1_heim_r | UNMEASURED | — | Separate Heimbach baseline recall is not available. |
| e1_hhi_op | UNMEASURED | — | The available linked-entity clusters are heuristic and do not establish real operator identity; the paper claim is operator concentration. |
| e1_imc_loss | UNMEASURED | — | No independently validated victim-loss prices/amounts for the benchmark comparison. |
| e1_imc_n | UNMEASURED | — | The bounded 4-bundle reconciliation is not the full benchmark sample/Table 3 population. |
| e1_imc_p | UNMEASURED | — | No labeled negative/positive denominator supports benchmark precision. |
| e1_imc_r | UNMEASURED | — | 100% is conditional recovery of 4 confirmed len-3 reference bundles in a narrow Tier-B 2025 query scope; it is not population recall. |
| e1_leader_top | UNMEASURED | — | Leader heat rates are per-10k-swap outcomes for a 12-leader panel, not a network-wide sandwich share; BAM values are unknown (-1). |
| e1_ours_loss | UNMEASURED | — | No complete token-denominated victim loss joined to a sourced USD price feed. |
| e1_ours_n | UNMEASURED | — | Final W=8+graph detector run and deduplicated output case count are not available; W=4 candidate-pool counts are not a substitute. |
| e1_ours_p | PROVISIONAL_SOLO | 73.3% | Recomputed 73.2938%; 769 definitive labels; solo Pass 1. |
| e1_ours_r | PROVISIONAL_SOLO | 100.0% | Recomputed from the same weighted Pass-1 frame; zero sampled FN is not population recall proof. |
| e1_outside_bundle | UNMEASURED | — | All M3-06 bundle membership rows are unknown in both current summary scopes; there is no valid known-membership denominator. |
| e1_share_cross | UNMEASURED | — | Only partial sampled-range heuristic pattern shares are measured; they are not validated labels and are not full-study estimates. |
| e1_share_evasive | UNMEASURED | — | Only partial sampled-range heuristic pattern shares are measured; they are not validated labels and are not full-study estimates. |
| e1_share_same | UNMEASURED | — | Only partial sampled-range heuristic pattern shares are measured; they are not validated labels and are not full-study estimates. |
| e1_snipe_first | UNMEASURED | — | No launchpad first-slot sniper detector output; zeroes in M4 dose CSV are not an observed launchpad study. |
| e1_top5_op | UNMEASURED | — | Current Top-5 shares are candidate-case shares, not shares of victim losses; operator linkage and loss valuation are unverified. |
| e1_union_loss | UNMEASURED | — | No validated USD loss estimates for a final union output. |
| e1_union_n | UNMEASURED | — | No aligned, deduplicated final union casebook or full-scope output. |
| e1_union_p | UNMEASURED | — | No independent/adjudicated validation frame for the final detector union. |
| e1_union_r | UNMEASURED | — | No full-scope negative sampling with independent/adjudicated labels for the final detector union. |

Reporting note for Lead: change Section 6 from “Two annotators labeled…” to a single-rater blind test–retest statement; call κ intra-rater. Keep `e1_ours_p/r` provisional and identify the W=4 single-rater sample frame. Do not present these as final W=8+graph detector population metrics.

## Step 4 — Causal evidence

| Paper key | Status | Value | Audit result / blocker |
| --- | --- | --- | --- |
| e2_alpen_ci | UNMEASURED | — | UNMEASURED: only the rel=-1 reference row exists in event_alpenglow.csv |
| e2_alpen_est | UNMEASURED | — | UNMEASURED: only the rel=-1 reference row exists in event_alpenglow.csv |
| e2_balance | UNMEASURED | — | UNMEASURED: no same-epoch BAM/control token and pool mix. Existing swap-flow ATT is +1.1499 from 9.1106 (about +12.6%), so the prose claim of close balance is unsupported. |
| e2_bam_base | VERIFIED_SOURCE_VALUE | 135.6 | Source-reported pre-adoption baseline from job 302698; 10^4 swaps unit; study diagnostics still fail. |
| e2_bam_ci | VERIFIED_SOURCE_VALUE | 52.61 | Source-reported CI half-width; same caveat as the BAM ATT. |
| e2_bam_est | VERIFIED_SOURCE_VALUE | -23.98 | Source-reported post ATT; 95% CI [-74.75, 28.63]; not a validated causal finding. |
| e2_bam_mbar | UNMEASURED | — | UNMEASURED: no validator-cluster event-study covariance; exact Rambachan–Roth bound variant also must be specified. |
| e2_bam_placebo_ci | VERIFIED_SOURCE_VALUE | 553.8 | Source-reported placebo CI half-width; not close to zero evidence. |
| e2_bam_placebo_est | VERIFIED_SOURCE_VALUE | -342.6 | Source-reported placebo ATT, only 4 leaders; CI is very wide. |
| e2_bam_pretrend | VERIFIED_SOURCE_VALUE | 0.139 | Source-reported Bonferroni p; one of five pre-period CIs excludes zero and pretrend_pass=false. |
| e2_bam_share | VERIFIED_SOURCE_VALUE | 82.4 | Source-reported stake coverage; definition/source retained from job 302698. |
| e2_cross50_ci | UNMEASURED | — | UNMEASURED for paper coefficient: no hourly wall-clock panel/control input; existing aggregate CSV retained only |
| e2_cross50_est | UNMEASURED | — | UNMEASURED for paper coefficient: no hourly wall-clock panel/control input; existing aggregate CSV retained only |
| e2_same50_ci | UNMEASURED | — | UNMEASURED for paper coefficient: no hourly wall-clock panel/control input; existing aggregate CSV retained only |
| e2_same50_est | UNMEASURED | — | UNMEASURED for paper coefficient: no hourly wall-clock panel/control input; existing aggregate CSV retained only |
| e2_snipe50_ci | UNMEASURED | — | UNMEASURED: snipe outcome has no nonzero observations in the saved dose CSV. |
| e2_snipe50_est | UNMEASURED | — | UNMEASURED: saved dose CSV is all zero for launch-slot purchase; treat as absent outcome, not zero effect. |
| e2_tip50_ci | UNMEASURED | — | UNMEASURED: no supported tip-share estimate or interval. |
| e2_tip50_est | UNMEASURED | — | UNMEASURED: no tip-share outcome feature in the saved hourly panel; do not convert missing/all-zero to 0. |

BAM source job 302698: 546 clusters, 1965 panel rows; source job elapsed 3197.0 seconds (0.8881h BAM job only, not full causal-stage cost). The source pretrend reports p=0.138955, but `pretrend_pass=false` because 1 pre-period CI excludes zero. Placebo uses only 4 leaders.

`e2_balance` is not established: the existing retail-flow ATT is +1.1499 on a pre mean of 9.1106 (~+12.6%), and there is no within-epoch token/pool composition table. The new helper reports same-epoch retail density and token/pool total-variation distance only when all fields are supplied.

The new dose-response helper fits per-50ms OLS with hourly volume/volatility, UTC hour/day fixed effects, and validator-level Rademacher wild-cluster bootstrap. It is unit-tested with synthetic data. The saved dose CSV is epoch/regime aggregated, has no wall-clock-hour inputs, and its launch-slot-snipe outcomes are all zero; no real dose coefficient is admissible. The Alpenglow event CSV contains only the `rel=-1` reference row.

`e2_bam_mbar` remains unmeasured. `did_out/` contains a DID CSV and summary only; no cluster covariance matrix is present. Marginal CI endpoints cannot recover event-study covariance or a Rambachan–Roth sensitivity bound. The input audit helper fails closed and identifies missing covariance; it does not claim to compute an M-bar value.

## Step 5 — Counterfactual replay

| Rule | Prior Kaggle CSV: static/adaptive/latency/fail | Prior Tier-B CSV: static/adaptive/latency/fail | After audit |
| --- | --- | --- | --- |
| R0 observed | 0.0 / 0.0 / 0.0ms / 0.0% | 0.0 / 0.0 / 0.0ms / 0.0% | BLOCKED: no verified pre-slot pool state / R0 validation run |
| R1 perm100 | 50.89 / 33.08 / 0.0ms / 0.0% | 52.82 / 34.33 / 0.0ms / 0.0% | BLOCKED: R0 gate failed; no accepted replay input |
| R3 rep_weight_0.5 | 8.59 / 4.72 / 5.0ms / 0.0% | 30.87 / 16.98 / 5.0ms / 0.0% | UNMEASURED: penalty function, targeting threshold, and latency are unspecified |
| R2 w50 | 77.7 / 57.69 / 50.0ms / 0.0% | 59.55 / 44.22 / 50.0ms / 0.0% | MODEL UNIT-TESTED; REAL RESULT BLOCKED: R2 clearing/state code corrected; no R0-passing input |
| R2 w100 | 48.77 / 37.31 / 100.0ms / 0.0% | 52.0 / 39.78 / 100.0ms / 0.0% | MODEL UNIT-TESTED; REAL RESULT BLOCKED: R2 clearing/state code corrected; no R0-passing input |
| R2 w200 | 25.38 / 20.56 / 200.0ms / 0.0% | 45.1 / 36.53 / 200.0ms / 0.0% | MODEL UNIT-TESTED; REAL RESULT BLOCKED: R2 clearing/state code corrected; no R0-passing input |
| R2 w400 | 0.0 / 0.0 / 400.0ms / 0.0% | 41.28 / 37.15 / 400.0ms / 0.0% | MODEL UNIT-TESTED; REAL RESULT BLOCKED: R2 clearing/state code corrected; no R0-passing input |
| R4 k2 | 27.46 / 19.22 / 20.0ms / 0.0% | 23.91 / 16.74 / 20.0ms / 0.0% | UNMEASURED: proposer flow-share observations and merge/latency rule absent |
| R4 k4 | 41.14 / 30.86 / 40.0ms / 0.0% | 43.27 / 32.45 / 40.0ms / 0.0% | UNMEASURED: proposer flow-share observations and merge/latency rule absent |
| R4 k8 | 42.95 / 36.51 / 80.0ms / 0.0% | 37.21 / 31.63 / 80.0ms / 0.0% | UNMEASURED: proposer flow-share observations and merge/latency rule absent |

Prior CSVs conflict across scopes, use `latency_ms=w` rather than `w/2` for R2, show 0% failures throughout, and have no `e3_slots`. Prior code used an approximate half-flow R2 price without carrying pool state, fabricated adaptive multipliers, a scalar R3 penalty, and uniform random R4 routing with invented latency. Those CSVs are not mapped as real values.

Corrected R2 performs aggregate uniform-price clearing, updates the CPMM only for unmatched net flow, carries state across batches, applies min-out rejection, and reports mean batching latency `w/2`. Synthetic nested-window test reduction is monotone for its explicit fixture; this is a software test, not an empirical result. Static/adaptive estimates for R1–R4 remain blank unless supported by an actual method and data. R3 and R4 remain unspecified/unmeasured.

Input inventory: 166 local Parquet files (3721927342 bytes) and 3575 raw/checkpoint files (3385936668 bytes). The inspected schema has vault identifiers and swap deltas but no pre-slot reserve field or account-key column (`reserve_schema_fields=[]`). Python 3.11.9 has no local `pyarrow` module, so no Parquet scan was attempted. No validated M6 R0 pool-state dataset/manifest or R0 price-accuracy result is present. Real replay is blocked before the R0 gate; no replay frontier numbers or `e3_slots`/`cost_replay_h` are emitted.

A clean CSV schema template with blank outcome cells is stored as `replay_frontier.csv` in this evidence directory (SHA-256 `deea0281ff2041ebe569efd0b1926617c23f7be85e5c74d4c6b690c6be8d93cf`). Blank cells mean unmeasured; they are not zeroes.

## Dry-run mapper and coverage

| Coverage check | Result |
| --- | --- |
| Step-1 result JSONL | PASS: 8 rows, sidecar matches, SHA-256 ee85e9e4f3818cc3960ddd5463d2e3003708a581a4b5f5a5aa79095457ebb289 |
| Step-2 accepted JSONL | 3 rows: e0_kappa + provisional e1 precision/recall |
| Step-4 accepted JSONL | 7 BAM source-reported keys, diagnostic caveats retained |
| Step-5 accepted JSONL | 0 rows; no paper-ready replay value passed R0 |
| Dry-run coverage | 18/165 mapped from approved result JSONLs; 147 pending |
| Legacy previous mapper | 91/165 is superseded: it promoted old CSV outputs and is not an approved-result baseline |
| values.tex | unchanged SHA-256 `5b27501917481ae14635217a49809c82af859e1abeaf1deada56c7529413db55`; before=after: True |

The mapper now reads only explicit schema-checked JSONL files, rejects unknown/duplicate keys, and ignores legacy CSVs and M5 v9/v10 by default. `--write` exits with an error. The run report proposes values only and does not edit the paper file.

## Verification commands and results

Environment: system Python 3.11.9; focused pure-Python unit suites only. `TEMP`, `TMP`, and `PYTHONPYCACHEPREFIX` were pointed at `research/solana/data/tmp` on E:.

```powershell
$env:TEMP='E:\BlockChain\NCKH_BlockChain\research\solana\data\tmp'; $env:TMP=$env:TEMP
$env:PYTHONPYCACHEPREFIX='E:\BlockChain\NCKH_BlockChain\research\solana\data\tmp\pycache'
python -m py_compile research/solana/replay/m6_pool_math.py research/solana/replay/m6_replay_r0_r4.py research/solana/causal/m4_02_to_06_estimators.py research/solana/jobs/build_paper_values.py
python -m unittest discover -s research/solana/detection -p 'test_*.py' -v  # 25 PASS
python -m unittest discover -s research/solana/causal -p 'test_*.py' -v     # 9 PASS
python -m unittest discover -s research/solana/replay -p 'test_*.py' -v     # 8 PASS
python research/solana/validation/evidence/step2-4-5-review-20261207/build_handoff_evidence.py
```

Focused tests: 42/42 PASS. They include exact CPMM checks, FBA crossing/state and latency/monotonic fixture checks, static/adaptive bound enforcement, hourly OLS/FE/wild-cluster bootstrap synthetic check, all-zero snipe missingness, same-epoch mix balance, covariance fail-closed behavior, and mapper schema/duplicate rejection. No integration replay was claimed.

## Exact `CLAIM-DEPENDS` lines to revise when supported values exist

```text
01_intro.tex:12: CLAIM-DEPENDS: e1_ours_p e1_ours_r e1_outside_bundle
01_intro.tex:13: CLAIM-DEPENDS: fp_ours_ood fp_sandwatch_ood
06_eval.tex:7: CLAIM-DEPENDS: e0_dune e0_dense_gap e0_imc_repro
06_eval.tex:9: CLAIM-DEPENDS: cost_fp_cpu_h cost_fp_1g_h cost_fp_2g_h cost_total_days cost_total_days_gpu
06_eval.tex:38: CLAIM-DEPENDS: e1_imc_r e1_union_r e1_ours_p e1_share_same e1_share_cross e1_share_evasive e1_outside_bundle e1_top5_op e1_hhi_op e1_leader_top e1_snipe_first
06_eval.tex:58: CLAIM-DEPENDS: fp_ours_ood fp_sandwatch_ood fp_ours_unseen fp_heur_unseen
06_eval.tex:82: CLAIM-DEPENDS: e2_balance e2_bam_share e2_bam_est e2_bam_base e2_bam_pretrend e2_bam_mbar
06_eval.tex:91: CLAIM-DEPENDS: e2_same50_est e2_cross50_est e2_snipe50_est e2_tip50_est e2_alpen_est e2_alpen_ci
06_eval.tex:121: CLAIM-DEPENDS: e3_slots e3_fba100_adapt e3_fba100_static e3_fba100_lat e3_mcp8_adapt e3_mcp8_lat
```

## Evidence inputs / checksums

| File (repo-relative) | SHA-256 |
| --- | --- |
| research/solana/data/derived/epoch=1020/slot_range=440640000-440640127/run=m2-01-boundary-r1-resume4-20261114/manifest.json | 968c89c67290bdd4a94132373abb948e1578d46be3f6111819a59bd7697093da |
| research/solana/data/real_hpc_tierb_bam/did_out/did_bam.csv | 2ae4466e7f29d81cf4b3c394c2092c78734ad1abd62ceebc83adf4a50543dea8 |
| research/solana/data/real_hpc_tierb_bam/did_out/did_bam_m4_summary.json | 899760a95f2ffc4c5d08dc2e2492d989794d550f4c5678ab6a8a69e06906f015 |
| research/solana/data/real_hpc_tierb_bam/paper_csv/dose_slot.csv | 9ded505728ce8a7a77573ba870668e85b825ae2b7a740b3ca29f4cdde96f2cbc |
| research/solana/data/real_hpc_tierb_bam/paper_csv/event_alpenglow.csv | 77e4f88fd5b641d2071258ae6147fa2622c293a929a07c9c1fa586454899ff49 |
| research/solana/data/real_kaggle_nb2_v6/m3_m6_out/labels_manual.csv | 6caa1c45ced3c9eea08c26ef9f2a212738fe362a576e4c79fd68d17358c71e20 |
| research/solana/data/real_kaggle_nb2_v6/m3_m6_out/labels_manual_pass2_blind.csv | 8e6b1b4c77ab6dc8d5b281603ae6895e35bcd228218edc564194398de797528f |
| research/solana/data/real_kaggle_nb2_v6/m3_m6_out/m3_04_05_validation_report.json | 9175c6de1978c8c04ea1ffaef28050537b103ad6ff1ca302912f511ef11a60b9 |
| research/solana/data/real_kaggle_nb2_v6/m3_m6_out/m3_e1_breakdown.json | 077d4cf32fdcd4b4097e69e893f47beb3b24ee9a694c12ce991d31545363f372 |
| research/solana/detection/evidence/m3-04-kappa-summary-20261207.json | 267c1b51973e9d05e6b6ce19cdcd9fae8fb838a57d61ac865d10ea1f2bc19849 |

## Remaining blockers / acceptance

- Step 2: solo-rater outputs are recorded per the user's convention; the result labels are provisional and Section 6 wording must describe intra-rater test–retest. Twenty-two of 24 `e1_*` keys have no valid paper-scope measure.
- Step 4: sensitivity covariance, same-epoch token/pool mix, hourly wall-clock panel with outcomes, and usable Alpenglow post-event panel are missing. BAM numerical source values remain descriptive/exploratory because the pretrend diagnostic fails.
- Step 5: real pre-slot reserve state, R0 match/accuracy, approved interior-slot set, adaptive strategy definition/solver, R3 penalty formula, R4 observed proposer shares and calibrated latency are missing. No empirical replay was run.
- No `values.tex` changes and no HPC job/data collection occurred. The goal remains PARTIAL/BLOCKED; M4/M6 paper claims must not be treated as complete.
