# M4 — Đánh giá tác động nhân quả giao thức

**Notion status snapshot (2026-11-13):** Chưa làm.

This folder mirrors the milestone page in Notion. The checklist below is a task frame; it does not claim implementation or completion.

| ID | Subtask | Status | Notion page |
|---|---|---|---|
| M4-02 | Ước lượng DiD so le cho BAM | Chờ kiểm chứng | Implemented staggered DiD (not-yet-treated control + validator wild cluster bootstrap, `did_bam.csv`) in [m4_02_to_06_estimators.py](../../research/solana/causal/m4_02_to_06_estimators.py); 5/5 unit tests PASS. Pending real M2/M3 panel & BAM adoption data. |
| M4-04 | Event study Alpenglow trong cửa sổ epoch 1056–1072 | Chờ kiểm chứng | Implemented 17-epoch 200ms-only event study (ref `-1` = `e1063`, `event_alpenglow.csv`) in [m4_02_to_06_estimators.py](../../research/solana/causal/m4_02_to_06_estimators.py); 5/5 unit tests PASS. Pending real M2/M3 panel. |
| M4-06 | Lập heatmap top-12 leader ẩn danh theo 6 giai đoạn | Chờ kiểm chứng | Implemented Top-12 stake-ranked anonymized `L01..L12` × `P1..P6` heatmap (`leader_heat.csv`) in [m4_02_to_06_estimators.py](../../research/solana/causal/m4_02_to_06_estimators.py); 5/5 unit tests PASS. Pending real M2/M3 panel. |
| M4-01 | Dựng panel leader × epoch với biến kết quả MEV | Chờ kiểm chứng | Implemented `leader × epoch` panel builder (`Y = sandwich / 10^4 eligible swaps`, `all` & `retail`, `e1064` mixed flag) in [m4_01_panel.py](../../research/solana/causal/m4_01_panel.py); 5/5 unit tests PASS. Pending real M2/M3 outputs. |
| M4-03 | Hồi quy dose-response với 5 mức slot time | Chờ kiểm chứng | Implemented 5-level slot-time (`400/350/300/250/200 ms`) dose-response estimator (`dose_slot.csv`) in [m4_02_to_06_estimators.py](../../research/solana/causal/m4_02_to_06_estimators.py); 5/5 unit tests PASS. Pending real M2/M3 panel. |
| M4-05 | Placebo, pre-trend, balance và độ nhạy phân tích nhân quả | Chờ kiểm chứng | Implemented pre-trend joint Bonferroni/CI diagnostic in [m4_02_to_06_estimators.py](../../research/solana/causal/m4_02_to_06_estimators.py); 5/5 unit tests PASS. Pending real M2/M3 panel. |

When work starts, add implementation links, evidence, methods, and limitations here. Keep task status aligned with the Notion tracker.
