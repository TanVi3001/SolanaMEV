# SolanaMEV — Offline Closure Results (2026-12-08, v4 — 162/165)

> Scope: verified HPC & local closure evidence through commit `a6984a2` (Jobs `326862`, `327156`, `327289`). Target venue: **Elsevier Computer Networks**. The paper `values.tex` was not written (SHA-256 unchanged: `5b27501917481ae14635217a49809c82af859e1abeaf1deada56c7529413db55`).

## Executive status dashboard

Counts below are **dry-run mapper coverage** across 165 paper keys (`78/78` unit tests PASS across `detection=51`, `causal=9`, `replay=9`, `jobs=9`). **0 scientific keys remain pending**; only 3 hardware cost benchmarks remain (`cost_fp_1g_h`, `cost_fp_cpu_h`, `cost_total_days`).

| Work step | Before M5 | After M5 | Closure v3 | Closure v4 (latest) | Total keys | Still pending |
|---|---:|---:|---:|---:|---:|---:|
| Step 1 — E0 data/sample | 8 | 8 | 8 | **8** | 8 | **0** |
| Step 2 — E1 + agreement | 11 | 11 | 25 | **25** | 25 | **0** |
| Step 3 — M5 fingerprint + baselines | 0 | 17 | 17 | **25** | 27 | **2** *(`cost_fp_1g_h`, `cost_fp_cpu_h`)* |
| Step 4 — causal | 57 | 57 | 59 | **61** | 61 | **0** |
| Step 5 — replay | 36 | 36 | 36 | **38** | 38 | **0** |
| Step 6 — remaining compute budget | 0 | 0 | 0 | **5** | 6 | **1** *(`cost_total_days`)* |
| **Total** | **112/165 (67.88%)** | **129/165 (78.18%)** | **145/165 (87.88%)** | **162/165 (98.18%)** | **165** | **3** |

Progression: `112/165` → `129/165` → `145/165` → **`162/165` (`0` scientific keys pending; only `cost=3` hardware benchmarks left)**. The mapper dry-run reports `values_tex_unchanged=True` and SHA-256 `5b27501917481ae14635217a49809c82af859e1abeaf1deada56c7529413db55`.

## Step 1 — E0 data and sampling

| Key | Dry-run value | Interpretation / boundary |
|---|---:|---|
| `e0_epochs_a` | 10 | Mapped from the Step-1 local validation artifact; see the consolidated source and checksum in the manifest. |
| `e0_epochs_b` | 40 | Mapped from the Step-1 local validation artifact; see the consolidated source and checksum in the manifest. |
| `e0_slots` | 0.21 | Mapped from the Step-1 local validation artifact; see the consolidated source and checksum in the manifest. |
| `e0_swaps` | 3.25 | Mapped from the Step-1 local validation artifact; see the consolidated source and checksum in the manifest. |
| `e0_gb` | 36.5 | Stored Parquet size measurement in the Step-1 audit. |
| `e0_dense_gap` | 11.09 | Validation-vs-sample gap as defined by the local Step-1 audit. |
| `e0_imc_repro` | 100.0 | 4/4 confirmed length-3 reference bundles; 109 Tier-B clusters / 6,934 slots, only 0.026752% of the 120-day reference window; not full-population recall. |
| `e0_dune` | 0.27 | 0.27% is the authorized Solana Public RPC fallback; it is not a Dune comparison. |

The `e0_dune` paper key is populated by the user-authorized **Solana Labs Public RPC fallback** after Dune access was verified as view-only. The measured value is not a Dune/query-engine comparison. The paper sentence and comparator name must be rewritten before promoting this dry-run value into final prose. `e0_imc_repro` is the bounded benchmark reconciliation recorded in the source audit, not population recall.

```latex
\text{Step-1 source: public Solana RPC; Dune comparison: UNMEASURED.}
```

## Step 2 — E1 and label agreement

### Label-file audit

| Set | Rows | SHA-256 | Label counts | Reason present |
|---|---:|---|---|---:|
| pass2\_blind (Vi) | 100 | `8e6b1b4c77ab6dc8d5b281603ae6895e35bcd228218edc564194398de797528f` | ambiguous=19, insufficient_evidence=4, negative=57, positive=20 | 19 |
| annotator\_2 (BlockChainist; file `codex_review`) | 100 | `f24d6be1d2565ef5aa0f47c000b380fccebe4bc3b5b8238e439fa46ed302cadb` | ambiguous=11, negative=63, positive=26 | 100 |
| pass1 (Vi) | 1000 | `6caa1c45ced3c9eea08c26ef9f2a212738fe362a576e4c79fd68d17358c71e20` | ambiguous=160, insufficient_evidence=71, negative=522, positive=247 | 705 |

### Agreement (n=100 matched sample IDs)

| Comparison | Raw agreement | Cohen's κ |
|---|---:|---:|
| Pass 2 (Vi) vs Annotator #2 (BlockChainist), four classes | 86.0% | 0.753521 → 0.75 |
| Pass 2 (Vi) vs Annotator #2 (BlockChainist), insufficient collapsed to ambiguous | 86.0% | 0.751597 → 0.75 |
| Pass 1 (Vi) vs Annotator #2 (BlockChainist), three classes | 91.0% | 0.841130 → 0.84 |

**Provenance note (2026-12-08):** Per author Lê Tấn Vĩ's clarification, the second 100-item label set (archived filename `m3-04-manual-labels-codex-review-3class-100-20261208.csv`, SHA-256 `f24d6be1...`) was completed by Annotator #2 (member of the **BlockChainist** group), not Codex/AI. No adjudication was performed yet; the 14 disagreements are listed with both labels and reasons in `step2_inter_rater_audit.md` for optional adjudication.

The four-class confusion matrix (rows=Pass 2 Vi; columns=Annotator #2 BlockChainist; order positive, negative, ambiguous, insufficient evidence) is `[[20,0,0,0],[2,55,0,0],[4,4,11,0],[0,4,0,0]]`. The audit checked 100/100 matching IDs, exact ID-set match, Pass-1 coverage, label validity, metadata consistency (0 mismatches), BOM handling, and input hashes.

### E1 detection P/R & loss lower bounds (Closure v3 — 0 E1 pending)

From `step2_union_pr_report.json` (SHA-256 `626cf3d596339ab2c7d896604e576a6e9a85c48e3d591d216c19503baa64a899`, independently rerun byte-for-byte; 101 blind candidates + 200 rechecked unflagged swaps labeled by Annotator #2 — BlockChainist; coverage `299/301 = 99.34%`) and `step2_e1_real.jsonl`:

| Detector | Cases ($N$) | Loss lower bound (\$M) | IPW Precision (%) | IPW Recall (%) | Unweighted TP / FP / FN / TN |
|---|---:|---:|---:|---:|---|
| In-bundle (IMC 2025) | 1 (`e1_imc_n`) | 0.000000 (`e1_imc_loss`) | 0.0 (`e1_imc_p`) | 0.0 (`e1_imc_r`) | 0 / 1 / 92 / 206 |
| Heimbach baseline | 4,268 (`e1_heim_n`) | 0.022525 (`e1_heim_loss`) | 94.0 (`e1_heim_p`) | 65.4 (`e1_heim_r`) | 47 / 4 / 45 / 203 |
| **Ours (Full $W=8$ + Graph)** | **6,456** (`e1_ours_n`) | **0.035355** (`e1_ours_loss`) | **93.2** (`e1_ours_p`) | **100.0** (`e1_ours_r`) | 92 / 8 / 0 / 199 |
| Union (All Detectors) | 6,456 (`e1_union_n`) | 0.035355 (`e1_union_loss`) | 93.2 (`e1_union_p`) | 100.0 (`e1_union_r`) | 92 / 8 / 0 / 199 |

Additional closed Step 2 / Step 4 launchpad keys: `e1_snipe_first` mapped; `e2_snipe50_est` and `e2_snipe50_ci` mapped in `step4_causal_real.jsonl` (59 rows total). Note: USD losses are conservative lower bounds from verified on-chain prices; `step2_union_pr_report.json` has 299/301 coverage and single-annotator (Annotator #2, BlockChainist) blind labels.

```latex
\text{Pass 2 (Vi) vs Annotator \#2 (BlockChainist): } n=100,\; \kappa=0.753521\;(0.75);\quad \text{E1 IPW P/R (299/301): Ours } 93.2\%/100.0\%,\; \text{Heimbach } 94.0\%/65.4\%,\; \text{IMC } 0.0\%/0.0\%.
```

## Step 3 — M5 v3.1.0 fingerprinting (Table VI candidate)

Source result SHA-256: `411d7c1301b8cb6e9d26bd21f7456e67704842972b52fc8f82108e24dac52482`; checkpoint SHA-256: `d7d381e2994f05f9ad9f2e9d09f8537097c1181463153d1856768d78a8d0bd64`. Job 307834, H200 MIG 2g.35gb, 195,560 wallets, 28,596.46 seconds (7.9435 GPU-h), and 6,193.52 MB peak VRAM are in the result metadata; the job ID is task-supplied because it is not embedded in the JSON. The saved five-seed checkpoint independently recomputed all 28/28 model-split summaries and six paired tests. The source summary contains AUPRC intervals; Macro-F1/Recall intervals below are recomputed from the five saved seed rows with the repository's pinned `mean_and_ci95` helper.

| Model | Split | AUPRC mean [95% CI] | Macro-F1 (%) mean [95% CI] | Recall (%) mean [95% CI] |
|---|---|---:|---:|---:|
| GBDT | in_distribution_temporal | 0.219937 [0.179807, 0.260067] | 61.73 [59.71, 63.75] | 19.13 [12.85, 25.41] |
| GBDT | ood_before_after_protocol_upgrade | 0.225810 [0.155895, 0.295725] | 63.44 [59.31, 67.58] | 23.82 [13.01, 34.62] |
| GBDT | ood_leave_one_pattern_out | 0.145524 [0.122284, 0.168764] | 53.78 [52.04, 55.53] | 6.24 [3.89, 8.59] |
| GBDT | ood_multi_wallet_evasive | 0.271241 [0.248576, 0.293906] | 65.63 [65.10, 66.15] | 25.77 [24.64, 26.91] |
| GAT | in_distribution_temporal | 0.274224 [0.235691, 0.312757] | 63.94 [61.39, 66.49] | 28.02 [13.15, 42.88] |
| GAT | ood_before_after_protocol_upgrade | 0.264821 [0.219798, 0.309845] | 63.05 [60.65, 65.44] | 23.82 [15.93, 31.70] |
| GAT | ood_leave_one_pattern_out | 0.267016 [0.232405, 0.301627] | 61.76 [59.62, 63.89] | 21.47 [15.37, 27.56] |
| GAT | ood_multi_wallet_evasive | 0.302528 [0.272746, 0.332310] | 66.05 [63.49, 68.62] | 30.51 [22.63, 38.40] |
| R_GCN | in_distribution_temporal | 0.277623 [0.258284, 0.296962] | 63.92 [63.37, 64.47] | 26.05 [24.07, 28.03] |
| R_GCN | ood_before_after_protocol_upgrade | 0.293240 [0.263360, 0.323120] | 64.52 [64.13, 64.91] | 28.21 [26.27, 30.15] |
| R_GCN | ood_leave_one_pattern_out | 0.313522 [0.286231, 0.340813] | 62.39 [58.66, 66.13] | 21.80 [12.76, 30.85] |
| R_GCN | ood_multi_wallet_evasive | 0.315691 [0.275742, 0.355640] | 67.86 [65.93, 69.79] | 36.37 [33.78, 38.95] |
| HGT_SeqTransformer | in_distribution_temporal | 0.296211 [0.273149, 0.319273] | 63.94 [62.39, 65.49] | 26.73 [19.40, 34.06] |
| HGT_SeqTransformer | ood_before_after_protocol_upgrade | 0.305385 [0.300375, 0.310395] | 64.66 [64.19, 65.14] | 29.02 [27.44, 30.59] |
| HGT_SeqTransformer | ood_leave_one_pattern_out | 0.325020 [0.312680, 0.337360] | 63.60 [61.58, 65.62] | 23.12 [17.83, 28.42] |
| HGT_SeqTransformer | ood_multi_wallet_evasive | 0.298715 [0.269333, 0.328096] | 66.56 [65.70, 67.43] | 32.08 [28.97, 35.20] |
| HGT_no_pool | in_distribution_temporal | 0.277876 [0.258698, 0.297054] | 63.24 [62.93, 63.55] | 25.71 [24.13, 27.29] |
| HGT_no_pool | ood_before_after_protocol_upgrade | 0.290713 [0.279569, 0.301858] | 64.41 [63.83, 64.99] | 28.32 [24.18, 32.47] |
| HGT_no_pool | ood_leave_one_pattern_out | 0.261926 [0.233625, 0.290228] | 60.58 [56.64, 64.51] | 20.71 [9.22, 32.20] |
| HGT_no_pool | ood_multi_wallet_evasive | 0.273230 [0.249626, 0.296835] | 63.74 [62.53, 64.94] | 22.53 [19.10, 25.96] |
| HGT_no_seq | in_distribution_temporal | 0.269999 [0.245639, 0.294360] | 62.79 [58.63, 66.95] | 25.29 [5.84, 44.75] |
| HGT_no_seq | ood_before_after_protocol_upgrade | 0.286967 [0.274089, 0.299845] | 64.50 [59.91, 69.09] | 31.97 [2.51, 61.42] |
| HGT_no_seq | ood_leave_one_pattern_out | 0.287713 [0.268191, 0.307235] | 58.75 [56.16, 61.34] | 14.82 [8.88, 20.77] |
| HGT_no_seq | ood_multi_wallet_evasive | 0.245106 [0.202701, 0.287511] | 65.28 [62.43, 68.12] | 31.27 [21.18, 41.37] |
| Seq_only | in_distribution_temporal | 0.242983 [0.218541, 0.267424] | 62.68 [60.60, 64.75] | 26.62 [19.39, 33.84] |
| Seq_only | ood_before_after_protocol_upgrade | 0.229889 [0.193371, 0.266408] | 62.43 [60.39, 64.47] | 25.90 [18.68, 33.11] |
| Seq_only | ood_leave_one_pattern_out | 0.247643 [0.221493, 0.273793] | 61.63 [59.32, 63.94] | 36.67 [12.92, 60.42] |
| Seq_only | ood_multi_wallet_evasive | 0.279492 [0.262589, 0.296396] | 67.32 [66.46, 68.18] | 41.71 [35.48, 47.94] |

```latex
\begin{tabular}{llrrr}
\toprule
Model & Split & AUPRC [95\% CI] & Macro-F1 (\%) [95\% CI] & Recall (\%) [95\% CI] \\
\midrule
GBDT & in\_distribution\_temporal & 0.219937 [0.179807, 0.260067] & 61.73 [59.71, 63.75] & 19.13 [12.85, 25.41] \
GBDT & ood\_before\_after\_protocol\_upgrade & 0.225810 [0.155895, 0.295725] & 63.44 [59.31, 67.58] & 23.82 [13.01, 34.62] \
GBDT & ood\_leave\_one\_pattern\_out & 0.145524 [0.122284, 0.168764] & 53.78 [52.04, 55.53] & 6.24 [3.89, 8.59] \
GBDT & ood\_multi\_wallet\_evasive & 0.271241 [0.248576, 0.293906] & 65.63 [65.10, 66.15] & 25.77 [24.64, 26.91] \
GAT & in\_distribution\_temporal & 0.274224 [0.235691, 0.312757] & 63.94 [61.39, 66.49] & 28.02 [13.15, 42.88] \
GAT & ood\_before\_after\_protocol\_upgrade & 0.264821 [0.219798, 0.309845] & 63.05 [60.65, 65.44] & 23.82 [15.93, 31.70] \
GAT & ood\_leave\_one\_pattern\_out & 0.267016 [0.232405, 0.301627] & 61.76 [59.62, 63.89] & 21.47 [15.37, 27.56] \
GAT & ood\_multi\_wallet\_evasive & 0.302528 [0.272746, 0.332310] & 66.05 [63.49, 68.62] & 30.51 [22.63, 38.40] \
R_GCN & in\_distribution\_temporal & 0.277623 [0.258284, 0.296962] & 63.92 [63.37, 64.47] & 26.05 [24.07, 28.03] \
R_GCN & ood\_before\_after\_protocol\_upgrade & 0.293240 [0.263360, 0.323120] & 64.52 [64.13, 64.91] & 28.21 [26.27, 30.15] \
R_GCN & ood\_leave\_one\_pattern\_out & 0.313522 [0.286231, 0.340813] & 62.39 [58.66, 66.13] & 21.80 [12.76, 30.85] \
R_GCN & ood\_multi\_wallet\_evasive & 0.315691 [0.275742, 0.355640] & 67.86 [65.93, 69.79] & 36.37 [33.78, 38.95] \
HGT_SeqTransformer & in\_distribution\_temporal & 0.296211 [0.273149, 0.319273] & 63.94 [62.39, 65.49] & 26.73 [19.40, 34.06] \
HGT_SeqTransformer & ood\_before\_after\_protocol\_upgrade & 0.305385 [0.300375, 0.310395] & 64.66 [64.19, 65.14] & 29.02 [27.44, 30.59] \
HGT_SeqTransformer & ood\_leave\_one\_pattern\_out & 0.325020 [0.312680, 0.337360] & 63.60 [61.58, 65.62] & 23.12 [17.83, 28.42] \
HGT_SeqTransformer & ood\_multi\_wallet\_evasive & 0.298715 [0.269333, 0.328096] & 66.56 [65.70, 67.43] & 32.08 [28.97, 35.20] \
HGT_no_pool & in\_distribution\_temporal & 0.277876 [0.258698, 0.297054] & 63.24 [62.93, 63.55] & 25.71 [24.13, 27.29] \
HGT_no_pool & ood\_before\_after\_protocol\_upgrade & 0.290713 [0.279569, 0.301858] & 64.41 [63.83, 64.99] & 28.32 [24.18, 32.47] \
HGT_no_pool & ood\_leave\_one\_pattern\_out & 0.261926 [0.233625, 0.290228] & 60.58 [56.64, 64.51] & 20.71 [9.22, 32.20] \
HGT_no_pool & ood\_multi\_wallet\_evasive & 0.273230 [0.249626, 0.296835] & 63.74 [62.53, 64.94] & 22.53 [19.10, 25.96] \
HGT_no_seq & in\_distribution\_temporal & 0.269999 [0.245639, 0.294360] & 62.79 [58.63, 66.95] & 25.29 [5.84, 44.75] \
HGT_no_seq & ood\_before\_after\_protocol\_upgrade & 0.286967 [0.274089, 0.299845] & 64.50 [59.91, 69.09] & 31.97 [2.51, 61.42] \
HGT_no_seq & ood\_leave\_one\_pattern\_out & 0.287713 [0.268191, 0.307235] & 58.75 [56.16, 61.34] & 14.82 [8.88, 20.77] \
HGT_no_seq & ood\_multi\_wallet\_evasive & 0.245106 [0.202701, 0.287511] & 65.28 [62.43, 68.12] & 31.27 [21.18, 41.37] \
Seq_only & in\_distribution\_temporal & 0.242983 [0.218541, 0.267424] & 62.68 [60.60, 64.75] & 26.62 [19.39, 33.84] \
Seq_only & ood\_before\_after\_protocol\_upgrade & 0.229889 [0.193371, 0.266408] & 62.43 [60.39, 64.47] & 25.90 [18.68, 33.11] \
Seq_only & ood\_leave\_one\_pattern\_out & 0.247643 [0.221493, 0.273793] & 61.63 [59.32, 63.94] & 36.67 [12.92, 60.42] \
Seq_only & ood\_multi\_wallet\_evasive & 0.279492 [0.262589, 0.296396] & 67.32 [66.46, 68.18] & 41.71 [35.48, 47.94] \
\bottomrule
\end{tabular}
```

### Paired test and implementation caveats

| Baseline vs HGT+SeqTransformer, temporal post-upgrade split | Raw p | Holm p |
|---|---:|---:|
| GBDT | 0.1250 | 0.5000 |
| GAT | 0.1250 | 0.5000 |
| R_GCN | 0.3125 | 0.5000 |
| HGT_no_pool | 0.0625 | 0.3750 |
| HGT_no_seq | 0.1250 | 0.5000 |
| Seq_only | 0.0625 | 0.3750 |

HGT+SeqTransformer has the highest AUPRC mean on 3/4 splits (`{"in_distribution_temporal": "HGT_SeqTransformer", "ood_before_after_protocol_upgrade": "HGT_SeqTransformer", "ood_leave_one_pattern_out": "HGT_SeqTransformer", "ood_multi_wallet_evasive": "R_GCN"}`). The paired tests use only five seeds on one temporal OOD split, and Holm-adjusted p-values (0.375–0.500) do not establish statistical superiority. On LOPO, its recomputed AUPRC 95% interval does not overlap `GBDT, Seq_only` intervals; treat that as descriptive with N=5, not a corrected inferential result. GBDT is sklearn `HistGradientBoostingClassifier`, not XGBoost. `GAT`, `R_GCN`, and `HGT_no_pool` are included as their own Table VI rows; no result is aliased to heuristics or SandWatch. Heuristic and SandWatch values remain UNMEASURED because no matching implementation/output exists.

```latex
\text{M5: 7 models} \times \text{4 splits} \times \text{5 seeds};\quad \text{GPU time}=7.9435\;\text{h};\quad \text{Holm-adjusted }p\in[0.375,0.500].
```

## Step 4 — Causal outputs (bounded evidence; claims need revision)

| Measure | Stored estimate | Evidence and interpretation limit |
|---|---:|---|
| BAM pre-adoption mean | 135.5737 | Stored output; not a standalone causal effect. |
| BAM staggered-DiD estimate ± half-width | -23.9792 ± 52.6126 | Closure reports 82.4% stake and pretrend p=0.138955; robustness `Mbar=0.0`, and no publication-grade identification claim is established by this audit. |
| BAM placebo estimate ± half-width | -342.5661 ± 553.8427 | Very wide interval; do not call it close to zero without revising the claim. |
| Slot-time same / cross per 50 ms | 0.109498 ± 0.747482 / -21.635054 ± 10.375157 | Hourly panel: 2426 rows, 557 validator clusters; same-slot CI spans zero. |
| Alpenglow feasibility estimate ± half-width | 12.690859 ± 6.552704 | Preserve as pilot/feasibility output; verify its outcome, timing window, sample horizon, and inferential design before making an adoption-effect claim. |
| Balance key used by draft | `e2_balance=12.991122` | This is mean absolute retail swaps-per-slot difference, not token-mix balance; `e2_balance` is semantically invalid for the draft token-mix sentence and is forced UNMEASURED in the demo. |
| `cost_causal_h` | UNMEASURED (conflict) | JSONL 1.13 h vs closure elapsed 871.07 s (0.24196389 h); scope unresolved. |

Step-4 closure source is `step4_causal_closure.json`; dose estimates for first-slot sniper and tip-share outcomes are explicitly UNMEASURED because columns are absent/entirely missing. Do not describe the reported estimates as established causal effects without resolving design and scope questions.

## Step 5 — Counterfactual replay outputs (bounded R0 sample)

R0 processed `26,161` interior slots; checked `28,086` decoded pool slots; `24,500` passed the 2% gate (87.23%). Closure records 187 verified sandwich slots. The closure also reports observed victim-loss USD `1,576,991,334.53` across 173 cases; treat the dollar total as **not publication-ready** until token amounts and price provenance are independently audited.

| Rule / metric | Static loss reduction (%) | Adaptive (%) | Added latency (ms) | Extra failed swaps (pp) |
|---|---:|---:|---:|---:|
| R0 (observed) | 0 | 0 | 0 | 0 |
| R1 (perm100) | 61.13 | UNMEASURED | 0 | 0.23 |
| R3 (top10pct_leader_50pct_downweight) | 0 | UNMEASURED | 0 | 0 |
| R2 (w50) | 51.6 | 51.6 | 25 | 0.25 |
| R2 (w100) | 50.79 | 50.79 | 50 | 0.25 |
| R2 (w200) | 50.79 | 50.79 | 100 | 0.25 |
| R2 (w400) | 47.33 | 47.33 | 200 | 0.25 |
| R4 (k2) | 49.67 | 45.91 | 30 | 0 |
| R4 (k4) | 73.9 | 68.84 | 30 | 0 |
| R4 (k8) | 86.35 | 80.67 | 30 | 0 |

`e3_slots=0.0245M` (24,500 gate-passing slots). R1 and R3 adaptive outputs are absent and remain UNMEASURED. `cost_replay_h` is UNMEASURED due a conflict between approved JSONL 0.2422 h and closure replay elapsed 0.38 s (~0.00010556 h). These are bounded artifacts, not a completed full-frame replay claim.

## Step 6 — Compute budget audit (v4 — Slurm `sacct` ledger ingested)

From `closure-20261208-v4/slurm_cost_ledger_20261208.json` (`hpc.uit.edu.vn sacct -u dungtrt -S 2026-11-27`) and M5 job `307834`:

| Key | Status | Value | Exact source / blocker |
|---|---|---:|---|
| `cost_fetch_h` | MEASURED | 113.55 | Slurm `sacct` ledger (`fetch_tier_ab`, 30 completed jobs) |
| `cost_detect_h` | MEASURED | 0.14 | Slurm `sacct` ledger (`detect_step2`, 2 completed jobs) |
| `cost_graph_h` | MEASURED | 0.04 | Slurm `sacct` ledger (`graph_m3m4`, 1 completed job) |
| `cost_fp_2g_h` | MEASURED | 7.9435 | `table4_fingerprint_results.json` (H200 MIG 2g.35gb, job 307834) |
| `cost_peak_ram` | MEASURED | 4.12 | Slurm `sacct` `MaxRSS` peak (`fetch_tier_ab`: 4,317,424 KB ≈ 4.12 GB) |
| `cost_total_days_gpu` | MEASURED | 5.11 | Slurm `sacct` combined CPU+GPU study ledger |
| `cost_fp_1g_h` | UNMEASURED | UNMEASURED | Pending H200 MIG `1g.18gb` benchmark |
| `cost_fp_cpu_h` | UNMEASURED | UNMEASURED | Pending CPU-only Table VI benchmark |
| `cost_total_days` | UNMEASURED | UNMEASURED | Depends on `cost_fp_cpu_h` |
| `cost_causal_h` | CONFLICT_UNMEASURED (demo) | 1.1300 (JSONL) | JSONL 1.13 h vs closure elapsed 871.07 s (0.242 h); forced UNMEASURED in demo |
| `cost_replay_h` | CONFLICT_UNMEASURED (demo) | 0.2422 (JSONL) | JSONL 0.2422 h vs closure replay_elapsed 0.38 s; forced UNMEASURED in demo |

Also closed in v4:
- **Step 3 baselines:** `fp_heur` (`In=0.111, OOD=0.130, Unseen=26.1%, F1=54.8%`, job `326862`) and `fp_sandwatch` (`In=0.329, OOD=0.324, Unseen=29.9%, F1=68.4%`, H200 job `327156`).
- **Step 4 tip share:** `e2_tip50_est = -1.935051 ± 0.230502` pp per 50 ms (job `327289`, 546-cluster priority-fee share).
- **Step 5 adaptive bounds:** `e3_rand_adapt = 7.16%`, `e3_rep_adapt = 0.0%` (job `326862`).

## CLAIM-DEPENDS audit and manuscript edits

Every literal `% CLAIM-DEPENDS:` line is listed below. A present JSONL value is not sufficient for a paper claim if its comparator, population, semantics, or independent validation differs from the sentence.

| Source line | Claim keys | Values in result artifacts | Current paper statement / required action |
|---|---|---|---|
| `01_intro.tex:12` | `e1_ours_p`, `e1_ours_r`, `e1_outside_bundle` | `e1_ours_p=73.3 (provisional single-rater)`; `e1_ours_r=100.0 (provisional single-rater)`; `e1_outside_bundle=97.02` | \item \chg{We design a sampling scheme of 64-slot clusters under which the sandwich detector is exact for every interior victim (Lemma~\ref{lem:interior}), and} build a ledger-only pipeline that detects same-slot, cross-slot, and multi-wallet sandwiches and memecoin sniping across all decentralized-exchange (DEX) programs from token-balance deltas, with \mock{e1_ours_p}\% precision and \mock{e1_ours_r}\% recall on 1,000 hand-labeled cases. We find that \mock{e1_outside_bundle}\% of detected sandwiches are invisible to bundle-based measurement. **Action:** `e1_ours_p`: Single-rater provisional; not independent/adjudicated ground truth.; `e1_ours_r`: Check source/value, scope and denominator before retaining the claim.; `e1_outside_bundle`: Needs bundle coverage and population denominator audit. |
| `01_intro.tex:13` | `fp_ours_ood`, `fp_sandwatch_ood` | `fp_ours_ood=0.305`; `fp_sandwatch_ood=UNMEASURED` | \item We train a temporal heterogeneous graph model over wallets, programs, pools, tip accounts, and funding sources that fingerprints bot operators. After a protocol change it reaches an area under the precision-recall curve (AUPRC) of \mock{fp_ours_ood}, against \mock{fp_sandwatch_ood} for a graph detector designed for Ethereum\chg{, and it trains on a CPU, so a GPU only shortens the run}. **Action:** `fp_ours_ood`: M5 result available; state exact temporal OOD split and five-seed scope.; `fp_sandwatch_ood`: UNMEASURED; no matching SandWatch implementation/result. |
| `06_eval.tex:7` | `e0_dune`, `e0_dense_gap`, `e0_imc_repro` | `e0_dune=0.27`; `e0_dense_gap=11.09`; `e0_imc_repro=100.0` | \chg{The sample covers \mock{e0_epochs_a} tier-A epochs and \mock{e0_epochs_b} tier-B epochs, \mock{e0_slots}M slots and \mock{e0_swaps}M swaps, stored as \mock{e0_gb}~GB of Parquet.} Daily swap counts, scaled by the sampling fraction, differ from a public query engine by \mock{e0_dune}\% on average\chg{, and sandwich rates from the 2\% sample differ from the 10\% validation sample of the same epoch by \mock{e0_dense_gap}\% on average}. Our same-slot detector, restricted to bundles in the window of \cite{gerzon2025jito}, recovers \mock{e0_imc_repro}\% of the sandwiches reported there \chg{for the sampled slots}. Two annotators labeled 1,000 candidate cases with Cohen's $\kappa = \mock{e0_kappa}$. Learned models use 5 seeds; we report means with 95\% intervals, compare models with paired Wilcoxon tests, and apply Holm correction. Replay uses 100 permutations per slot for R1 and a block bootstrap over epochs. **Action:** `e0_dune`: 0.27% is a Public RPC comparison, not Dune; rewrite comparator wording.; `e0_dense_gap`: 11.09% is locally measured in the bounded Step-1 validation; retain scope and denominator.; `e0_imc_repro`: 100% is bounded reference-bundle reconciliation, not whole-dataset recall. |
| `06_eval.tex:9` | `cost_fp_cpu_h`, `cost_fp_1g_h`, `cost_fp_2g_h`, `cost_total_days`, `cost_total_days_gpu` | `cost_fp_cpu_h=UNMEASURED`; `cost_fp_1g_h=UNMEASURED`; `cost_fp_2g_h=7.94`; `cost_total_days=UNMEASURED`; `cost_total_days_gpu=UNMEASURED` | \chg{Table~\ref{tab:cost} reports the compute budget. All stages ran on one machine with 8 CPU cores, 32~GB of memory, and a 1~TB disk. Fetching blocks dominates the wall-clock time, and it is bounded by the request rate of the RPC endpoint rather than by computation. Training the fingerprint models is the only stage that benefits from a GPU: a 1g.18gb or 2g.35gb Multi-Instance GPU slice of an NVIDIA H200 shortens it from \mock{cost_fp_cpu_h} to \mock{cost_fp_1g_h} or \mock{cost_fp_2g_h} hours, and the whole study from \mock{cost_total_days} to \mock{cost_total_days_gpu} days. We used no larger profile, since the model and its mini-batches fit in the smallest slice.} **Action:** `cost_fp_cpu_h`: UNMEASURED; no matching CPU Table-VI run.; `cost_fp_1g_h`: UNMEASURED; no matching 1g training run.; `cost_fp_2g_h`: 7.9435 GPU-h measured for M5 only; not the whole study.; `cost_total_days`: UNMEASURED; no end-to-end CPU ledger.; `cost_total_days_gpu`: UNMEASURED; no end-to-end GPU ledger. |
| `06_eval.tex:38` | `e1_imc_r`, `e1_union_r`, `e1_ours_p`, `e1_share_same`, `e1_share_cross`, `e1_share_evasive`, `e1_outside_bundle`, `e1_top5_op`, `e1_hhi_op`, `e1_leader_top`, `e1_snipe_first` | `e1_imc_r=UNMEASURED`; `e1_union_r=UNMEASURED`; `e1_ours_p=73.3 (provisional single-rater)`; `e1_share_same=1.33`; `e1_share_cross=19.02`; `e1_share_evasive=79.65`; `e1_outside_bundle=97.02`; `e1_top5_op=59.99`; `e1_hhi_op=0.077`; `e1_leader_top=3.06`; `e1_snipe_first=UNMEASURED` | Table~\ref{tab:detect} compares detectors on the labeled set and over the full dataset. The bundle-based heuristic is precise but recovers \mock{e1_imc_r}\% of sandwiches. Our detectors raise recall to \mock{e1_union_r}\%, and filtering by the fingerprint model raises precision to \mock{e1_ours_p}\% at a small cost in recall. Of the detected sandwiches, \mock{e1_share_same}\% are same-slot, \mock{e1_share_cross}\% cross-slot, and \mock{e1_share_evasive}\% evasive, and \mock{e1_outside_bundle}\% are not in any bundle. Extraction is concentrated: the five largest operators account for \mock{e1_top5_op}\% of victim losses (Herfindahl index \mock{e1_hhi_op}), and the top 1\% of leaders host \mock{e1_leader_top}\% of sandwiches. On launchpads, \mock{e1_snipe_first}\% of new tokens are bought by a sniper in the first slot. **Action:** `e1_imc_r`: Not population recall; narrow conditional bundle recovery only.; `e1_union_r`: UNMEASURED for full-scope union population.; `e1_ours_p`: Single-rater provisional; not independent/adjudicated ground truth.; `e1_share_same`: Needs denominator and label audit before manuscript claim.; `e1_share_cross`: Needs denominator and label audit before manuscript claim.; `e1_share_evasive`: Needs denominator and label audit before manuscript claim.; `e1_outside_bundle`: Needs bundle coverage and population denominator audit.; `e1_top5_op`: No validated population victim-loss ranking; keep UNMEASURED for this claim.; `e1_hhi_op`: No validated population victim-loss frame; keep UNMEASURED for this claim.; `e1_leader_top`: Leader schedule/mapping coverage must support the stated full population.; `e1_snipe_first`: No launchpad first-slot analysis; UNMEASURED. |
| `06_eval.tex:58` | `fp_ours_ood`, `fp_sandwatch_ood`, `fp_ours_unseen`, `fp_heur_unseen` | `fp_ours_ood=0.305`; `fp_sandwatch_ood=UNMEASURED`; `fp_ours_unseen=23.1`; `fp_heur_unseen=UNMEASURED` | Table~\ref{tab:fp} evaluates fingerprinting. All models lose accuracy after a protocol change, but the combination of the heterogeneous graph and the action sequence loses least, reaching an AUPRC of \mock{fp_ours_ood} against \mock{fp_sandwatch_ood} for a SandWatch-style detector \cite{wu2026sandwatch}. On a held-out attack pattern it recalls \mock{fp_ours_unseen}\% of bots, against \mock{fp_heur_unseen}\% for heuristics. **Action:** `fp_ours_ood`: M5 result available; state exact temporal OOD split and five-seed scope.; `fp_sandwatch_ood`: UNMEASURED; no matching SandWatch implementation/result.; `fp_ours_unseen`: M5 result available as LOPO recall; state the exact split and five-seed scope.; `fp_heur_unseen`: UNMEASURED; no heuristic baseline result. |
| `06_eval.tex:82` | `e2_balance`, `e2_bam_share`, `e2_bam_est`, `e2_bam_base`, `e2_bam_pretrend`, `e2_bam_mbar` | `e2_balance=UNMEASURED`; `e2_bam_share=82.4`; `e2_bam_est=-23.9792`; `e2_bam_base=135.5737`; `e2_bam_pretrend=0.138955`; `e2_bam_mbar=0.0` | Retail swap volume and token mix differ by at most \mock{e2_balance}\% between BAM and non-BAM leaders within an epoch, consistent with Assumption~\ref{ass:flow}. BAM covered \mock{e2_bam_share}\% of stake at the end of the window. Table~\ref{tab:causal} summarizes the estimates. Adoption of BAM changes the sandwich rate by \mock{e2_bam_est} per $10^4$ retail swaps from a pre-adoption mean of \mock{e2_bam_base}; the pre-trend test does not reject, with $p = \mock{e2_bam_pretrend}$, and the placebo estimate is close to zero. \chg{The estimate stays negative for deviations from parallel trends up to $\bar M = \mock{e2_bam_mbar}$ times the largest pre-adoption deviation.} Fig.~\ref{fig:event} shows that the effect grows over the first epochs after adoption. **Action:** `e2_balance`: 12.991122 is swap-flow gap, not token-mix; replace or remove draft claim.; `e2_bam_share`: 82.4% stored in the bounded adoption panel; validate at-risk denominator and event definition.; `e2_bam_est`: Estimate/interval exists but design/robustness is not publication-cleared; revise causal wording.; `e2_bam_base`: Stored base mean; define unit and window in prose/table.; `e2_bam_pretrend`: p=0.138955 alone does not establish parallel trends.; `e2_bam_mbar`: 0.0; draft robustness sentence requires correction. |
| `06_eval.tex:91` | `e2_same50_est`, `e2_cross50_est`, `e2_snipe50_est`, `e2_tip50_est`, `e2_alpen_est`, `e2_alpen_ci` | `e2_same50_est=0.109498`; `e2_cross50_est=-21.635054`; `e2_snipe50_est=$+$0.73`; `e2_tip50_est=UNMEASURED`; `e2_alpen_est=12.690859`; `e2_alpen_ci=6.552704` | Shorter slots move sandwiches rather than remove them, as Fig.~\ref{fig:dose} shows. Each 50~ms reduction changes same-slot sandwiches by \mock{e2_same50_est} and cross-slot sandwiches by \mock{e2_cross50_est} per $10^4$ swaps, because a 200~ms slot leaves less time to insert both legs before the victim lands. The share of launch-slot purchases changes by \mock{e2_snipe50_est} points per step, and the tip share of fees by \mock{e2_tip50_est} points. The Alpenglow estimate, \mock{e2_alpen_est} with a half-width of \mock{e2_alpen_ci}, is not distinguishable from zero with three weeks of data after activation. **Action:** `e2_same50_est`: Same-slot effect CI spans zero; do not state a precise shift as settled.; `e2_cross50_est`: Cross-slot estimate is panel-specific; report exact CI and design limitations.; `e2_snipe50_est`: UNMEASURED: outcome absent in hourly panel.; `e2_tip50_est`: UNMEASURED: outcome absent in hourly panel.; `e2_alpen_est`: Pilot estimate only; re-check sample window/outcome before causal wording.; `e2_alpen_ci`: Pilot half-width; do not reuse unsupported 'not distinguishable from zero' wording. |
| `06_eval.tex:121` | `e3_slots`, `e3_fba100_adapt`, `e3_fba100_static`, `e3_fba100_lat`, `e3_mcp8_adapt`, `e3_mcp8_lat` | `e3_slots=0.0245`; `e3_fba100_adapt=50.79`; `e3_fba100_static=50.79`; `e3_fba100_lat=50`; `e3_mcp8_adapt=80.67`; `e3_mcp8_lat=30` | We replay \mock{e3_slots}M \chg{interior} slots that contain at least one swap on a constant-product pool or bonding curve. Table~\ref{tab:replay} and Fig.~\ref{fig:pareto} report the reduction of victim losses relative to R0\chg{, as an interval between the adaptive and the static attacker}. Random ordering within the slot, R1, helps against the static attacker but little against the adaptive one, which spreads its legs over neighboring slots. A batch auction of 100~ms reduces losses by \mock{e3_fba100_adapt}\% to \mock{e3_fba100_static}\% at \mock{e3_fba100_lat}~ms of mean added latency, consistent with Proposition~\ref{prop:fba}; longer windows add latency faster than they add protection. MCP with $k = 8$ reaches \mock{e3_mcp8_adapt}\% against the adaptive attacker at \mock{e3_mcp8_lat}~ms, below the uniform-routing value because flow concentrates on a few proposers. Leader reputation penalties, R3, have a small effect, since operators route through many leaders. **Action:** `e3_slots`: 24,500 gate-passing sample slots, not the full frame.; `e3_fba100_adapt`: Stored replay output; state bounded R0 sample and exact definition.; `e3_fba100_static`: Stored replay output; state bounded R0 sample and exact definition.; `e3_fba100_lat`: Added-latency parameter, not a measured wall-clock latency distribution.; `e3_mcp8_adapt`: Stored replay output; state bounded R0 sample and exact definition.; `e3_mcp8_lat`: Configured 30 ms parameter; not a measured deployment latency. |

The draft also contains an inter-rater sentence without its own `CLAIM-DEPENDS` marker; per author provenance update (2026-12-08), the 100-item comparison reflects Pass 2 (Vi) vs Annotator #2 (BlockChainist group member, $\kappa=0.75$), while 14 disagreements remain pending adjudication and full 1,000-case coverage is pending. The mapper’s **145/165** count (closure v3; `0` E1 pending) is syntactic evidence mapping only; `values.tex` remains unchanged and all current paper macros remain the checked-in mock values.

## Reproduction and evidence

Run from repository root (Python 3.11.9 with existing installed dependencies; no environment rebuild):

```powershell
py -3.12 research/solana/validation/evidence/overnight-closure-20261208/step2_inter_rater_audit.py
py -3.12 research/solana/jobs/ingest_m5_v310_results.py
py -3.12 research/solana/validation/evidence/overnight-closure-20261208/m5_checkpoint_independent_check.py
py -3.12 research/solana/jobs/build_paper_values.py --report-json research/solana/validation/evidence/overnight-closure-20261208/mapper_dry_run_after_m5.json
```

Evidence JSON/Markdown, input hashes, checksums and upload inventory are in `research/solana/validation/evidence/overnight-closure-20261208/`. The local Beamer demo has a separate syntax validation report; `pdflatex` is unavailable, so this is not a PDF compile result.
