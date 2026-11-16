# M2-06 cross-report check: Alpenglow vote decomposition

Status: **PASS**

This offline check compares the tracked M2-01 PRE/POST vote-decomposition summary with the M2-06 quality-by-range row for the same e1064 pilot. It reads no raw blocks or Parquet and makes no network calls.

## Counts

| Measure | PRE | POST | Combined / M2-06 |
|---|---:|---:|---:|
| Requested slots | 128 | 128 | 256 |
| Produced blocks | 124 | 120 | 244 |
| Absent slots | 4 | 8 | 12 |
| Fetch errors | 0 | 0 | 0 |
| Raw transactions | 120969 | 52516 | 173485 |
| Legacy vote transactions | 80585 | 0 | 80585 |
| Non-vote transactions | 40384 | 52516 | 92900 |
| Unclassified transactions | 0 | 0 | 0 |
| Successful / failed transactions | 111557 / 9412 | 31961 / 20555 | 143518 / 29967 |

M2-06 reports 680,831 instructions, 60,986 registered pool/curve candidates, 176 decoded swaps, 140 failed candidates, and five Parquet files verified. Its `failed=140` field is a decoder/QC count and must not be compared to the 29,967 failed transactions above.

## QC

| Check | Result |
|---|---|
| `pre_classifications_sum_to_raw` | PASS |
| `pre_success_plus_failure_equals_raw` | PASS |
| `post_classifications_sum_to_raw` | PASS |
| `post_success_plus_failure_equals_raw` | PASS |
| `requested_slots_partition_to_256` | PASS |
| `produced_and_absent_slots_partition_requested` | PASS |
| `no_fetch_errors` | PASS |
| `m2_01_and_m2_06_requested_slots_match` | PASS |
| `m2_01_and_m2_06_produced_blocks_match` | PASS |
| `m2_01_and_m2_06_absent_slots_match` | PASS |
| `m2_01_and_m2_06_fetch_errors_match` | PASS |
| `m2_01_and_m2_06_transaction_totals_match` | PASS |
| `m2_06_slot_index_qc_pass` | PASS |
| `m2_06_duplicate_signature_count_zero` | PASS |
| `m2_06_effective_manifest_digest_erratum_verified` | PASS |
| `m2_01_tracked_package_checksums_pass` | PASS |
| `m2_06_csv_sidecar_matches` | PASS |

The original manifest-digest field remains false in the historical row; the effective digest and recorded erratum are verified. The source row was not edited.

## Limits

The matching totals are a consistency check between two tracked aggregate outputs derived from the same bounded pilot. This is not an independent raw-data or external-source validation, does not establish causality, and does not satisfy full Tier-A or either task's complete Definition of Done. M2-01 and M2-06 remain `Chờ kiểm chứng`.

## Reproduce

From the repository root with Python 3.11+ (standard library only):

```bash
python research/solana/pipeline/evidence/m2-06/m2-06-alpenglow-vote-summary-crosscheck-20261117.py
```

The command rewrites this JSON and Markdown deterministically and exits nonzero if a check fails. Verify source and output hashes using the adjacent `.sha256` sidecars.
