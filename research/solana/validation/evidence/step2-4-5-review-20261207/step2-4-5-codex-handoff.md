# SolanaMEV Step 2 / 4 / 5 — Audit & Handoff

**Generated:** 2026-12-07  **Result source commit:** `b17a918`  **Supplemental audit baseline:** `671ed8b`  **Status:** PARTIAL / BLOCKED

## Executive result

Step 2 solo-rater summaries were independently recalculated from the existing 1,000/100 label files; the available Kaggle event log has no M3-stage duration, so `cost_detect_h` remains UNMEASURED. Step 4 code now has an hourly controlled dose-response path, within-epoch flow-balance calculation, and fail-closed covariance audit; current project artifacts lack the necessary hourly panel, token/pool mix, and covariance, so those estimands remain unmeasured. Step 5 R2 was corrected and tested on synthetic fixtures. A first-touch audit reconstructs transaction-boundary parent reserves for the 150 decoded pool-slot pairs in the bounded pilot. A hash-checked scan of all 244 present pilot blocks found 319 Raydium CPMM SwapEvent logs across 53 pools: 186 in successful transactions (176 exact-input and 10 exact-output) and 133 emitted in failed transactions that were rolled back. All 319 event amounts exactly match integer CPMM formulas using the event-carried reserves and fees. A supplemental raw transaction join now links all 176 decoded successful exact-input rows to those logs; 352 aggregated vault deltas across the 176 transactions match raw pre/post token balances, and all 14 gross/net input-amount differences reconcile to logged transfer fees. This is an independent data-consistency check, not a full transaction replay or proof of historical deployed-binary identity. Historical configuration, validated case labels, and other replay inputs still block R0, so no empirical replay ran.

No CAR/RPC/HPC/data collection ran. `values.tex` was read-only and its required SHA-256 is preserved. Existing raw/Parquet data were not changed; the checks below read metadata plus a bounded set of pilot rows and raw blocks.

## Implementation and handoff evidence files

**Earlier replay implementation commit:** `281a79e458d67913771e1b8e62b84063098b9971` (not pushed). This handoff evidence refresh is committed separately after generation.

| Repo-relative path | Change |
| --- | --- |
| research/solana/replay/m6_pool_math.py | Removed implicit 25 bps pool-fee default; callers must provide a fee. |
| research/solana/replay/test_replay.py | Added explicit-fee regression test and explicit fixture fees. |
| research/solana/validation/evidence/step2-4-5-review-20261207/audit_local_r0_feasibility.py | Read-only Parquet/raw audit plus first-touch parent-slot reserve reconstruction and CPMM exact-output instruction classification. |
| research/solana/validation/evidence/step2-4-5-review-20261207/local-r0-feasibility-audit.json (+ .sha256) | Per-slot checksums, integrity counts, and bounded formula diagnostics. |
| research/solana/validation/evidence/step2-4-5-review-20261207/verify_cpmm_exact_output_raw.py | Independent raw-block/checkpoint verification of exact-output instruction bytes, SwapEvent fees, vault deltas, and CPMM formula output. |
| research/solana/validation/evidence/step2-4-5-review-20261207/cpmm-exact-output-raw-check-v1.json (+ .sha256) | Deterministic 3/3 transaction/event/formula verification output with observed per-transaction fees. |
| research/solana/validation/evidence/step2-4-5-review-20261207/verify_cpmm_swap_events_raw.py | Offline integrity and integer-formula audit of every CPMM SwapEvent emitted in the retained 256-slot range; failed transactions are marked as rolled-back attempts. |
| research/solana/validation/evidence/step2-4-5-review-20261207/cpmm-swap-event-formula-audit-v1.json (+ .sha256) | 244/244 present raw blocks verified; 319/319 emitted event formulas match exactly; 186 successful-transaction events are distinguished from 133 failed-transaction rollback logs. |
| research/solana/validation/evidence/step2-4-5-review-20261207/verify_cpmm_event_decoder_join.py | Read-only signature/pool join of decoded CPMM swaps to committed raw events, plus transaction-aggregated vault-delta comparison against token-balance metadata. |
| research/solana/validation/evidence/step2-4-5-review-20261207/cpmm-event-decoder-join-v1.json (+ .sha256) | PASS: 176/176 decoder/event joins; 352/352 vault deltas exact; 14/14 gross/net input amount differences reconciled by logged transfer fees. |
| research/solana/validation/evidence/step2-4-5-review-20261207/build_handoff_evidence.py | Integrates feasibility evidence and correct test/report scope. |
| research/solana/validation/evidence/step2-4-5-review-20261207/focused-tests.txt (+ .sha256) | Records 43 focused tests and 7-module compile result. |
| research/solana/validation/evidence/step2-4-5-review-20261207/mapper_dry_run_after_step245.json (+ .sha256) | Updated dry-run provenance; values.tex remains unchanged. |
| research/solana/validation/evidence/step2-4-5-review-20261207/step2-4-5-codex-handoff.md (+ .sha256) | Updated audit findings, blockers, and reproducibility evidence. |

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
| e1_outside_bundle | UNMEASURED | — | No case-level bundle-membership denominator for the final detector population. A separate Tier-B signature-level reconciliation is bounded and cannot be interpreted as sandwich-case share. |
| e1_share_cross | UNMEASURED | — | Only partial sampled-range heuristic pattern shares are measured; they are not validated labels and are not full-study estimates. |
| e1_share_evasive | UNMEASURED | — | Only partial sampled-range heuristic pattern shares are measured; they are not validated labels and are not full-study estimates. |
| e1_share_same | UNMEASURED | — | Only partial sampled-range heuristic pattern shares are measured; they are not validated labels and are not full-study estimates. |
| e1_snipe_first | UNMEASURED | — | No launchpad first-slot sniper detector output; zeroes in M4 dose CSV are not an observed launchpad study. |
| e1_top5_op | UNMEASURED | — | Current Top-5 shares are candidate-case shares, not shares of victim losses; operator linkage and loss valuation are unverified. |
| e1_union_loss | UNMEASURED | — | No validated USD loss estimates for a final union output. |
| e1_union_n | UNMEASURED | — | No aligned, deduplicated final union casebook or full-scope output. |
| e1_union_p | UNMEASURED | — | No independent/adjudicated validation frame for the final detector union. |
| e1_union_r | UNMEASURED | — | No full-scope negative sampling with independent/adjudicated labels for the final detector union. |

`cost_detect_h`: **UNMEASURED**. The retained Kaggle event stream has 123 events and a maximum monotonic event timestamp of 10287.57s, but no M3-stage start/stop or explicit cost field; this whole-notebook timestamp cannot be attributed to detection. Log SHA-256: `69d099cf0833eec77d477d6810cd3c31fcd22b31f952a982aa922920cd9865c7`.

### Scope-limited diagnostics (kept out of paper-key mapping)

| Tier | W | Ranges | M3-02 records | H1 | H2 | H3 | Cross-slot-only | Strict candidates | Ambiguous |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| TIER_A | W=1 | 39 | 7107 | 5025 | 57 | 2025 | 4734 | 7 | 7100 |
| TIER_A | W=2 | 39 | 11986 | 8115 | 133 | 3738 | 9613 | 17 | 11969 |
| TIER_A | W=4 | 39 | 22034 | 13998 | 320 | 7716 | 19661 | 40 | 21994 |
| TIER_B | W=1 | 546 | 3077 | 428 | 7 | 2642 | 1812 | 26 | 3051 |
| TIER_B | W=2 | 546 | 5178 | 750 | 13 | 4415 | 3913 | 42 | 5136 |
| TIER_B | W=4 | 546 | 9276 | 1458 | 29 | 7789 | 8011 | 63 | 9213 |
| TIER_B | W=8 | 546 | 16919 | 2765 | 76 | 14078 | 15654 | 106 | 16813 |

| Tier | W | H1+H2 % | H3 % | Cross-slot-only % | Strict candidate % | Ambiguous % |
| --- | --- | --- | --- | --- | --- | --- |
| TIER_A | W=1 | 71.51 | 28.49 | 66.61 | 0.098 | 99.90 |
| TIER_A | W=2 | 68.81 | 31.19 | 80.20 | 0.142 | 99.86 |
| TIER_A | W=4 | 64.98 | 35.02 | 89.23 | 0.182 | 99.82 |
| TIER_B | W=1 | 14.14 | 85.86 | 58.89 | 0.845 | 99.16 |
| TIER_B | W=2 | 14.74 | 85.26 | 75.57 | 0.811 | 99.19 |
| TIER_B | W=4 | 16.03 | 83.97 | 86.36 | 0.679 | 99.32 |
| TIER_B | W=8 | 16.79 | 83.21 | 92.52 | 0.627 | 99.37 |

These counts and shares were independently re-aggregated from the retained per-range M3-02 summaries, with partition and source-hash checks. The denominator is reported detector records at each W, not adjudicated sandwich labels or unique cases. W windows can overlap; `cross_slot_only` also overlaps H1/H2/H3 by construction, so its percentage is descriptive and the columns must not be summed. They do not populate `e1_share_*` or `e1_ours_n`.

| Tier | Entity unit | Candidate records | HHI (0–1) | Top-5 candidate-case share % |
| --- | --- | --- | --- | --- |
| TIER_A | wallet | 22034 | 0.006468 | 10.23 |
| TIER_A | heuristic linked entity | 22034 | 0.635554 | 92.83 |
| TIER_B | wallet | 13516 | 0.002828 | 3.34 |
| TIER_B | heuristic linked entity | 13516 | 0.116822 | 74.30 |

Concentration is shown at wallet and heuristic linked-entity levels to expose sensitivity to entity construction. Neither unit verifies real operator ownership, and the Top-5 denominator is candidate cases rather than victim losses; therefore `e1_hhi_op` and `e1_top5_op` remain UNMEASURED.

| Tier | Leader-period rows | Periods | Anonymized leaders | Mean MEV rate | Maximum MEV rate | Unit / caveat |
| --- | --- | --- | --- | --- | --- | --- |
| TIER_A | 72 | 6 | 12 | 70.352 | 136.206 | mean MEV rate per 10,000 all swaps by anonymized leader-period cell; not a share of all sandwich events |
| TIER_B | 60 | 5 | 12 | 291.250 | 1989.664 | mean MEV rate per 10,000 all swaps by anonymized leader-period cell; not a share of all sandwich events |

Leader values are MEV rate per 10,000 all swaps in a 12-leader anonymized panel, not the share of network sandwiches; BAM labels are unknown. They do not populate `e1_leader_top`.

| Bounded Jito reconciliation check | Observed |
| --- | --- |
| Tier-B scope | 109 clusters; epochs [741, 744, 746, 752, 775, 777, 790, 797]; 6934 slots; 139543 swaps |
| Signature API coverage | 2504/2504 queried signatures resolved |
| Bundle membership | 2193 in bundles; 311 outside at signature level only |
| Bundle fetch / len-3 subset | 1380 unique bundles fetched; 11 len-3 fetched; 4 confirmed reference len-3 bundles |
| Bounded detector reconciliation | M3-01 confirmed 4; detector union recovered 10 len-3 bundles |

This is a bounded Tier-B reconciliation, not full Gerzon Table 3 replication. The 311 out-of-bundle signatures (when all queried signatures resolve) are not 311 sandwich cases; no case-level `e1_outside_bundle` estimate is available.

Reporting note for Lead: change Section 6 from “Two annotators labeled…” to a single-rater blind test–retest statement; call κ intra-rater. Keep `e1_ours_p/r` provisional and identify the W=4 single-rater sample frame. Do not present these as final W=8+graph detector population metrics.

## Step 4 — Causal evidence

| Paper key | Status | Value | Audit result / blocker |
| --- | --- | --- | --- |
| e2_alpen_ci | UNMEASURED | — | UNMEASURED: M4 event_alpenglow.csv has only rel=-1; separate vote/non-vote pilot measures transaction composition, not sandwich outcomes or a causal effect. |
| e2_alpen_est | UNMEASURED | — | UNMEASURED: M4 event_alpenglow.csv has only rel=-1; separate vote/non-vote pilot measures transaction composition, not sandwich outcomes or a causal effect. |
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
| R0 observed | 0.0 / 0.0 / 0.0ms / 0.0% | 0.0 / 0.0 / 0.0ms / 0.0% | BLOCKED: event audit now covers 244 present blocks and 319 CPMM SwapEvent logs (186 successful-transaction events); 176 decoded exact-input rows are not yet signature-matched, full transaction state/delta replay and validated case labels remain unavailable |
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

Local inventory totals 166 Parquet files (3721927342 bytes) and 3575 raw/checkpoint files (3385936668 bytes). PyArrow 26.0.1 metadata-only footer audit found 141/166 readable footers and 25 unreadable files (23 under 8 bytes; 2 footer-invalid). All unreadable files lack a run manifest/QC, so they cannot be classified as accepted runs; they were left untouched. The inspected schemas have vault identifiers and transaction balance fields but no direct reserve/pre-slot state fields (checked field list: []).
### Bounded R0 feasibility audit — epoch 1064 pilot

| Check | Observed | Interpretation |
| --- | --- | --- |
| Pilot manifest/QC | complete / complete; 256 requested slots, 244 present, 12 skipped | Existing complete 256-slot pilot; no collection rerun |
| Parquet + checkpoint | All 5/5 pilot Parquet SHA/row checks and checkpoint SHA/slot coverage matched | Integrity PASS; source files unchanged |
| Raw block provenance | 106/106 decoded-slot gzip and payload hashes match checkpoint; 176/176 decoded rows match their raw response hash | Targeted re-read of existing compressed raw blocks; no full CAR read |
| Decoded swap scope | 176 Raydium CPMM rows across 106 slots and 50 pools; W=8 interior has 174 rows | Decoder output only; not a sandwich label set |
| Transaction state/deltas | Earlier row-level audit: 176 signatures/status checks; 170 vault pairs; 156 direct matches, 14 mismatches; 6 duplicate-row observations excluded | The next row reproduces this legacy comparison and explains its gross-input versus net-vault mismatch. |
| Independent exact-input join + vault deltas | 176/176 rows joined; 352/352 aggregated vault deltas exact; legacy single-row comparison reproduced 14/14 prior mismatches; all 14 reconcile to logged transfer fees | All raw hashes match the frozen checkpoint. Per-transaction aggregation handles multi-swap transactions; this is consistency validation, not execution replay. |
| Parent-slot reserve witness | 150/150 pool-slot pairs witnessed; 141 at first decoded swap; 3 additional vault-changing transactions | Bounded pilot PASS for initial reserve balances; exact-output swaps below remain outside the current decoded-event scope |
| Exact-output decoder gap | 3/3 transactions contain CPMM discriminator `37d96256a34ab4ad`; 6 vault deltas | Raw data decodes as Raydium CPMM `SwapBaseOutput` with 16-byte max-in/amount-out args; parquet decoder status is out_of_scope. See [Raydium CPMM instruction reference](https://github.com/raydium-io/raydium-docs-v1/blob/main/products/cpmm/instructions.mdx). |
| Independent raw exact-output check | 3/3 transactions and 3/3 formula checks PASS; SwapEvent amount-out and fee reconcile with saved block/vault evidence | Script re-read 3 saved blocks, checked signatures/status and checkpoint hashes. Observed fees: 25.00001251 bps, 25.00000915 bps, 0.50057004 bps; JSON SHA-256 `ab88efb4d643a8d72c35a32295a60bc56e4fbd91df05468941c5a6eee84f281a`; script SHA-256 `2efe9ebd2cafd7a26d00945b414696b81afb5137669d3599b5c174ceb15ccefd`. |
| Whole-range raw SwapEvent consistency | 244/244 present blocks verified; 319/319 event formulas match exactly; 176 committed exact-input, 10 committed exact-output, and 133 failed-transaction logs | All 319 events link to a CPMM instruction pool; no formula mismatches or missing signatures. This verifies event consistency only, not transaction replay or historical program-binary identity. Pinned upstream interpretation source: commit `3d69122790e97cd6aff24e8ba95940793773f58c` (not deployment proof). JSON SHA-256 `6caf782b4c913b6cacf5564874eb5119f8427988a88a687e27e43b75dceeda23`; script SHA-256 `d6e568cacf207b2a5426cec61be21604665b004f3684c9efadc6c54af793146b`. |
| Fixed 25 bps formula diagnostic | 101/170 below 0.1% relative output error; 69 at/above threshold; exact-delta subset 101/156 pass | QC FAIL for the global 25-bps assumption. Exact input-swap vault deltas now reconcile for all 176 decoded rows using event amounts. This does not establish historical fee/configuration schedules, exact-output decoder coverage, or the full state transition required for independent replay. |
| R0 / counterfactual | R0 feasibility FAIL; full R0 BLOCKED; counterfactual ran=False | No valid replay frontier or paper-key result; counterfactual correctly not run |
| Integrity errors | 0 | Must be zero for this bounded evidence record |

Reproduction: with Python 3.11 and PyArrow 26.0.1 available, run `python research/solana/validation/evidence/step2-4-5-review-20261207/audit_local_r0_feasibility.py`; run `python research/solana/validation/evidence/step2-4-5-review-20261207/verify_cpmm_exact_output_raw.py`; then run `python research/solana/validation/evidence/step2-4-5-review-20261207/verify_cpmm_swap_events_raw.py`, `python research/solana/validation/evidence/step2-4-5-review-20261207/verify_cpmm_event_decoder_join.py`, and the handoff builder below. These scripts write only their evidence JSON and SHA-256 sidecars. The whole-range verifier checks each compressed and decompressed block hash against the checkpoint. Audit script SHA-256 `9965bbe99ef84434cbc1b8cb5c137fdc77a82d07406fafb24ce053f06fc179ee`; audit JSON SHA-256 `3103f7308c3f2dcddfbaea19ac65d51f498b6952fdb425daeb49de7efc22af6e`; raw-event script SHA-256 `d6e568cacf207b2a5426cec61be21604665b004f3684c9efadc6c54af793146b`; raw-event JSON SHA-256 `6caf782b4c913b6cacf5564874eb5119f8427988a88a687e27e43b75dceeda23`; decoder-join script SHA-256 `1377a18640d0601aebd262cf294376e0f7a0b2441864e65b6590502ea293d09c`; decoder-join JSON SHA-256 `e84ef0915351e7986a158b5bece284d4b0bdba5bfee7c8093db255c9d57a65af`.

R0 remains blocked despite the bounded initial-state result: first-touch transaction pre-balances witness 150/150 decoded pool-slot reserve pairs (141 at the first decoded swap). The scan finds 3 additional transactions (6 vault deltas) with no exact-input decoded swap row; raw instructions identify 3 as CPMM `SwapBaseOutput` exact-output calls (discriminator `37d96256a34ab4ad`, 16 argument bytes), outside the candidate decoder's exact-input scope. The whole-range raw event audit finds 319 event logs, including 176 exact-input and 10 exact-output logs in successful transactions, plus 133 logs emitted by failed transactions, which are not committed swaps. All 319 event calculations reproduce exactly using event-carried reserves/fees. The independent decoder join matches 176/176 exact-input rows and verifies 352/352 aggregated vault deltas. The earlier 14/170 row-level delta mismatches are reproduced exactly by comparing gross decoded inputs to net vault deposits: the 14 affected input values each equal event/vault net input plus the logged transfer fee, and outputs match. Thus the prior mismatches are reconciled, not unexplained. This is data consistency, not independent execution replay. The 10 exact-output event logs are not integrated into the exact-input decoder scope. Historical deployed binary/configuration, validated victim/case labels, and other full replay inputs remain unavailable. The separate fixed-25-bps diagnostic still fails for 69/170 rows; no accepted observed/counterfactual replay is justified.
### Alpenglow transaction-composition pilot (not the causal M4 outcome)

A separate saved offline pilot reports raw transactions per produced block 975.56 PRE vs 437.63 POST; legacy vote 649.88 vs 0.00; non-vote 325.68 vs 437.63. The non-vote mean rises, so this helps explain the raw-transaction arithmetic decomposition but does not measure sandwich outcomes or identify an Alpenglow causal effect. QC checks in the saved summary report all pass; the data are a 128-requested-slot-per-side pilot and do not substitute for the approved event-study panel.

Supplemental local summary SHA-256: `d7321694abdb06aabb2e7f6c14acad3e8ddc9239325c2d29165bfbc9b61c3e8d`; summary CSV SHA-256: `6e6e0d3ab2fc95214b6a3343024077ea02c4940e123af26b6a8457f19d05b1c7`.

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

Environment: system Python 3.11.9. The local R0 audit used PyArrow 26.0.1 from the project lock; Parquet reads were metadata-only except the selected swaps columns for one pilot. Test and report temp/cache paths were pointed at `research/solana/data/tmp` on E:.

```powershell
$env:TEMP='E:\BlockChain\NCKH_BlockChain\research\solana\data\tmp'; $env:TMP=$env:TEMP
$env:PYTHONPYCACHEPREFIX='E:\BlockChain\NCKH_BlockChain\research\solana\data\tmp\pycache'
python -m py_compile research/solana/replay/m6_pool_math.py research/solana/replay/m6_replay_r0_r4.py research/solana/replay/test_replay.py research/solana/causal/m4_02_to_06_estimators.py research/solana/jobs/build_paper_values.py research/solana/validation/evidence/step2-4-5-review-20261207/audit_local_r0_feasibility.py research/solana/validation/evidence/step2-4-5-review-20261207/verify_cpmm_exact_output_raw.py research/solana/validation/evidence/step2-4-5-review-20261207/verify_cpmm_swap_events_raw.py research/solana/validation/evidence/step2-4-5-review-20261207/verify_cpmm_event_decoder_join.py research/solana/validation/evidence/step2-4-5-review-20261207/build_handoff_evidence.py  # 10 files PASS
python -m unittest discover -s research/solana/detection -p 'test_*.py' -v  # 25 PASS
python -m unittest discover -s research/solana/causal -p 'test_*.py' -v     # 9 PASS
python -m unittest discover -s research/solana/replay -p 'test_*.py' -v     # 9 PASS
python research/solana/validation/evidence/step2-4-5-review-20261207/audit_local_r0_feasibility.py
python research/solana/validation/evidence/step2-4-5-review-20261207/verify_cpmm_exact_output_raw.py
python research/solana/validation/evidence/step2-4-5-review-20261207/verify_cpmm_swap_events_raw.py
python research/solana/validation/evidence/step2-4-5-review-20261207/verify_cpmm_event_decoder_join.py
python research/solana/validation/evidence/step2-4-5-review-20261207/build_handoff_evidence.py
```

Focused tests: 43/43 PASS. They include explicit pool-fee configuration, exact CPMM checks, FBA crossing/state and latency/monotonic fixture checks, static/adaptive bound enforcement, hourly OLS/FE/wild-cluster bootstrap synthetic check, all-zero snipe missingness, same-epoch mix balance, covariance fail-closed behavior, and mapper schema/duplicate rejection. No integration replay was claimed.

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
| research/solana/data/analysis/alpenglow_check_v2/vote_nonvote_v1/alpenglow_vote_nonvote.json | d7321694abdb06aabb2e7f6c14acad3e8ddc9239325c2d29165bfbc9b61c3e8d |
| research/solana/data/analysis/alpenglow_check_v2/vote_nonvote_v1/alpenglow_vote_nonvote_summary.csv | 6e6e0d3ab2fc95214b6a3343024077ea02c4940e123af26b6a8457f19d05b1c7 |
| research/solana/data/derived/epoch=1020/slot_range=440640000-440640127/run=m2-01-boundary-r1-resume4-20261114/manifest.json | 968c89c67290bdd4a94132373abb948e1578d46be3f6111819a59bd7697093da |
| research/solana/data/real_hpc_tierb_bam/did_out/did_bam.csv | 2ae4466e7f29d81cf4b3c394c2092c78734ad1abd62ceebc83adf4a50543dea8 |
| research/solana/data/real_hpc_tierb_bam/did_out/did_bam_m4_summary.json | 899760a95f2ffc4c5d08dc2e2492d989794d550f4c5678ab6a8a69e06906f015 |
| research/solana/data/real_hpc_tierb_bam/m3-batch-summary.json | b6f849273830870e58fcf716056c58b3ab4495b2038dcffb133621897486c9d2 |
| research/solana/data/real_hpc_tierb_bam/paper_csv/dose_slot.csv | 9ded505728ce8a7a77573ba870668e85b825ae2b7a740b3ca29f4cdde96f2cbc |
| research/solana/data/real_hpc_tierb_bam/paper_csv/event_alpenglow.csv | 77e4f88fd5b641d2071258ae6147fa2622c293a929a07c9c1fa586454899ff49 |
| research/solana/data/real_hpc_tierb_bam/paper_csv/leader_heat.csv | 1271407ceb1ec43a373b15004b0b8114ca48252fef6d00241892f5b7d710be4d |
| research/solana/data/real_kaggle_nb2_v6/m3_m6_out/labels_manual.csv | 6caa1c45ced3c9eea08c26ef9f2a212738fe362a576e4c79fd68d17358c71e20 |
| research/solana/data/real_kaggle_nb2_v6/m3_m6_out/labels_manual_pass2_blind.csv | 8e6b1b4c77ab6dc8d5b281603ae6895e35bcd228218edc564194398de797528f |
| research/solana/data/real_kaggle_nb2_v6/m3_m6_out/m3-batch-summary.json | 27beeb05697db322ff8662e15da8f432b22a9cc4dafc979018b11d0c2c1e7840 |
| research/solana/data/real_kaggle_nb2_v6/m3_m6_out/m3_04_05_validation_report.json | 9175c6de1978c8c04ea1ffaef28050537b103ad6ff1ca302912f511ef11a60b9 |
| research/solana/data/real_kaggle_nb2_v6/m3_m6_out/m3_e1_breakdown.json | 077d4cf32fdcd4b4097e69e893f47beb3b24ee9a694c12ce991d31545363f372 |
| research/solana/data/real_kaggle_nb2_v6/m3_m6_out/paper_csv/leader_heat.csv | a495a0811f95f6a58c0a3dd3a9c6a79a8da986e266f96f113a69fb57f7c2210d |
| research/solana/data/real_kaggle_nb2_v6/solanamev-m3-m6-detection-causal-replay-cpu.log | 69d099cf0833eec77d477d6810cd3c31fcd22b31f952a982aa922920cd9865c7 |
| research/solana/data/step1_validation_out/imc2025_tierb_jito_reconciliation.json | 1bc2491253b9108785513ea3d06f23953d729c594d0202d5743d918efd37fa81 |
| research/solana/detection/evidence/m3-04-kappa-summary-20261207.json | 267c1b51973e9d05e6b6ce19cdcd9fae8fb838a57d61ac865d10ea1f2bc19849 |
| research/solana/validation/evidence/step2-4-5-review-20261207/audit_local_r0_feasibility.py | 9965bbe99ef84434cbc1b8cb5c137fdc77a82d07406fafb24ce053f06fc179ee |
| research/solana/validation/evidence/step2-4-5-review-20261207/build_handoff_evidence.py | 2651d4d74a234edbf7e8941846f0107f6fe49d70634cdf86335ba548adb2f2eb |
| research/solana/validation/evidence/step2-4-5-review-20261207/cpmm-event-decoder-join-v1.json | e84ef0915351e7986a158b5bece284d4b0bdba5bfee7c8093db255c9d57a65af |
| research/solana/validation/evidence/step2-4-5-review-20261207/cpmm-exact-output-raw-check-v1.json | ab88efb4d643a8d72c35a32295a60bc56e4fbd91df05468941c5a6eee84f281a |
| research/solana/validation/evidence/step2-4-5-review-20261207/cpmm-swap-event-formula-audit-v1.json | 6caf782b4c913b6cacf5564874eb5119f8427988a88a687e27e43b75dceeda23 |
| research/solana/validation/evidence/step2-4-5-review-20261207/local-r0-feasibility-audit.json | 3103f7308c3f2dcddfbaea19ac65d51f498b6952fdb425daeb49de7efc22af6e |
| research/solana/validation/evidence/step2-4-5-review-20261207/verify_cpmm_event_decoder_join.py | 1377a18640d0601aebd262cf294376e0f7a0b2441864e65b6590502ea293d09c |
| research/solana/validation/evidence/step2-4-5-review-20261207/verify_cpmm_exact_output_raw.py | 2efe9ebd2cafd7a26d00945b414696b81afb5137669d3599b5c174ceb15ccefd |
| research/solana/validation/evidence/step2-4-5-review-20261207/verify_cpmm_swap_events_raw.py | d6e568cacf207b2a5426cec61be21604665b004f3684c9efadc6c54af793146b |

## Remaining blockers / acceptance

- Step 2: solo-rater outputs are recorded per the user's convention; the result labels are provisional and Section 6 wording must describe intra-rater test–retest. Twenty-two of 24 `e1_*` keys have no valid paper-scope measure.
- Step 4: sensitivity covariance, same-epoch token/pool mix, hourly wall-clock panel with outcomes, and usable Alpenglow sandwich-outcome panel are missing. The separate 128-slot-per-side vote/non-vote pilot is descriptive transaction composition only. BAM numerical source values remain descriptive/exploratory because the pretrend diagnostic fails.
- Step 5: the bounded first-touch scan witnesses parent reserves for 150/150 decoded pool-slot pairs. Across all 244 present pilot blocks, the raw event audit verifies 319/319 integer CPMM formulas (186 event logs in successful transactions, 133 in failed/rolled-back transactions). The 176 exact-input rows and all their 352 token-vault deltas are now reconciled; 10 exact-output logs remain outside the exact-input decoder table (3 transactions received a separate bounded check). This is data consistency, not independent execution replay. The fixed-25-bps diagnostic fails (101/170 under 0.1%; 69/170 fail). No validated sandwich case set is available for replay. Historical program/config identity, complete exact-output and block transaction-state replay, approved interior-slot set, adaptive strategy definition/solver, R3 penalty formula, R4 observed proposer shares and calibrated latency remain missing. No empirical replay or counterfactual was run.
- No `values.tex` changes and no HPC job/data collection occurred. The goal remains PARTIAL/BLOCKED; M4/M6 paper claims must not be treated as complete.
