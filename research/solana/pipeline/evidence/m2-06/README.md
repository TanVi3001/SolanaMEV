# M2-06 — Data-quality report by epoch and slot range

## Result

**Partial; M2 block-data QC is waiting for Tier-A/Tier-B collection.** This pass checked the artifacts that exist and wrote a quality table without treating planning or leader-schedule data as transaction coverage. The M1-03 CAR pilot is included as a pipeline baseline only. M2-01 and M2-02 have no collected block ranges or Tier-A/Tier-B Parquet yet, so the requested M2 sample completeness, swap/DEX coverage, decode rates, and Dune comparison cannot be computed.

## Quality table — available block-data baseline

| Dataset | Epoch / slot range | Slots processed | Blocks present / skipped | Fetch errors | Transactions | Instruction candidates | Decoded CPMM swaps | Decode results | QC errors / duplicate signatures |
|---|---|---:|---:|---:|---:|---:|---:|---|---:|
| M1-03 pilot baseline (not M2 Tier A/B) | 1064 / 459648000–459649999 | 2,000 / 2,000 | 1,988 / 12 | 0 | 2,369,349 | 524,728 | 1,319 | 522,931 unsupported; 400 failed; 74 out-of-scope; 4 unknown | 0 / 0 |

The 400 `failed` rows join to failed transactions, so committed token movement is unavailable for them. The 4 `unknown` rows have a 40-byte payload not explained by the decoder. The 522,931 unsupported candidates are not treated as decoded swaps. The source index and `getBlocks` coverage matched, all five Parquet files passed a fresh SHA-256 and metadata row-count check, the saved raw-block audit reports 1,988/1,988 gzip and decompressed checksums matched, and three finalized public-RPC transaction spot checks passed. These checks validate the pilot pipeline only; they do not establish network-wide DEX coverage.

## Other existing research artifacts

- **M2-03 leader schedule:** three epochs (1037, 1053, 1064), 432,000 unique slot assignments per epoch and 1,296,000 total leader-slot rows. All six leader Parquet outputs passed SHA-256, byte-size, and metadata row-count verification. No schedule gaps were reported. The archive index reports 208, 107, and 1,046 scheduled slots without an archived block respectively, plus one out-of-range boundary row per epoch; this is leader/archive-index coverage, not transaction or swap coverage.
- **M2-04 validator history:** 349 aggregate epoch rows for 699 current-snapshot vote accounts; BAM status is observed in 32.39% of the full validator–epoch frame and 30.42% of the 40 sampled epochs. Zero validators are fully observed over the frame, so no M4 DiD cohort is eligible. See the [M2-04 report](../m2-04/README.md).
- **M2-01 Tier A:** 6/6 draft CAR metadata/index preflights passed; 0 CAR bodies, 0 collected ranges, 0 Tier-A block Parquet.
- **M2-02 Tier B:** 40/40 selected epoch source preflights passed; 0 block responses, 0 Tier-B Parquet.
- **M2-05 J1 worker:** synthetic-only checkpoint/retry/publisher smoke passed; 0 RPC calls and 0 Slurm submissions.

The machine-readable stage table preserves these distinctions. `Dune comparison` is unavailable: the account is view-only and no query result/export exists. A public-RPC comparison from M1-04 is not relabelled as a Dune result.

## Artifacts and integrity

- [`m2-06-data-quality-20261113.json`](m2-06-data-quality-20261113.json), SHA-256 `2afb116df4bb79ec7057f6ec7b5404904d18e0eebf63f728cd8d8b13c7a0d6ef`.
- [`m2-06-quality-by-range-20261113.csv`](m2-06-quality-by-range-20261113.csv), SHA-256 `102c615bb16ba9d715d3e25d99629ddf4315621c03741846df4240f90370124c`.
- M1-03 raw responses and Parquet remain local under ignored `research/solana/data/`; the report stores their relative paths and current verified checksums for the Parquet outputs.
- M2-03 raw schedule JSON, slot indexes, and Parquet are local under ignored `research/solana/data/`; compact reports and source hashes are committed separately.

## Reproduction

Use the existing SIF on `SolMEVBuilder`; this reads saved files only and does not contact RPC or submit jobs:

```powershell
wsl -d SolMEVBuilder -u root -- apptainer exec --cleanenv `
  --bind /mnt/e/BlockChain/NCKH_BlockChain:/repo `
  /mnt/e/BlockChain/NCKH_BlockChain/research/solana/environment/build/solmev.sif `
  python /repo/research/solana/pipeline/m2_06_qc.py
```

The script re-hashes all five M1 pilot Parquet files and the six M2-03 leader Parquet files, checks metadata row counts, verifies saved report cross-references and M2-04 aggregate checksums, then writes the JSON and CSV to this directory.

## Acceptance state and remaining work

The Notion output asks for a quality table and completeness/missing/failed/decode reporting by epoch/slot range. The available table and integrity checks are useful pilot evidence, but there are no M2 Tier-A/Tier-B transaction ranges to assess. Therefore M2-06 remains **Chờ kiểm chứng**. Re-run this QC after real Tier-A/Tier-B Parquet exists and the S-01 treatment windows and S-05 capacity gate are resolved; then add per-range coverage and compare against Dune only if an actual query result becomes available.
