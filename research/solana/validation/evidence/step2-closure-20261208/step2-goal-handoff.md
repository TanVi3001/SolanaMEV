# Step 2 Closure Handoff — 2026-12-08

## Result

The fail-closed code paths and their synthetic CLI checks are ready. **No real Step 2 paper key was unlocked:** all 14 pending `e1_*` keys and the two dependent `e2_snipe50_*` keys remain blocked. No new collection, RPC/CAR access, HPC job, retraining, paper-value write, or result-JSONL update was performed.

The Notion search connector returned a transport error in this session. This report uses the supplied task prompt, `PROJECT_BRIEF.md`, `AGENTS.md`, and the checked local evidence; no Notion status was changed.

## Stage status

| Stage | Status | Implemented and verified | Real-data blocker |
|---|---|---|---|
| 1 — USD loss | **PARTIAL** | `e1_loss.py`: decimal-safe valuation, source hashes, backward as-of slot join, staleness/coverage accounting, fail-closed aggregate; unit and CLI smoke tests pass. | No complete token-denominated victim-loss table for the 6,456 Ours cases and no sourced historical USD price series. Local Parquet schema audit found no price/USD/oracle/TWAP fields. |
| 2 — Heimbach + IMC | **PARTIAL** | `m3_07_baseline_casebook.py`: runs existing Heimbach H1–H3 and an IMC in-bundle detector on a frozen scope, collapses W-window duplicates, records hashes, and refuses IMC counts without historical Jito bundle-metadata coverage. | The 546-range HPC summary has only per-range aggregates, not case rows. The 6,456 W8 count is in a compact closure JSON without its casebook. No complete `SwapEvent` JSONL/scope manifest or historical Jito bundle metadata was found. |
| 3 — Union + P/R | **BLOCKED** | Canonical Union, detector-membership/Venn accounting, scope/source-hash checks, and blind candidate sample generation are implemented and synthetic-tested. | No three aligned full-scope casebooks. The current M3-04 report has 0 independent second-rater labels and 0 adjudicated labels. Candidate-only labels cannot establish recall without a representative unflagged sample and known inclusion weights. |
| 4 — Launchpad sniper | **PARTIAL** | `m3_08_launchpad_first_slot.py`: first-slot structural candidate detector, creator/funder exclusion, full launch-discovery coverage manifest, hourly join, and guarded M4 estimator bridge; synthetic CLI smoke passes. | No decoded launch/pool-creation and complete first-slot swap corpus. Existing causal closure only records 2,426 hourly panel rows, not the panel itself; saved dose CSV has five `0.0` entries, which are not a measured launchpad outcome. |

**Keys unlocked:** none (`0/14` Step 2; `0/2` dependent Step 4). The synthetic smoke values are test fixtures only and are not paper results.

## Local evidence audit

Read-only evidence is in [`source-audit.json`](source-audit.json). The audit inventoried `data/raw` (3,575 files; 3,385,936,668 bytes), `data/derived` (877 files; 6,419,224,748 bytes), and the relevant analysis/HPC/Kaggle/closure directories. It read Parquet footers only, not CAR payloads, Parquet row groups, or network data.

- 166 local Parquet files were found; 141 yielded readable footers, totaling 33,274,171 footer rows. The remaining 25 footer reads failed; many are 4-byte partial files or `.tmp` staging outputs. They were left untouched and are not treated as complete research inputs. Footer row sums are not deduplicated population counts.
- The audited Parquet schemas contain no price/USD/oracle/TWAP fields, launch/creation/first-slot fields, or Jito bundle fields.
- `m3-batch-summary.json`: 546 ranges, 464,140 swap events, 13,516 W4 candidates; `per_range` holds aggregate keys only (`range_dir`, `extractor_stats`, `m3_01`, `m3_02`), not case rows. The alternate summary file has the same SHA-256.
- `step2_e1_closure.json`: `tierb_w8_dedup_cases=6456`, but it contains no recoverable case-level rows.
- `m3_04_05_validation_report.json`: Pass 1 has 1,000 labels; Pass 2 has 100 same-rater blind rechecks; independent second-rater labels = 0; adjudicated labels = 0. Do not use the provisional single-rater frame as independent ground truth.
- `step4_causal_closure.json` records 2,426 hourly rows but the raw hourly panel is not retained. The dose CSV’s all-zero snipe cells mean the outcome is absent/unmeasured, not a zero effect.

## Pending keys and unblock requirements

All commands below are templates with explicit input placeholders. Use a new output directory per real run; never put synthetic fixtures into result JSONL files.

| Keys | Exact blocker | Minimal command once verified inputs exist |
|---|---|---|
| `e1_ours_loss` | Need one measured token-denominated victim-loss row per Ours case (6,456 cases), explicit loss definition/version, and a source-backed historical USD price series covering the victim slots with predeclared tolerance. | `python research/solana/detection/e1_loss.py --losses <ours-victim-losses.csv> --prices <source-backed-prices.csv> --output-dir <new-ours-loss-run> --join-tolerance-slots <predeclared-N>` |
| `e1_heim_n` | Need complete same-scope `SwapEvent` JSONL, a coverage-complete core/read-range manifest, W=4 boundary context, and source SHA-256. | `python research/solana/detection/m3_07_baseline_casebook.py run-baselines --events-jsonl <full-scope-swap-events.jsonl> --scope-manifest <frozen-scope.json> --output-dir <new-baseline-run>` |
| `e1_imc_n` | Same as Heimbach plus complete historical Jito length-3 bundle metadata. Set `jito_bundle_metadata_coverage_complete=true` only when independently verified; without it the command returns `PARTIAL_IMC_BLOCKED` and does not write an IMC casebook. | Same `run-baselines` command above, with bundle IDs/index/length in the source events and verified metadata coverage in the manifest. |
| `e1_union_n` | Need Ours, Heimbach, and metadata-qualified IMC casebooks, each with the same normalized core scope and identical source SHA set. | `python research/solana/detection/m3_07_baseline_casebook.py build-union --ours-cases <ours-cases.jsonl> --ours-scope <ours-scope.json> --heimbach-cases <heimbach-cases.jsonl> --heimbach-scope <heimbach-scope.json> --imc-cases <imc-cases.jsonl> --imc-scope <imc-scope.json> --output-dir <new-union-run> --seed <frozen-seed> --n-per-stratum <predeclared-n>` |
| `e1_heim_p`, `e1_heim_r`, `e1_imc_p`, `e1_imc_r`, `e1_union_p`, `e1_union_r` | Need independent/adjudicated labels for detector-membership strata (including baseline-only cases), a probability-sampled unflagged frame for recall, and valid inclusion weights. Existing labels are not independent. The Union command exports a blind candidate CSV but does not itself create missing unflagged observations or claim metrics. | First run `build-union` above and complete `blind-candidate-validation.csv` through the approved reviewer workflow; add a separately sampled unflagged frame, then call `research/solana/detection/m3_05_evaluate.py:evaluate_table3_suite` with aligned `LabeledExample` rows. No measurement is valid before that frame exists. |
| `e1_heim_loss`, `e1_imc_loss`, `e1_union_loss` | Need the corresponding verified casebook plus measured token-denominated loss rows and the same sourced price feed/slot policy. | Run `e1_loss.py` above separately on each casebook’s measured loss CSV; use distinct new output directories and preserve input SHA-256s. |
| `e1_snipe_first` | Need complete launch discovery over the declared study window, launch program IDs, verified creation slot/index/creator, complete launch-slot swap data, and source hashes. A complete first slot for only discovered launches is insufficient. | `python research/solana/detection/m3_08_launchpad_first_slot.py --launches-jsonl <complete-launch-events.jsonl> --swaps-jsonl <complete-launch-slot-swaps.jsonl> --coverage-manifest <launch-coverage.json> --output-dir <new-launch-run> --allowed-base-mints <verified-base-mints>` |
| `e2_snipe50_est`, `e2_snipe50_ci` | In addition to the launch data above, need the retained/aligned leader-hour panel with complete coverage, at least two outcome-bearing validator clusters, finite nonzero observed rates, and required control/outcome columns. | Use the same launch command with `--hourly-panel-jsonl <complete-aligned-hourly-panel.jsonl> --panel-coverage-complete`; the coverage manifest must also set `hourly_panel_coverage_complete=true`. The existing M4 estimator supplies the estimate and CI only after its gates pass. |

For every scope manifest, retain `coverage_complete`, `core_ranges`, `read_ranges`, at least four slots of context on both sides, `source_sha256s`, and a `scope_fingerprint` produced by `scope_fingerprint(...)`. For the IMC baseline and Union, also retain verified `jito_bundle_metadata_coverage_complete=true`.

## Validation and integrity

- Full local suites: detection **45 PASS**, causal **9 PASS**, replay **9 PASS** (**63 total**), Python 3.11.9.
- Focused Step-2 modules: **20 PASS**.
- Synthetic CLI groups: **5 PASS / expected-blocked**, each repeated with identical output; includes proof that the IMC CLI does not write an IMC casebook when Jito metadata coverage is false. All fixtures are marked synthetic and isolated in temporary directories on E:.
- `py_compile`: **8 files PASS**.
- Mapper dry-run: **129/165 mapped (78.18%)**, **36 pending**, including **14 E1** keys. It is dry-run only; no values were appended or promoted.
- `values.tex`: unchanged before/after; SHA-256 `5b27501917481ae14635217a49809c82af859e1abeaf1deada56c7529413db55`.
- `git diff --check` and the staged diff check are recorded in [`git-validation-final.txt`](git-validation-final.txt); the working-tree check reports no whitespace errors and a Git line-ending conversion warning on an unrelated user-modified sidecar outside this commit.
- Detailed outputs: [`test-results-final.json`](test-results-final.json), [`synthetic-cli-smokes-final.json`](synthetic-cli-smokes-final.json), [`mapper-dry-run-final.json`](mapper-dry-run-final.json), [`py_compile-final-20261208.txt`](py_compile-final-20261208.txt), and [`checksums.sha256`](checksums.sha256).

## Scope and safety

Only the three new detection modules, their focused tests, and this compact audit/handoff evidence are intended for the local commit. The existing result JSONLs, `values.tex`, raw/Parquet/CAR data, temporary files, user-modified reports, and other untracked directories remain unchanged and unstaged. No push was performed.
