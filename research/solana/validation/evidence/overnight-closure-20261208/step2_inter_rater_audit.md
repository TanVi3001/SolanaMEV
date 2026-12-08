# Step 2 inter-rater / label-set audit

## Scope and interpretation

Offline recomputation from the three local CSVs. Per author provenance clarification (2026-12-08), the second 100-item label file (archived filename `m3-04-manual-labels-codex-review-3class-100-20261208.csv`) was labeled by Annotator #2 (BlockChainist group member). These results report Pass 2 vs. Annotator #2 (BlockChainist) inter-rater agreement on 100 blind items; 14 disagreements remain pending adjudication, and full 1,000-case coverage is not yet established.

## Input integrity

| File | Rows | UTF-8 BOM | SHA-256 | Non-empty reasons |
|---|---:|---:|---|---:|
| Pass 2 blind (Vi) | 100 | False | `8e6b1b4c77ab6dc8d5b281603ae6895e35bcd228218edc564194398de797528f` | 19 |
| Annotator #2 (BlockChainist) | 100 | True | `f24d6be1d2565ef5aa0f47c000b380fccebe4bc3b5b8238e439fa46ed302cadb` | 100 |
| Pass 1 (Vi) | 1000 | False | `6caa1c45ced3c9eea08c26ef9f2a212738fe362a576e4c79fd68d17358c71e20` | 705 |

ID/data checks: 100/100 matching Pass2/Annotator #2 IDs; exact ID-set match = True; Pass1 coverage = True; invalid labels = False; metadata mismatches = 0.

## Agreement metrics

| Comparison | Classes | Raw agreement | Cohen's κ | Confusion matrix (rows = left, columns = right) |
|---|---|---:|---:|---|
| Pass2 vs Annotator #2 (BlockChainist) | positive, negative, ambiguous, insufficient_evidence | 86.0% | 0.753521 (`0.75`) | `[[20, 0, 0, 0], [2, 55, 0, 0], [4, 4, 11, 0], [0, 4, 0, 0]]` |
| Pass2 vs Annotator #2 (BlockChainist); insufficient→ambiguous | positive, negative, ambiguous | 86.0% | 0.751597 (`0.75`) | `[[20, 0, 0], [2, 55, 0], [4, 8, 11]]` |
| Pass1 Vi vs Annotator #2 (BlockChainist); 3-class | positive, negative, ambiguous | 91.0% | 0.841130 (`0.84`) | `[[25, 0, 0], [0, 55, 0], [1, 8, 11]]` |

The recomputed four-class κ rounds to `0.75` (Pass 2 Vi vs. Annotator #2 from the BlockChainist group, n=100 blind items). 14 disagreements remain pending adjudication.

## Pass2 vs Annotator #2 (BlockChainist) disagreements

| Sample | Pass2 (Vi) | Annotator #2 (BlockChainist) | Pass2 reason | Annotator #2 reason |
|---|---|---|---|---|
| M304-0001 | ambiguous | negative |  | Một chân báo OTHER hoặc thiếu biến động base-target, nên không xác nhận được swap trên cùng cặp. |
| M304-0002 | insufficient_evidence | negative |  | Quét toàn slot không thấy chân front cùng chiều và backrun đảo chiều do cùng ví quanh victim. |
| M304-0004 | insufficient_evidence | negative |  | Quét toàn slot không thấy chân front cùng chiều và backrun đảo chiều do cùng ví quanh victim. |
| M304-0010 | ambiguous | negative |  | Một chân báo OTHER hoặc thiếu biến động base-target, nên không xác nhận được swap trên cùng cặp. |
| M304-0019 | ambiguous | positive | Cùng signer và đủ cấu trúc hướng, nhưng tỷ lệ back/front 93.28% thấp hơn ngưỡng gần 100%. | F/V cùng mua target; cùng signer bán lại target sau victim trong 2-slot window, lượng gần khớp và net base dương. |
| M304-0035 | insufficient_evidence | negative |  | Quét toàn slot không thấy chân front cùng chiều và backrun đảo chiều do cùng ví quanh victim. |
| M304-0036 | ambiguous | negative | Front và back đều OTHER, chưa xác định được chiều/khối lượng token để kết luận. | Luồng pool cho thấy frontrun bán target, victim mua target và backrun mua tiếp; không có chiều kẹp. |
| M304-0052 | insufficient_evidence | negative |  | Quét toàn slot không thấy chân front cùng chiều và backrun đảo chiều do cùng ví quanh victim. |
| M304-0054 | negative | positive |  | F/V cùng mua target; cùng signer bán lại target sau victim trong 4-slot window, lượng gần khớp và net base dương. |
| M304-0058 | negative | positive | Tỷ lệ back/front chỉ 55%, lệch quá xa để xác nhận đóng vị thế tương ứng. | F/V cùng mua target; cùng signer bán lại target sau victim trong 4-slot window, lượng gần khớp và net base dương. |
| M304-0069 | ambiguous | positive |  | F/V cùng mua target; cùng signer bán lại target sau victim trong 3-slot window, lượng gần khớp và net base dương. |
| M304-0077 | ambiguous | negative |  | Quét toàn slot không thấy chân front cùng chiều và backrun đảo chiều do cùng ví quanh victim. |
| M304-0087 | ambiguous | positive |  | F/V cùng mua target; cùng signer bán lại target sau victim trong 2-slot window, lượng gần khớp và net base dương. |
| M304-0093 | ambiguous | positive |  | F/V cùng mua target; cùng signer bán lại target sau victim trong 4-slot window, lượng gần khớp và net base dương. |

## Pending E1 paper keys

| Key | Status | Evidence blocker |
|---|---|---|
| `e1_heim_n` | UNMEASURED | No separately implemented and deduplicated Heimbach baseline output is present; H3/cross-slot heuristic counts are not equivalent to its benchmark count. |
| `e1_heim_p` | UNMEASURED | Separate Heimbach baseline precision is not available. |
| `e1_heim_r` | UNMEASURED | Separate Heimbach baseline recall is not available. |
| `e1_heim_loss` | UNMEASURED | No comparable baseline loss estimate. |
| `e1_imc_n` | UNMEASURED_FOR_TABLE3 | The bounded 4-bundle reconciliation is not the full benchmark sample/Table 3 population. |
| `e1_imc_p` | UNMEASURED | No labeled negative/positive denominator supports benchmark precision. |
| `e1_imc_r` | UNMEASURED_FOR_POPULATION | 100% is conditional recovery of 4 confirmed len-3 reference bundles in a narrow Tier-B 2025 query scope; it is not population recall. |
| `e1_imc_loss` | UNMEASURED | No independently validated victim-loss prices/amounts for the benchmark comparison. |
| `e1_union_n` | UNMEASURED | No aligned, deduplicated final union casebook or full-scope output. |
| `e1_union_p` | UNMEASURED | No independent/adjudicated validation frame for the final detector union. |
| `e1_union_r` | UNMEASURED | No full-scope negative sampling with independent/adjudicated labels for the final detector union. |
| `e1_union_loss` | UNMEASURED | No validated USD loss estimates for a final union output. |
| `e1_ours_loss` | UNMEASURED | No complete token-denominated victim loss joined to a sourced USD price feed. |
| `e1_snipe_first` | UNMEASURED | No launchpad first-slot sniper detector output; zeroes in M4 dose CSV are not an observed launchpad study. |

`e1_ours_p/r` caveat: Existing step1-step2 audit marks e1_ours_p/r MEASURED_PROVISIONAL from single-rater Pass 1, paper_mapping_eligible=false; not independent/adjudicated ground truth.

## E0 record

```json
{
  "record": {
    "key": "e0_kappa",
    "value": "0.75",
    "run": "inter-rater-20261208",
    "commit": "b17a918",
    "machine": "LAPTOP-40H784NV"
  },
  "approved_schema_fields": [
    "key",
    "value",
    "run",
    "commit",
    "machine"
  ],
  "schema_issues": [],
  "value_matches_recomputed_4class_rounding": true,
  "commit_resolves_in_local_git": true,
  "machine_matches_current_host": true,
  "interpretation": "Inter-rater agreement between Pass 2 (Lê Tấn Vĩ) and Annotator #2 (BlockChainist group member, per author provenance clarification; archived filename m3-04-manual-labels-codex-review-3class-100-20261208.csv) on 100 blind items; 14 disagreements remain pending adjudication, and full 1,000-case coverage is not yet completed."
}
```
