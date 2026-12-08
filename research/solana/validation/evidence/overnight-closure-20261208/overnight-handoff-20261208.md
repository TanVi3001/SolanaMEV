# SolanaMEV — Overnight Closure Handoff (2026-12-08)

## Outcome

Offline closure work for Steps 2–6 is documented and committed locally. This is **not** a declaration that every paper claim, study DoD, or publication requirement is complete. Mapper coverage counts schema-valid candidate mappings in a dry run; it does not certify scientific claims.

- Mapper coverage: **112/165 (67.88%) before M5 ingestion → 129/165 (78.18%) after**; 36 keys remain pending.
- Paper values file remains unchanged: SHA-256 **5b27501917481ae14635217a49809c82af859e1abeaf1deada56c7529413db55**.
- Implementation/evidence commit: **169ffdf07c4ac438f88c508965d23e797345f528** — “Close offline Step 2-6 evidence and M5 ingestion”. Local only; not pushed.
- Notion results page: https://app.notion.com/p/42f96678cf8c8186bb9cdc234b2107e1?pvs=204

## Step results

| Step | Mapper before → after | Evidence and status |
|---|---:|---|
| 1 — E0 | 8/8 → 8/8 | Values are bounded. The 0.27% comparison uses the authorized Solana Public RPC fallback, not Dune. The 4/4 IMC reconciliation is a narrow confirmed-bundle sample, not population recall. |
| 2 — E1 / labels | 11/25 → 11/25 | 100 matched Pass-2 (Vi) vs Annotator #2 (BlockChainist) IDs; 86% agreement; four-class kappa 0.753521 (rounded 0.75). Pass-1 vs Annotator #2: 91%, kappa 0.841130. Per author provenance clarification (2026-12-08), the second label set (archived filename `...codex-review...`) was performed by a second member of the BlockChainist group; 14 disagreements remain pending adjudication. |
| 3 — M5 | 0/27 → 17/27 | v3.1.0 produced 28 summaries (7 models × 4 splits) over 5 seeds. 195,560 wallets; job 307834 is task-supplied, not embedded in the JSON; H200 MIG 2g.35gb; 28,596.46 sec = 7.9435 GPU-hours; peak GPU VRAM 6,193.52 MB, not host RAM. Independent check matched all 28 summaries and six paired tests. |
| 4 — Causal | 57/61 → 57/61 | Bounded estimates retained; four dose outcomes remain pending. Findings are not cleared as causal claims for publication. e2_balance=12.991122 is a retail swaps-per-slot gap, not token-mix balance, and is withheld from the demo mapping. |
| 5 — Replay | 36/38 → 36/38 | Bounded R0–R4 evidence reported. R1/R3 adaptive outputs are absent. Victim-loss USD needs independent token-amount and price provenance before publication. |
| 6 — Compute budget | 0/6 → 0/6 | No complete end-to-end resource ledger exists. Only M5 2g GPU-hours is measured among the pending budget keys; host RAM is not inferred from GPU VRAM. |

M5 comparison: HGT+SeqTransformer has the highest AUPRC mean on 3/4 splits, but not the multi-wallet evasive split (R-GCN is higher). Paired tests use five seeds on the temporal OOD comparison; raw p ranges 0.0625–0.3125 and Holm-adjusted p ranges 0.375–0.500, so they do not establish corrected statistical superiority. LOPO CI non-overlap is descriptive at N=5. GBDT is sklearn HistGradientBoostingClassifier, not XGBoost. GAT, R-GCN, and HGT_no_pool remain their own models; none is aliased to a heuristic or SandWatch baseline.

## Pending values and exact blockers

There are **36** keys absent from the post-M5 dry-run map:

- **e1_heim_n, e1_heim_p, e1_heim_r, e1_heim_loss:** no separate deduplicated Heimbach baseline output or comparable loss estimate.
- **e1_imc_n, e1_imc_p, e1_imc_r, e1_imc_loss:** existing four-bundle result is too narrow; full benchmark denominator, validated negatives, and independent USD loss are missing.
- **e1_union_n, e1_union_p, e1_union_r, e1_union_loss:** no aligned full-scope deduplicated casebook, independent/adjudicated validation frame, or validated loss.
- **e1_ours_loss:** victim token amounts are not joined to a sourced USD price series.
- **e1_snipe_first:** no launchpad first-slot sniper analysis.
- **e2_snipe50_est, e2_snipe50_ci, e2_tip50_est, e2_tip50_ci:** required outcomes are absent from the retained hourly panel.
- **e3_rand_adapt, e3_rep_adapt:** adaptive R1/R3 outputs are missing.
- **fp_heur_f1, fp_heur_in, fp_heur_ood, fp_heur_unseen, fp_sandwatch_f1, fp_sandwatch_in, fp_sandwatch_ood, fp_sandwatch_unseen:** no matching local implementation/results under the Table-VI protocol. Do not alias GAT/R-GCN to fill these keys.
- **cost_detect_h:** no scoped detector wall-clock record.
- **cost_fetch_h:** no reconciled per-job ledger for the full fetch scope.
- **cost_fp_1g_h:** no matching 1g run for the same models, data, splits, and seeds.
- **cost_fp_cpu_h:** no CPU run for the same Table-VI workload.
- **cost_graph_h:** no isolated graph-construction timing with a defined scope.
- **cost_peak_ram:** no host-RAM monitor record; GPU VRAM is a different metric.
- **cost_total_days:** no end-to-end CPU-only ledger.
- **cost_total_days_gpu:** M5 GPU time alone does not cover the end-to-end study.

Two additional cost proposals exist in source JSONL but remain **CONFLICT_UNMEASURED** and must not be cited as measured: cost_causal_h is 1.13 h in JSONL versus 871.07 s (0.24196389 h) in closure metadata; cost_replay_h is 0.2422 h versus 0.38 s (about 0.00010556 h). Run scopes are unreconciled.

## Validation and integrity

- Unit tests: **56 passed** in Python 3.12.10 / pytest 9.1.1; process TEMP/TMP was E:\TEMP.
- Python syntax: **7 files** pass py_compile under Python 3.11.9.
- Offline M5 independent check: 28/28 model-split summaries and all 6 paired tests matched saved seed evidence.
- Evidence sidecars checked: 20/20 pass. The copied Codex-review CSV was preserved byte-for-byte in the Git index via a narrow .gitattributes exception.
- Demo frame validation: 28 M5 rows, 100 mapped macros, 39 unmeasured; brace/environment/reference checks pass. pdflatex is unavailable, so no PDF compilation is claimed.
- All 9 literal CLAIM-DEPENDS source lines have matching audit rows.
- Notion child content was updated after correcting the recorded runtime from Python 3.12.8 to verified Python 3.12.10; local hash is recorded in notion_sync.json.
- No values.tex write, external data access, HPC job, RPC/CAR/Parquet scan, or model retraining was performed.

## Recommended review actions

1. Have the two annotators (Vi and BlockChainist Annotator #2) adjudicate the 14 label disagreements and complete `unflagged_swaps_200_for_human.csv` for full Table 3 precision/recall.
2. Reconcile the causal and replay runtime scopes before promoting either cost key.
3. Add matching heuristic/SandWatch implementations or leave those baselines unavailable; never substitute unrelated models.
4. Obtain the missing outcomes/evidence above, then rerun the dry-run mapper and claim audit. Keep values.tex unchanged until the paper owner reviews each claim and scope.
5. Review the curated Drive manifest; upload it separately after review if desired. CAR, full Parquet, HPC runtime trees, and secrets are excluded.

## Files committed in the implementation commit

The following 50 files are in commit **169ffdf07c4ac438f88c508965d23e797345f528**:
- .gitattributes
- research/solana/VERSIONS.md
- research/solana/data/results/step2_e1_real.jsonl
- research/solana/data/results/step2_e1_real.jsonl.sha256
- research/solana/data/results/step3_m5_real.jsonl
- research/solana/data/results/step3_m5_real.jsonl.sha256
- research/solana/jobs/build_paper_values.py
- research/solana/jobs/ingest_m5_v310_results.py
- research/solana/jobs/test_build_paper_values_m5.py
- research/solana/validation/evidence/overnight-closure-20261208/build_closure_reports.py
- research/solana/validation/evidence/overnight-closure-20261208/cost_audit.json
- research/solana/validation/evidence/overnight-closure-20261208/cost_audit.json.sha256
- research/solana/validation/evidence/overnight-closure-20261208/cost_audit.md
- research/solana/validation/evidence/overnight-closure-20261208/cost_audit.md.sha256
- research/solana/validation/evidence/overnight-closure-20261208/demo_render_execution.txt
- research/solana/validation/evidence/overnight-closure-20261208/demo_render_execution.txt.sha256
- research/solana/validation/evidence/overnight-closure-20261208/demo_tex_validation.json
- research/solana/validation/evidence/overnight-closure-20261208/demo_tex_validation.json.sha256
- research/solana/validation/evidence/overnight-closure-20261208/final_validation.txt
- research/solana/validation/evidence/overnight-closure-20261208/final_validation.txt.sha256
- research/solana/validation/evidence/overnight-closure-20261208/git_precommit_checks.txt
- research/solana/validation/evidence/overnight-closure-20261208/git_precommit_checks.txt.sha256
- research/solana/validation/evidence/overnight-closure-20261208/input_codex_review_3class_100_20261208.csv
- research/solana/validation/evidence/overnight-closure-20261208/m5_checkpoint_independent_check.json
- research/solana/validation/evidence/overnight-closure-20261208/m5_checkpoint_independent_check.json.sha256
- research/solana/validation/evidence/overnight-closure-20261208/m5_checkpoint_independent_check.md
- research/solana/validation/evidence/overnight-closure-20261208/m5_checkpoint_independent_check.md.sha256
- research/solana/validation/evidence/overnight-closure-20261208/m5_checkpoint_independent_check.py
- research/solana/validation/evidence/overnight-closure-20261208/m5_v310_ingestion_audit.json
- research/solana/validation/evidence/overnight-closure-20261208/m5_v310_ingestion_audit.json.sha256
- research/solana/validation/evidence/overnight-closure-20261208/mapper_dry_run_after_m5.json
- research/solana/validation/evidence/overnight-closure-20261208/mapper_dry_run_after_m5.json.sha256
- research/solana/validation/evidence/overnight-closure-20261208/mapper_dry_run_before_m5.json
- research/solana/validation/evidence/overnight-closure-20261208/mapper_dry_run_before_m5.json.sha256
- research/solana/validation/evidence/overnight-closure-20261208/mapper_dry_run_execution.txt
- research/solana/validation/evidence/overnight-closure-20261208/mapper_dry_run_execution.txt.sha256
- research/solana/validation/evidence/overnight-closure-20261208/notion_latex_results_page.md
- research/solana/validation/evidence/overnight-closure-20261208/notion_latex_results_page.md.sha256
- research/solana/validation/evidence/overnight-closure-20261208/notion_sync.json
- research/solana/validation/evidence/overnight-closure-20261208/notion_sync.json.sha256
- research/solana/validation/evidence/overnight-closure-20261208/py_compile_results.txt
- research/solana/validation/evidence/overnight-closure-20261208/py_compile_results.txt.sha256
- research/solana/validation/evidence/overnight-closure-20261208/render_demo_from_verified_artifacts.py
- research/solana/validation/evidence/overnight-closure-20261208/step2_inter_rater_audit.json
- research/solana/validation/evidence/overnight-closure-20261208/step2_inter_rater_audit.json.sha256
- research/solana/validation/evidence/overnight-closure-20261208/step2_inter_rater_audit.md
- research/solana/validation/evidence/overnight-closure-20261208/step2_inter_rater_audit.md.sha256
- research/solana/validation/evidence/overnight-closure-20261208/step2_inter_rater_audit.py
- research/solana/validation/evidence/overnight-closure-20261208/test_results.txt
- research/solana/validation/evidence/overnight-closure-20261208/test_results.txt.sha256

The dated handoff and refreshed Drive manifest are added in a follow-up local documentation commit. No GitHub push was performed.