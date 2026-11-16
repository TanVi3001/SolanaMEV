# M2-01 offline transaction-order audit — 2026-11-17

Status: **PASS**

Offline row-order, slot/QC reconciliation, input-checksum, schema-field, and cross-engine validation of the existing bounded e1064 pilot only.

## Verified counts

| Item | Result |
|---|---:|
| Epoch and requested range | 1064 / [459652872, 459653128) |
| Slot rows / produced blocks / skipped / fetch errors | 256 / 244 / 12 / 0 |
| Transaction rows / unique signatures | 173485 / 173485 |
| Successful / failed / unknown | 143518 / 29967 / 0 |
| Descending slot-group transitions (expected with concurrent completion) | 78 |
| Re-entered transaction block groups | 0 |
| Transaction-index sequence violations | 0 |
| Slot-provenance mismatches | 0 |

The transaction Parquet is not required to be globally sorted by slot: `run_pilot.py` submits concurrent fetches and consumes them with `concurrent.futures.as_completed`, so completed block groups are emitted in response-completion order. This audit checks that each block's transaction rows remain together exactly once and retain contiguous `tx_index` order from zero, that counts/statuses reconcile with `slots.parquet`, and that each row matches the slot's raw-response SHA-256, CAR CID, and raw-block path. DuckDB independently verifies row totals, signature uniqueness, per-slot index sets/QC, and physical within-group order using file row numbers.

## Checks

| Check | Result |
|---|---|
| `tracked_input_checksums_9_of_9` | PASS |
| `manifest_is_complete_expected_e1064_range` | PASS |
| `slots_cover_256_unique_contiguous_requested_slots` | PASS |
| `slot_status_and_fetch_error_counts_match_qc` | PASS |
| `used_parquet_fields_match_expected_types` | PASS |
| `pilot_schema_1_0_vs_current_1_1_drift_explicit` | PASS |
| `transaction_rows_and_status_totals_match_qc` | PASS |
| `transaction_rows_are_grouped_once_per_block` | PASS |
| `transaction_indices_are_contiguous_from_zero_per_slot` | PASS |
| `all_transactions_map_to_present_slots` | PASS |
| `signatures_non_null_and_unique` | PASS |
| `per_slot_counts_and_statuses_match_slots_parquet` | PASS |
| `transaction_raw_response_and_car_provenance_match_slot_rows` | PASS |
| `independent_duckdb_parquet_aggregation_matches_pyarrow` | PASS |
| `standalone_duckdb_independent_check_7_of_7_matches_input_hashes` | PASS |

Pinned runtime: Python 3.11.18, PyArrow 26.0.1, DuckDB 2.0.0; existing SIF SHA-256 `97a5669c53f92e4b0897c2b9fcce547a05f4a724d26370759ad777195edaa834`.

Schema note: pilot Parquet metadata is `1.0.0` while current `schemas.py` is `1.1.0`. Required fields and types used by this audit match; the pilot metadata was left unchanged.

## Limits and status

The run is an existing bounded 256-slot pilot. It does not establish full Tier-A completeness, network-wide DEX/pool coverage, or causal effects. The full Old Faithful epoch CAR body was not downloaded and its published whole-file digest was not recomputed locally. M2-01 remains `Chờ kiểm chứng`; its Definition of Done and research window are unchanged.

## Reproduce

After restoring the ignored pilot run listed in `INPUT_SHA256SUMS.txt`, run the standalone DuckDB check first, then run the PyArrow/DuckDB audit from the repository root in the existing pinned SolMEV Apptainer environment:

```bash
apptainer exec --cleanenv \
  --bind "$PWD:/repo:ro" \
  --bind "$PWD/research/solana/pipeline/evidence/m2-01:/out" \
  --bind "$PWD/research/solana/.cache/tmp:/tmp" \
  research/solana/environment/build/solmev.sif \
  /opt/venv/bin/python /repo/research/solana/pipeline/evidence/m2-01/m2-01-transaction-order-independent-duckdb-20261117.py --repo-root /repo --output /out/m2-01-transaction-order-independent-duckdb-20261117.json
```

```bash
apptainer exec --cleanenv \
  --bind "$PWD:/repo:ro" \
  --bind "$PWD/research/solana/pipeline/evidence/m2-01:/out" \
  --bind "$PWD/research/solana/.cache/tmp:/tmp" \
  research/solana/environment/build/solmev.sif \
  /opt/venv/bin/python /repo/research/solana/pipeline/evidence/m2-01/m2-01-transaction-order-audit-20261117.py --output-dir /out
```

The command reads saved Parquet only; it makes no RPC/CAR/HPC calls. See the JSON for hashes, schema checks and the complete input checksum results.
