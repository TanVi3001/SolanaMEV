# M3 — Phát hiện MEV & gán nhãn

**Notion status snapshot (2026-11-13):** Chưa làm.

This folder mirrors the milestone page in Notion. The checklist below is a task frame; it does not claim implementation or completion.

| ID | Subtask | Status | Notion page |
|---|---|---|---|
| M3-05 | Đánh giá Precision/Recall/F1 cho detector | Chờ kiểm chứng | Implemented Table 3 evaluator ([m3_05_evaluate.py](../../research/solana/detection/m3_05_evaluate.py)): unweighted & IPW TP/FP/FN/TN, Wilson 95% CI, 3-policy uncertain-label sensitivity, by-epoch drift; 12/12 M3 unit tests PASS. Pending M3-04 human labels (`labels_manual.csv`). |
| M3-02 | Cài heuristic cross-slot/evasive theo Heimbach | Chờ kiểm chứng | Implemented H1/H2/H3 across `W=1,2,4` ([m3_02_cross_slot.py](../../research/solana/detection/m3_02_cross_slot.py)); 8/8 unit tests PASS; pilot run across 6 real epochs (`746,899` txs, `8,965` swaps) produced `W1=16`, `W2=26`, `W4=51` (`45` cross-slot) traceable candidates ([pilot JSON](../../research/solana/detection/evidence/m3-01-m3-02-pilot-check-20261127.json), SHA-256 `7d12b544c86070c772701b5c81ce4281104023e7eca892090358eea35e2fc0d0`). Pending full M2 Tier-A/B datasets & M3-04 adjudication. |
| M3-01 | Cài heuristic sandwich in-bundle theo IMC 2025 | Chờ kiểm chứng | Implemented rule-by-rule `pass/fail/unknown` detector ([m3_01_in_bundle.py](../../research/solana/detection/m3_01_in_bundle.py)) + DEX-agnostic extractor ([swap_extractor.py](../../research/solana/detection/swap_extractor.py)); 8/8 unit tests PASS; pilot run across 6 real epochs verified (`0` strict consecutive tight triplets on ledger-only pilot). Pending Jito bundle metadata & full M2 datasets. |
| M3-03 | Tái hiện baseline Jito IMC 2025 để kiểm tra pipeline | Chưa làm | [Open](https://app.notion.com/p/41696678cf8c81a888a2c4513621d685) |
| M3-04 | Gán nhãn tay 1.000 mẫu, chéo 100 mẫu | Chờ kiểm chứng | Implemented stratified 1,000-sample / nested 100-cross-check planner (`450` Vĩ + `450` Duy + `100` shared), `labels_manual.csv` exporter, and exact Cohen's kappa + confusion matrix tool ([m3_04_annotation.py](../../research/solana/detection/m3_04_annotation.py)); 12/12 M3 unit tests PASS. Pending full M2 data to draw final 1,000 cases for human annotation. |
| M3-06 | Thống kê ngoài bundle và mức tập trung attacker | Chờ kiểm chứng | Implemented outside-bundle breakdown + Top-10 share & HHI with wallet-level vs linked-entity sensitivity ([m3_06_concentration.py](../../research/solana/detection/m3_06_concentration.py)); 12/12 unit tests PASS; pilot check ([JSON](../../research/solana/detection/evidence/m3-06-pilot-concentration-20261127.json), SHA-256 `031773321da4cf685cdd91aabc2c64ea404886939a74698815d03afdabbd9d81`) ran on 6-epoch pilot sample. Pending full M2/M3 adjudicated dataset. |

When work starts, add implementation links, evidence, methods, and limitations here. Keep task status aligned with the Notion tracker.
