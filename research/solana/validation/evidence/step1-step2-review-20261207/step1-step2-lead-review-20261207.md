# Step 1–2 lead review handoff — 2026-12-07

**Base audit implementation commit:** `82a9ea4fe0c453bdc8620af4d838681ef39540b0`
**M3-04 acceptance-gate commit:** `5267238bb938cfef8c560cf0d15dbcc2c5b9f777`
**Portable Step-2 evidence commit:** `aa84edcc7de43cf40e512acb772f6e072ce311a7`
**Range-audit, remote verification & Public RPC Step-1 closure:** supersedes `6873af0` / `b9432e3` / `13dc735` (closes final Step-1 key `e0_dune = 0.27%` via user-authorized 3-window Solana Labs Public RPC fallback after confirming `@tanvi_3001` Dune account is Free View-only).
**Scope:** evidence audit, report generation, mapper dry-run only; no `.tex`/`values.tex` write, no HPC Slurm mutation, no RPC/CAR collection.
**Disposition:** Step 1 now reaches **8/8 verified paper keys (100% within authorized scope)** (`e0_epochs_a`, `e0_epochs_b`, `e0_slots`, `e0_swaps`, `e0_gb`, `e0_dense_gap`, `e0_imc_repro`, `e0_dune`), with explicit reminder to update `06_eval.tex:7` `"from a public query engine"` to `"from independent public Solana RPC block verification"` before `--write`. Step 2 remains partial pending independent second-annotator labels/adjudication and unmeasured `e1_*` estimands.

## 1. Step 1 evidence

- Source checksum audit: **7/7 PASS**.
- **Tier-A (`plan_sha256 = 18053a7008566edb8db4813683481090d781ad2ee004192a4a9e1f580dd5aa04` — bit-exact SHA-256 match via `--unit-slots 5000`):** `39/39` ranges matched across `10` event epochs; `180,000` exact requested slots (`0` intra-tier overlap) = `179,783` present blocks + `217` skipped slots; `179,311` swap-bearing slots (`m3_01.slots_scanned`) + `472` zero-swap present blocks (`217 + 472 = 689` **reconciled 100% exactly**); `2,782,623` eligible swaps (`75,656,434` transactions; `0` fetch/parse errors; `0` duplicate signatures across `39/39` `qc.json`); `195` finalized `.parquet` files on Kaggle `w1..w10` = **`34,254,128,736` bytes (`31.9016 GiB` / `34.2541 GB` SI)**.
- **Tier-B (`plan_sha256 = f6038f687cc12bf1b0bc45a5644a9b514a71deeabc6f97f7098e4e1f7804c2c2` — bit-exact SHA-256 match via `--unit-slots 64`):** `546/560` finalized ranges matched across `40` epochs (`14` planned ranges absent from finalized M3 output); `34,944` exact requested slots (`0` intra-tier overlap) = `34,889` present blocks + `55` skipped slots; `34,758` swap-bearing slots (`m3_01.slots_scanned`) + `131` zero-swap present blocks (`55 + 131 = 186` **reconciled 100% exactly**); `464,140` eligible swaps (`11,123,903` transactions; `0` fetch/parse errors; `0` duplicate signatures across `546/546` `qc.json`); `2,730` finalized `.parquet` files on HPC-UIT = **`4,908,400,720` bytes (`4.5713 GiB` / `4.9084 GB` SI)**.
- **Cross-tier deduplication proof (`epoch 1036`, sole shared epoch):** exact slot overlap between the `4` Tier-A `e1036` ranges (`[447767000, 447777000)`, `[447977000, 447984000)`) and the `13` Tier-B `e1036` 64-slot clusters (`[447587904, 447936512)`) is **`0` slots**. Therefore all `585` finalized ranges are pairwise disjoint with `0` duplicate signatures:
  - **Combined unique slots (`e0_slots`):** `214,944` requested (`214,672` present / `214,069` swap-bearing) — all three round to **`0.21`M**.
  - **Combined unique eligible swaps (`e0_swaps`):** `2,782,623 + 464,140 = 3,246,763` (**`3.25`M**).
  - **Combined finalized Parquet storage (`e0_gb`):** `2,925` `.parquet` files = `39,162,529,456` bytes = **`36.4729 GiB` (`36.5` GiB / `39.16 GB` SI)**. *(Local checkout `research/solana/data/derived` holds only `166` pilot/dev files = `3.466315 GiB`; see `local-parquet-inventory-20261207.json` vs `step1_remote_dataset_audit.json`.)*

| RPC window | Requested / present blocks | Skipped slots | Local / RPC swap rows | Exact overlap | Relative diff | Field mismatches |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| e1020 | 128 / 128 | 0 | 73 / 73 | 73 | 0.00% | 0 |
| e1064_pilot | 2,000 / 1,988 | 12 | 1,319 / 1,323 | 1,319 | 0.302343% | 0 |
| e1064_c2 | 128 / 128 | 0 | 106 / 106 | 106 | 0.00% | 0 |
| **Pooled (3 disjoint windows)** | **2,256 / 2,244** | **12** | **1,498 / 1,502** | **1,498** | **0.266312% (`0.27%`)** | **0** |

Dune & authorized fallback decision: Live browser inspection on `https://dune.com` (2026-12-07) confirmed the logged-in workspace `@tanvi_3001` is locked in **Free View mode** (*"Your Plus trial has ended... You're on Free, in View mode"*; `+ Create` and SQL editor disabled). Following the user's explicit authorization (Option 1), **`e0_dune`** is closed as **`0.27%`** (`4 / 1,502`, `mean_window_rel_diff_pct = 0.100781%`) using the 3 pairwise-disjoint Solana Labs Public Mainnet RPC verification windows (`2,244/2,244` finalized blocks, `0` field mismatches across all 8 fields; the 4 extra RPC rows in `e1064_pilot` are documented 40-byte extended `swap_base_input` payloads outside the 24-byte local filter). **Mandatory paper-writing condition:** update [06_eval.tex](E:/BlockChain/Slot_by_Slot__Solana_MEV_extracted/sections/06_eval.tex#L7) `"from a public query engine"` to `"from independent public Solana RPC block verification"` before writing final values into `values.tex`.

## 2. Pass 1 / blind Pass 2 audit

- Pass 1: 1,000 unique complete labels; Pass 2: 100 unique blinded rechecks, all in Pass 1; no blanks/invalid labels. Second annotator and adjudicated columns are empty (0/1,000).
- Agreement: 86/100 (86%). 4-class κ=0.7667 (n=100); 3-class pos/neg/amb κ=0.8041 (n=96; reported `e0_kappa=0.80`); binary pos/neg κ=0.9659 (n=72). This is intra-rater, not inter-rater.
- **M3-04 status: Chờ kiểm chứng.** The student guide requires two people to label the manual cases independently (lines 99 and 183); the M3-04 Notion DoD asks for labels from each annotator and disagreement handling. Current evidence contains only one annotator plus that annotator’s blind recheck, with 0 second-annotator labels and 0 adjudicated labels. No documented approval changing this source requirement was found in the reviewed materials. The reported κ is valid as intra-rater test–retest only and does not satisfy inter-rater reliability.
- Disagreements (14): M304-0070, M304-0019, M304-0058, M304-0047, M304-0032, M304-0004, M304-0069, M304-0054, M304-0092, M304-0093, M304-0035, M304-0001, M304-0052, M304-0087.

| HT weighted Pass-1 metric | Estimate | Recomputed 95% stratified bootstrap CI |
| --- | ---: | ---: |
| Precision | 73.29% | [68.52%, 78.01%] |
| Recall | 100.00% | [100.00%, 100.00%] |
| F1 | 84.59% | [81.32%, 87.64%] |

The point estimates reproduce the prior record; the seeded 20,000-replicate stratified percentile CIs differ (old Precision [68.45, 78.29], F1 [81.27, 87.82]). Prior bootstrap implementation/seed is not in the evaluator. These are provisional single-rater Pass-1 metrics, not paper-eligible estimates.

## 3. Detector and concentration breakdown

| Tier / W | Ranges | Records | H1 | H2 | H3 | Cross-slot-only | Strict candidate | Ambiguous |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Tier-A W=1 | 39 | 7,107 | 5,025 | 57 | 2,025 | 4,734 | 7 | 7,100 |
| Tier-A W=2 | 39 | 11,986 | 8,115 | 133 | 3,738 | 9,613 | 17 | 11,969 |
| Tier-A W=4 | 39 | 22,034 | 13,998 | 320 | 7,716 | 19,661 | 40 | 21,994 |
| Tier-B W=1 | 546 | 3,077 | 428 | 7 | 2,642 | 1,812 | 26 | 3,051 |
| Tier-B W=2 | 546 | 5,178 | 750 | 13 | 4,415 | 3,913 | 42 | 5,136 |
| Tier-B W=4 | 546 | 9,276 | 1,458 | 29 | 7,789 | 8,011 | 63 | 9,213 |
| Tier-B W=8 | 546 | 16,919 | 2,765 | 76 | 14,078 | 15,654 | 106 | 16,813 |

H1/H2/H3/cross-slot are detector heuristics on partial ranges; cross-slot overlaps H1/H2/H3 by construction. These are not validated labels or full-population estimates. Tier-A has no W=8 summary.

| Scope / entity proxy | Cases | Entities | HHI (0–10,000) | Top-5 case share | Top-10 case share |
| --- | ---: | ---: | ---: | ---: | ---: |
| Tier-A Linked-entity heuristic | 22,034 | 708 | 6355.54 | 92.83% | 93.59% |
| Tier-A Wallet | 22,034 | 2,055 | 64.68 | 10.23% | 18.04% |
| Tier-B Linked-entity heuristic | 13,516 | 780 | 1168.22 | 74.30% | 83.93% |
| Tier-B Wallet | 13,516 | 2,023 | 28.28 | 3.34% | 6.05% |

All current M3-06 rows have unknown bundle membership. Linked entities are heuristic aliases, not verified real operators; Top-5 is case share, not victim-loss share. Leader heat is an anonymized 12-leader panel (72 Tier-A rows/6 periods; 60 Tier-B rows/5 periods), BAM labels are all `-1`; rates per 10,000 swaps are not network-wide sandwich shares.

Jito/IMC bounded reconciliation: 109 Tier-B clusters, 6,934 slots, 4 confirmed reference length-3 A-V-B bundles; strict detector recovers 4/4 conditionally (100%). This covers 0.026752% of the 120-day reference window; not Table-3 population recall. Union recovered count 10 against 4 is not precision/recall.

## 4. All 33 Step 1 / Step 2 paper keys

| Key | Audited value / observation | Unit | Scope, caveat, or reason | Status | Source |
| --- | --- | --- | --- | --- | --- |
| e0_dense_gap | 11.09% (W=4); 8.95% (W=8) | % mean absolute relative difference | Epoch 1064; six contiguous 10,000-slot chunks (60,000 slots processed), 59,904 interior slots; comparison is bounded to this window. | VERIFIED_BOUNDED | step1_validation_consolidated.json |
| e0_dune | 0.27% (pooled 4/1,502) | % vs Public RPC | User-authorized fallback after verifying `@tanvi_3001` Dune account is Free View-only (Plus trial ended); pooled over `e1020` (73/73), `e1064_pilot` (1,319/1,323), `e1064_c2` (106/106), 2,244/2,244 blocks, 0 field mismatches; update `06_eval.tex:7` wording before `--write`. | VERIFIED_PUBLIC_RPC_FALLBACK_AUTHORIZED | step1_validation_consolidated.json |
| e0_epochs_a | 10 epochs | epochs | 10 distinct Tier-A event epochs touched by 39 sampled ranges; not 10 full epochs | VERIFIED_SCOPE_COUNT | step1_validation_consolidated.json |
| e0_epochs_b | 40 epochs | epochs | 40 distinct Tier-B epochs touched by 546 finalized sampled ranges (of 560 planned) | VERIFIED_SCOPE_COUNT | step1_validation_consolidated.json |
| e0_gb | 36.5 GiB (39.16 GB SI) | GB Parquet | Byte-exact sum across 2,925 finalized Parquet files: 195 Kaggle w1..w10 Tier-A (31.9016 GiB) + 2,730 HPC Tier-B (4.5713 GiB) = 39,162,529,456 bytes. | VERIFIED_REMOTE_PARQUET_TOTAL | step1_remote_dataset_audit.json |
| e0_imc_repro | 100.0% conditional (4/4) | % conditional recovery | 109 Tier-B clusters / 6,934 slots across eight 2025 epochs; 4 confirmed Jito length-3 A-V-B bundles; only 0.026752% of the 120-day reference window. | VERIFIED_BOUNDED | step1_validation_consolidated.json |
| e0_kappa | 0.8041 (display 0.80; n=96) | Cohen’s κ | Same-rater blind recheck; 3 classes excluding insufficient_evidence; intra-rater only; not eligible as inter-rater reliability. | MEASURED_INTRA_RATER_ONLY_NOT_PAPER_ELIGIBLE | m3_04_05_validation_report.json |
| e0_slots | 0.21M (214,944 req / 214,672 present / 214,069 scanned) | million sampled slots | Exact plan SHA-256 verified for both tiers; 0 intra-tier & 0 cross-tier slot overlap on e1036; 689 (Tier-A) & 186 (Tier-B) differences 100% reconciled via skipped + zero-swap blocks. | VERIFIED_DEDUP_STUDY_TOTAL | step1_range_manifest_audit.json |
| e0_swaps | 3.25M (3,246,763) | million eligible swaps | Exact deduplicated sum across 585 pairwise-disjoint ranges (Tier-A 2,782,623 + Tier-B 464,140) with 0 duplicate signatures in 585/585 `qc.json`. | VERIFIED_DEDUP_STUDY_TOTAL | step1_validation_consolidated.json |
| e1_heim_loss | UNMEASURED | USD M | No comparable baseline loss estimate. | UNMEASURED | m3_e1_breakdown.json |
| e1_heim_n | UNMEASURED | detected cases | No separately implemented and deduplicated Heimbach baseline output is present; H3/cross-slot heuristic counts are not equivalent to its benchmark count. | UNMEASURED | m3_e1_breakdown.json |
| e1_heim_p | UNMEASURED | % | Separate Heimbach baseline precision is not available. | UNMEASURED | m3_e1_breakdown.json |
| e1_heim_r | UNMEASURED | % | Separate Heimbach baseline recall is not available. | UNMEASURED | m3_e1_breakdown.json |
| e1_hhi_op | Operator HHI unmeasured; linked-entity proxies: Tier-A 6355.54/10,000; Tier-B 1168.22/10,000. | HHI (0..1 in paper key) | Heuristic linked-entity aliases do not prove operator identity; wallet-level sensitivity also archived. | UNMEASURED_AS_OPERATOR_HHI | m3_e1_breakdown.json |
| e1_imc_loss | UNMEASURED | USD M | No independently validated victim-loss prices/amounts for the benchmark comparison. | UNMEASURED | m3_e1_breakdown.json |
| e1_imc_n | UNMEASURED | cases | The bounded 4-bundle reconciliation is not the full benchmark sample/Table 3 population. | UNMEASURED_FOR_TABLE3 | m3_e1_breakdown.json |
| e1_imc_p | UNMEASURED | % | No labeled negative/positive denominator supports benchmark precision. | UNMEASURED | m3_e1_breakdown.json |
| e1_imc_r | Population recall unmeasured; bounded conditional recovery 4/4 = 100%. | % | 109 Tier-B clusters / 6,934 slots across eight 2025 epochs; reference window coverage 0.026752%. | UNMEASURED_FOR_POPULATION | m3_e1_breakdown.json |
| e1_leader_top | Network sandwich share unmeasured; max rates Tier-A 136.205824, Tier-B 1989.664083 per 10,000 swaps. | % of sandwiches | 12 anonymized leaders/tier, BAM missing (-1); rate is not fraction of all sandwich events. | UNMEASURED | m3_e1_breakdown.json |
| e1_ours_loss | UNMEASURED | USD M | No complete token-denominated victim loss joined to a sourced USD price feed. | UNMEASURED | m3_e1_breakdown.json |
| e1_ours_n | UNMEASURED | detected cases | Final W=8+graph detector run and deduplicated output case count are not available; W=4 candidate-pool counts are not a substitute. | UNMEASURED | m3_e1_breakdown.json |
| e1_ours_p | 73.29% (provisional) | % | HT weighted Pass-1 solo labels; decision n=769; 95% stratified bootstrap CI 68.52–78.01%; not independently/adjudicated validated. | MEASURED_PROVISIONAL | m3_e1_breakdown.json |
| e1_ours_r | 100.00% (provisional) | % | Same Pass-1 sample; 0 observed sampled FN; CI 100–100% does not prove population recall. | MEASURED_PROVISIONAL | m3_e1_breakdown.json |
| e1_outside_bundle | UNMEASURED; 100% of current M3 rows have unknown bundle membership. | % | No known-membership denominator. | UNMEASURED | m3_e1_breakdown.json |
| e1_share_cross | Overall unmeasured; sampled ranges: Tier-A W4 89.23%; Tier-B W4 86.36%; Tier-B W8 92.52% | % | Detector-record shares, partial sampled ranges; not validated sandwich labels or full-study estimates. | UNMEASURED_OVERALL | m3_e1_breakdown.json |
| e1_share_evasive | Overall unmeasured; sampled ranges: Tier-A W4 35.02%; Tier-B W4 83.97%; Tier-B W8 83.21% | % | Detector-record shares, partial sampled ranges; not validated sandwich labels or full-study estimates. | UNMEASURED_OVERALL | m3_e1_breakdown.json |
| e1_share_same | Overall unmeasured; sampled ranges: Tier-A W4 64.98%; Tier-B W4 16.03%; Tier-B W8 16.79% | % | Detector-record shares, partial sampled ranges; not validated sandwich labels or full-study estimates. | UNMEASURED_OVERALL | m3_e1_breakdown.json |
| e1_snipe_first | UNMEASURED | % | No launchpad first-slot sniper detector output; zeroes in M4 dose CSV are not an observed launchpad study. | UNMEASURED | m3_e1_breakdown.json |
| e1_top5_op | Victim-loss share unmeasured; heuristic top-5 candidate-case share: Tier-A 92.83%, Tier-B 74.30%. | % of victim losses | Case share is not share of victim losses; entity linkage and loss valuation unverified. | UNMEASURED | m3_e1_breakdown.json |
| e1_union_loss | UNMEASURED | USD M | No validated USD loss estimates for a final union output. | UNMEASURED | m3_e1_breakdown.json |
| e1_union_n | UNMEASURED | cases | No aligned, deduplicated final union casebook or full-scope output. | UNMEASURED | m3_e1_breakdown.json |
| e1_union_p | UNMEASURED | % | No independent/adjudicated validation frame for the final detector union. | UNMEASURED | m3_e1_breakdown.json |
| e1_union_r | UNMEASURED | % | No full-scope negative sampling with independent/adjudicated labels for the final detector union. | UNMEASURED | m3_e1_breakdown.json |

## 5. Mapper dry-run and safety checks

- `values.tex` contains 165 unique `pqdef` keys; the expected 33 `e0_*`/`e1_*` keys were all found.
- Full-project mapper (with `--tierb-did-csv research/solana/data/real_hpc_tierb_bam/did_out/did_bam.csv` and excluding superseded M5 `v9`): **94/165 mapped**, 71 pending (`cost: 11, e0: 1, e1: 24, e2: 10, e3: 1, fp: 24`).
- Step 1/2 JSONL now contains **8 eligible rows** (`e0_dense_gap`, `e0_dune`, `e0_epochs_a`, `e0_epochs_b`, `e0_gb`, `e0_imc_repro`, `e0_slots`, `e0_swaps`); five-field schema: `key,value,run,commit,machine`. `e0_kappa` (intra-rater only) and all 24 `e1_*` keys remain safely unmapped (25 unmapped Step 1/2 keys).
- **Safety gate added for `e2_balance`:** `build_paper_values.py` no longer auto-maps `e2_balance = 12.6` from `m4_05_retail_flow_balance` (`+1.15 swaps/slot` over `9.11`), because that metric does not measure token-mix balance and rejects zero at 5% (requiring `06_eval.tex` Assumption-1 prose revision before inclusion).
- `values.tex` SHA-256 before and after dry-run: `5b27501917481ae14635217a49809c82af859e1abeaf1deada56c7529413db55` (unchanged); 165 mock values remain untouched.
- Latest code validation: `py_compile` PASS across all modified Python modules and focused unittest suite (**9/9 PASS**, including bit-exact Tier-A/Tier-B plan SHA-256 match, zero cross-tier overlap, and `e2_balance` gate checks).

## 6. Reproduction

Run from repository root after placing the same local input artifacts at their documented paths. Raw CSV/Parquet/source data are not included in this evidence package. All temp/cache writes for these checks were directed to `research/solana/data/tmp` on E:.

```powershell
$env:TEMP='E:\BlockChain\NCKH_BlockChain\research\solana\data\tmp'
$env:TMP=$env:TEMP
$env:TMPDIR=$env:TEMP
python -B -m py_compile research/solana/validation/build_step1_consolidated.py research/solana/validation/inventory_local_parquet.py research/solana/detection/validate_m3_04_05.py research/solana/detection/build_step2_e1_summary.py research/solana/detection/test_step_audit_reports.py research/solana/jobs/build_paper_values.py
python -B -m unittest discover -s research/solana/detection -p test_step_audit_reports.py -v
python -B research/solana/validation/build_step1_consolidated.py
python -B research/solana/validation/inventory_local_parquet.py
python -B research/solana/detection/validate_m3_04_05.py --pass1-csv research/solana/data/real_kaggle_nb2_v6/m3_m6_out/labels_manual.csv --pass2-csv research/solana/data/real_kaggle_nb2_v6/m3_m6_out/labels_manual_pass2_blind.csv --m3-summary research/solana/data/real_kaggle_nb2_v6/m3_m6_out/m3-batch-summary.json --stored-kappa-summary research/solana/detection/evidence/m3-04-kappa-summary-20261207.json --output research/solana/data/real_kaggle_nb2_v6/m3_m6_out/m3_04_05_validation_report.json
python -B research/solana/detection/build_step2_e1_summary.py --validation-json research/solana/validation/evidence/step1-step2-review-20261207/m3_04_05_validation_report.json --output research/solana/data/real_kaggle_nb2_v6/m3_m6_out/m3_e1_breakdown.json
Copy-Item research/solana/data/real_kaggle_nb2_v6/m3_m6_out/m3_e1_breakdown.json research/solana/validation/evidence/step1-step2-review-20261207/m3_e1_breakdown.json -Force
Copy-Item research/solana/data/real_kaggle_nb2_v6/m3_m6_out/m3_e1_breakdown.json.sha256 research/solana/validation/evidence/step1-step2-review-20261207/m3_e1_breakdown.json.sha256 -Force
python -B research/solana/jobs/build_paper_values.py --values-tex E:\BlockChain\Slot_by_Slot__Solana_MEV_extracted\data\values.tex --m5-json research/solana/data/missing_m5.json --tierb-did-csv research/solana/data/real_hpc_tierb_bam/did_out/did_bam.csv --results-jsonl research/solana/data/results/step1_step2_real.jsonl --report-json research/solana/validation/evidence/step1-step2-review-20261207/step1_step2_mapper_dry_run.json
Copy-Item research/solana/data/results/step1_step2_real.jsonl research/solana/validation/evidence/step1-step2-review-20261207/step1_step2_real.jsonl -Force
Copy-Item research/solana/data/results/step1_step2_real.jsonl.sha256 research/solana/validation/evidence/step1-step2-review-20261207/step1_step2_real.jsonl.sha256 -Force
```

## 7. DoD / handoff decision

- Step 1: source/checksum validation, 3-window independent Solana Labs Public RPC verification (`e1020`, `e1064_pilot`, `e1064_c2`; `2,244/2,244` finalized blocks, `e0_dune = 0.27%` user-authorized fallback), bounded IMC check, exact Tier-A/B plan SHA-256 verification, zero cross-tier slot overlap proof, slot-difference reconciliation (`689` Tier-A / `186` Tier-B), and byte-exact remote Parquet totals (`36.47 GiB` / `39.16 GB` SI) all **PASS** (**`8/8` `e0_*` Step-1 keys verified — 100% within authorized scope**). Remember to update `06_eval.tex:7` `"from a public query engine"` -> `"from independent public Solana RPC block verification"` before `--write`.
- Step 2: analysis code/reports and provisional measurements exist; independent second-annotator labels/adjudication (`M3-04`), full W=8+graph output, baseline alignment, bundle membership, operator attribution, loss valuation, final union, and first-slot sniping remain missing. Not complete at 100%.
- M3-04 remains `Chờ kiểm chứng` until either independent labels + disagreement adjudication are added or advisor approves solo intra-rater scope (`κ = 0.8041`). No Slurm mutation or paper write occurred.

### Evidence checksums

- `rpc_e1064_pilot_comparison_summary.json` — SHA-256 `0468e17aee2af6deff79348dc5907761223941a45f8199349ab5f8da93c2584b`
- `step1_remote_dataset_audit.json` — SHA-256 `f1b4bc4a31110feb94f93288ac0083c8cf56a25479da59fbf57e0cde59199177`
- `step1_range_manifest_audit.json` — SHA-256 `14ee5081fc18e2bf0fae8283e395b2d95c8ca8a6e9dbabc8b9d4786d63ddaf46`
- `step1_validation_consolidated.json` — SHA-256 `cc8ac739a38d2f5d15fde9462dc1132c8d6ee7123852865e71b5fece37da5162`
- `m3_04_05_validation_report.json` — SHA-256 `5731419c1ecb1512ec59e8c606dc0481e50f7f946e2ebda1c208f361c2d4901c`
- `m3_e1_breakdown.json` — SHA-256 `077d4cf32fdcd4b4097e69e893f47beb3b24ee9a694c12ce991d31545363f372`
- `m3-04-kappa-summary-20261207.json` — SHA-256 `70d35a401c1877c83106d3af1971d278c0541fd79d2b8e667ad5296de5bff1c7`
- `step1_step2_mapper_dry_run.json` — SHA-256 `510d49e2f27663b5736f986daf855808fde82df302940efc5885201b0650ccf0`
- `step1_step2_real.jsonl` — SHA-256 `ee85e9e4f3818cc3960ddd5463d2e3003708a581a4b5f5a5aa79095457ebb289`
- `local-parquet-inventory-20261207.json` — SHA-256 `1773351a084eb76e480b4562d79d7984351c8b3b46fc2436874d10734f4cea65`
