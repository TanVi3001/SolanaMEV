# SolanaMEV offline closure audit — Steps 4–6

Generated UTC: `2026-12-08T13:50:39.829333+00:00`. Scope: Offline metadata/result audit. No network, RPC/CAR fetch, full raw Parquet scan, HPC job, or values.tex write.

## Step 4 — tip share of fees

**UNMEASURED_BLOCKED** for `e2_tip50_est` and `e2_tip50_ci`. The retained panel has 2,426 rows; `tip_share_pct` is nonmissing in 0/2,426. Available tip/fee-named columns: `tip_share_pct`. The closure marks this outcome `UNMEASURED`. The retained 2,426-row hourly panel has tip_share_pct null in every row and has no separate tip-amount or fee-amount columns; the closure marks tip_share_pct UNMEASURED. The numerator/denominator cannot be reconstructed from these retained fields.

## Step 5 — adaptive R1/R3 replay

**UNMEASURED_BLOCKED** for `e3_rand_adapt` and `e3_rep_adapt`. The closure frontier records R1/R3 adaptive outputs as null; neither paper key is in the approved result JSONL. The replay source documents that an adaptive strategy/optimizer is not implemented and R3's targeting/penalty rule is unspecified. The prior replay audit also reports no validated case set for empirical replay. Static rows are not substituted for adaptive values.

## Step 6 — compute budget and mapper

Fresh pinned-runtime mapper dry-run: **145/165** schema-valid result mappings; **0 pending E1 keys**; 20 total pending in groups `{"cost": 8, "e2": 2, "e3": 2, "fp": 8}`. `values.tex` remained unchanged at SHA-256 `5b27501917481ae14635217a49809c82af859e1abeaf1deada56c7529413db55`.

The latest Step 2 union P/R report was independently rerun from its retained annotation inputs; the rerun is byte-identical (SHA-256 `626cf3d596339ab2c7d896604e576a6e9a85c48e3d591d216c19503baa64a899`). Its source hashes match and its eight `paper_keys_pct` values match the approved Step 2 JSONL rows. It records the 299/301 annotation coverage boundary; this mapper coverage is syntactic and does not erase broader validation/ground-truth limits.

| Budget item | Audit disposition |
|---|---|
| `cost_detect_h` | UNMEASURED_BLOCKED: The 503.92-second Step 2 summary is an integrated run (sampling/filtering, extraction, Jito, loss valuation and launchpad analysis); no stage-specific decode/detect timer is recorded. |
| `cost_fetch_h` | UNMEASURED_BLOCKED: No full Tier-A/B fetch wall-time measurement is isolated; the integrated Step 2 elapsed time is not a fetch-only runtime. |
| `cost_fp_1g_h` | UNMEASURED_BLOCKED: No measured trainer run on H200 MIG 1g.18gb is present. |
| `cost_fp_cpu_h` | UNMEASURED_BLOCKED: No measured CPU-only run of the same fingerprint training protocol is present; GPU runtime is not extrapolated. |
| `cost_graph_h` | UNMEASURED_BLOCKED: No isolated temporal-graph construction runtime is recorded. |
| `cost_peak_ram` | UNMEASURED_BLOCKED: No host-process peak RSS / RAM measurement is available; the 6,193.52 MB datum is GPU VRAM and is not host RAM. |
| `cost_total_days` | UNMEASURED_BLOCKED: Full-study CPU wall-time is not measured, and multiple stage-specific costs are missing. |
| `cost_total_days_gpu` | UNMEASURED_BLOCKED: Full-study mixed CPU/GPU wall-time is not measured, and multiple stage-specific costs are missing. |
| `cost_causal_h` | CONFLICT_UNMEASURED: JSONL 1.13 h vs closure 871.07 s (0.24196389 h); scope cannot be reconciled from retained logs. |
| `cost_replay_h` | CONFLICT_UNMEASURED: JSONL 0.2422 h vs closure replay timer 0.38 s (0.00010556 h; closure field 0.0001 h); scope cannot be reconciled. |

`cost_fp_2g_h` remains the sole directly measured listed training cost at 7.9435 GPU-hours, from its recorded M5 H200 MIG 2g run. No CPU/GPU extrapolation was made. The closure runner's Step 4 timer includes work from process start through Step 4; its replay timer covers only R0/replay calculation through frontier output, not full job wall time. Neither scope explains the JSONL hour values without matching scheduler/runtime logs.

## Validation

Pinned runtime: Python 3.11.9. Unit tests: **78/78 PASS** if all four logs below pass; per-suite: detection=51 PASS=True, causal=9 PASS=True, replay=9 PASS=True, jobs=9 PASS=True.

| Evidence path | SHA-256 |
|---|---|
| `research/solana/data/real_hpc_step2_full/hourly_panel_546.jsonl` | `e803657a212ff5ed730e276451d4d70552d10a79fe05882af3bfde4991669056` |
| `research/solana/data/step245_real_out/step4_causal_closure.json` | `c1daa8795e0d7218cff2a646aac7217fd7eb31bfab779715e5aff0dea0ad7fcd` |
| `research/solana/data/step245_real_out/step5_replay_closure.json` | `98d4f368463f7645c4b6910688c7b7d964c3726568fca8a73e0c702f9676f185` |
| `research/solana/data/results/step4_causal_real.jsonl` | `cbc9087369b41e4545a4300f8d32453a4365903f0f5b37f02f675e3c273b221d` |
| `research/solana/data/results/step5_replay_real.jsonl` | `d6a0cec37de2eeff61a4566d5bfe4d78dd02713ff917aa536ce2cf9d8e710587` |
| `research/solana/causal/m4_02_to_06_estimators.py` | `a622a1de30285b23164c458d66dc23fca8d0443937a3d73a81379e933bb7a087` |
| `research/solana/replay/m6_replay_r0_r4.py` | `e46ebfacfda3efa185bf20840c3d0b7b20a71dac7bcb71da2626bf47f0293908` |
| `research/solana/jobs/run_step245_hpc_closure.py` | `69672849fd3bf35f7b6237cbee2c405ad2dbcc1edd87bd131ab71cac5441564d` |
| `research/solana/validation/evidence/step2-4-5-review-20261207/step2-4-5-codex-handoff.md` | `9e9fc46d3c13662ba420567f03a3122b2f27aa4b03418561aa96ba7146318450` |
| `research/solana/validation/evidence/closure-20261208-v2/cost_ledger_audit.json` | `a47bdb063575225fa72edffdcefffd8221773224aa161e9ad425c1685240c757` |
| `research/solana/validation/evidence/closure-20261208-v3/mapper_dry_run.json` | `98dbebfd6a485857b7ee748f8cdbd052c00acc640dccb6266a0b6bbb7bda4f9c` |
| `research/solana/data/real_hpc_step2_full/union_pr_out/step2_union_pr_report.json` | `626cf3d596339ab2c7d896604e576a6e9a85c48e3d591d216c19503baa64a899` |
| `research/solana/validation/evidence/closure-20261208-v3/recomputed-union-pr/step2_union_pr_report.json` | `626cf3d596339ab2c7d896604e576a6e9a85c48e3d591d216c19503baa64a899` |
| `research/solana/data/results/step2_e1_real.jsonl` | `f883e2316bd05f0c21acc737e43d9ed16175028a9b1d794c47ebac0165acdb2c` |
| `research/solana/data/results/step1_step2_real.jsonl` | `ee85e9e4f3818cc3960ddd5463d2e3003708a581a4b5f5a5aa79095457ebb289` |
| `research/solana/data/results/step3_m5_real.jsonl` | `3d006c92943204a592a0126f26ccee561322da056fcfe11dbcbdbd4374eb8d8b` |

## Reproduction

Run from the repository root with the pinned venv. Set `SOLANAMEV_PAPER_ROOT` if the extracted paper directory is at a different path.

```powershell
$py = 'research/solana/environment/.venv/Scripts/python.exe'
& $py research/solana/validation/evidence/closure-20261208-v3/audit_step4_step5_step6.py
& $py research/solana/jobs/build_paper_values.py --report-json research/solana/validation/evidence/closure-20261208-v3/mapper_dry_run.json
```

The four unittest logs record the exact offline discovery commands. No raw block, CAR, or Parquet data is copied into this evidence directory.
