# Step 1–2 lead review handoff — 2026-12-07

**Base audit implementation commit:** `82a9ea4fe0c453bdc8620af4d838681ef39540b0`
**M3-04 acceptance-gate commit:** `5267238bb938cfef8c560cf0d15dbcc2c5b9f777`
**Portable Step-2 evidence commit:** `aa84edcc7de43cf40e512acb772f6e072ce311a7`
**Scope:** evidence audit, report generation, mapper dry-run only; no `.tex`/`values.tex` write, no HPC, no RPC/CAR collection.  
**Disposition:** Step 1 is verified only for the scoped fallback/partials below; Step 2 remains partial. The goal is **not complete** while Dune and multiple e1 estimands remain unmeasured.

## 1. Step 1 evidence

- Source checksum audit: **7/7 PASS**.
- Tier-A: 39 sampled ranges; 10 distinct epochs touched; 179,311 scanned-slot sum; 2,782,623 swap events.
- Tier-B: 546 ranges; 40 distinct epochs touched; 34,758 scanned-slot sum; 464,140 swap events.
- These are M3 processed-range summaries, not proof of full Tier-A/B collection. Do not sum Tier-A and Tier-B totals as unique counts: overlap/deduplication was not verified. Tier-A M3 sum 179,311 differs by 689 from a prior rounded 180,000 progress log; reconcile before treating as full-collection completeness.
- A targeted read-only audit parsed 40 local range-manifest files; none matched the Tier-A or Tier-B plan hashes embedded in their M3 summaries. The compact summary rows lack slot boundaries and transaction signatures. However, the Tier-B BAM source-window file reconstructs 560 non-overlapping 64-slot windows, and **all 546 M3 range IDs map uniquely to the expected epoch/stratum**. Fourteen planned ranges are absent from this M3 summary. The matched 546 ranges request 34,944 slot positions; M3 reports 34,758 `slots_scanned`, a difference of 186 whose cause cannot be classified from available evidence. The reconstructed job-plan hash differs from the summary path hash, so this is range-ID alignment, not full job-plan provenance verification. Tier-A boundaries and cross-tier overlap remain unresolved; overall `e0_slots` and deduplicated `e0_swaps` stay unmeasured. The scan did not inspect remote Kaggle/HPC filesystems. See `step1_range_manifest_audit.json` and rerun with `python research/solana/validation/audit_step1_range_manifest_availability.py`.
- Read-only local Parquet inventory: 166 files / 3,721,927,342 bytes (3.466315 GiB) under `research/solana/data/derived`; 0 Parquet files under the local Tier-A M3 and Tier-B M3 summary directories. The local footprint has multiple run partitions for the same ranges (epoch 1019: 2; 1020: 7; e1064 2,000-slot range: 6; e1064 256-slot range: 3), so it is not the aggregate Step-1/2 study dataset size and is not eligible for `e0_gb`. No files were removed or consolidated. See `local-parquet-inventory-20261207.json`.

| RPC window | Requested/present blocks | Local/RPC swap rows | Exact overlap | Relative diff | Field mismatches |
| --- | ---: | ---: | ---: | ---: | ---: |
| e1020 | 128/128 | 73/73 | 73 | 0.0% | 0 |
| e1064_c2 | 128/128 | 106/106 | 106 | 0.0% | 0 |

Dune: **PENDING_DUNE_EXPORT**. No API key was present and no Dune CSV export was found; the SQL/comparator checks are static only. Public RPC is not substituted for Dune. Reproduction after export: `python research/solana/pipeline/validation/compare_tier_a_dune.py --nb2-summary research/solana/data/real_kaggle_nb2_v6/m3_m6_out/m3-batch-summary.json --dune-csv PATH_TO_DUNE_EXPORT.csv --out-json research/solana/data/step1_validation_out/tier_a_dune_comparison.json`.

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
| e0_dune | UNMEASURED | % | DUNE_API_KEY is absent, no Dune CSV export found in the task-local output directories, and preflight comparison is null. Public RPC comparison is a separate source and is not substituted. | PENDING_DUNE_EXPORT | step1_validation_consolidated.json |
| e0_epochs_a | 10 epochs | epochs | 10 distinct Tier-A event epochs touched by 39 sampled ranges; not 10 full epochs | VERIFIED_SCOPE_COUNT | step1_validation_consolidated.json |
| e0_epochs_b | 40 epochs | epochs | 40 distinct Tier-B epochs touched by 546 sampled ranges; only 34,758 scanned slots, not full 10% collection | VERIFIED_SCOPE_COUNT | step1_validation_consolidated.json |
| e0_gb | Study total UNMEASURED; local subset 3.466315 GiB | GB Parquet | 166 local derived Parquet files; repeated runs/pilots included; full Tier-A/B dataset artifacts are not locally present in the M3 summary folders. | PARTIAL_LOCAL_INVENTORY_NOT_STUDY_TOTAL | local-parquet-inventory-20261207.json |
| e0_imc_repro | 100.0% conditional (4/4) | % conditional recovery | 109 Tier-B clusters / 6,934 slots across eight 2025 epochs; 4 confirmed Jito length-3 A-V-B bundles; only 0.026752% of the 120-day reference window. | VERIFIED_BOUNDED | step1_validation_consolidated.json |
| e0_kappa | 0.8041 (display 0.80; n=96) | Cohen’s κ | Same-rater blind recheck; 3 classes excluding insufficient_evidence; intra-rater only; not eligible as inter-rater reliability. | MEASURED_INTRA_RATER_ONLY_NOT_PAPER_ELIGIBLE | m3_04_05_validation_report.json |
| e0_slots | UNMEASURED | million sampled slots | Tier-A observed 179,311; Tier-B 34,758; overlap/dedup unresolved. | UNMEASURED_TOTAL | step1_validation_consolidated.json |
| e0_swaps | UNMEASURED | million eligible swaps | Tier-A observed 2,782,623; Tier-B 464,140; overlap/dedup unresolved. | UNMEASURED_TOTAL | step1_validation_consolidated.json |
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
- Full-project mapper: **81/165 mapped**, 84 pending. This includes existing mappings outside Step 1/2 and is not a validation of all those stages.
- Step 1/2 JSONL contains **4 eligible rows**; five-field schema: `key,value,run,commit,machine`. `e0_kappa` and all 24 `e1_*` keys are intentionally not mapped; Step 1/2 still has 29 unmapped keys (5 e0, 24 e1).
- Dry-run code commit in provenance: `aa84edcc7de43cf40e512acb772f6e072ce311a7`; run `step1_step2_mapper_20261207T105525Z`.
- `values.tex` SHA-256 before and after dry-run: `5b27501917481ae14635217a49809c82af859e1abeaf1deada56c7529413db55` (unchanged); 165 mock values remain untouched.
- Audit commands: Step-1 builder (PASS, 7/7 input hashes, Dune pending); Step-2 builder (partial, 0 paper keys eligible); mapper without `--write`. Latest code validation: `py_compile` (3 changed Python modules) and focused unittest suite (**8/8 PASS**); regenerated the M3-04/05 report, e1 summary and dry-run mapping from unchanged source CSVs/summaries.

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
python -B research/solana/jobs/build_paper_values.py --values-tex E:\BlockChain\Slot_by_Slot__Solana_MEV_extracted\data\values.tex --results-jsonl research/solana/data/results/step1_step2_real.jsonl --report-json research/solana/validation/evidence/step1-step2-review-20261207/step1_step2_mapper_dry_run.json
Copy-Item research/solana/data/results/step1_step2_real.jsonl research/solana/validation/evidence/step1-step2-review-20261207/step1_step2_real.jsonl -Force
Copy-Item research/solana/data/results/step1_step2_real.jsonl.sha256 research/solana/validation/evidence/step1-step2-review-20261207/step1_step2_real.jsonl.sha256 -Force
```

## 7. DoD / handoff decision

- Step 1: source/checksum validation and bounded RPC/IMC checks pass; Dune comparison, aggregate unique slot/swap totals, and full dataset Parquet size remain pending/unmeasured. A local partial Parquet footprint is measured but does not represent the study total. Not complete at 100%.
- Step 2: analysis code/reports and provisional measurements exist; independent/adjudicated labels, full W=8+graph output, baseline alignment, bundle membership, operator attribution, loss valuation, final union, and first-slot sniping remain missing. Not complete at 100%.
- M3-04 is `Chờ kiểm chứng` because independent labels and disagreement handling are absent; M3-05/M3-06 remain `Chờ kiểm chứng`. M1/M2/M3 milestone DoDs and scope are preserved. No collection, RPC, CAR, HPC or paper write occurred.

### Evidence checksums

- `step1_validation_consolidated.json` — SHA-256 `d11699acb0762f6e2ddfb71ed80cc922a3e1f2c266f96129dc677ab1f2c9d78b`
- `m3_04_05_validation_report.json` — SHA-256 `5731419c1ecb1512ec59e8c606dc0481e50f7f946e2ebda1c208f361c2d4901c`
- `m3_e1_breakdown.json` — SHA-256 `077d4cf32fdcd4b4097e69e893f47beb3b24ee9a694c12ce991d31545363f372`
- `m3-04-kappa-summary-20261207.json` — SHA-256 `70d35a401c1877c83106d3af1971d278c0541fd79d2b8e667ad5296de5bff1c7`
- `step1_step2_mapper_dry_run.json` — SHA-256 `705c339b86cf6fcd8857baf5e03554783fef4d9e8463fbc99fc148f706afbf23`
- `step1_step2_real.jsonl` — SHA-256 `03f4634ce97a91f1e9fb7ef48acbd43a8b153ac66b408438219e6d172edc9b5e`
- `local-parquet-inventory-20261207.json` — SHA-256 `1773351a084eb76e480b4562d79d7984351c8b3b46fc2436874d10734f4cea65`
