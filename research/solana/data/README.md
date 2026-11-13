# Solana research data

This directory holds generated data for the SolanaMEV project. Reproducible scripts, pinned source identifiers, schemas, manifests and QC reports belong in the repository. Large raw responses and Parquet files stay local and can be regenerated from their manifests.

- `raw/` — Old Faithful response checkpoints and source slot indexes.
- `derived/` — typed Parquet outputs and per-run QC/manifests.

The M1-03 pilot source and run instructions are in [the CAR pipeline README](../pipeline/README.md). Never commit API credentials or claim the advertised whole-file CAR hash was recomputed unless the complete file was actually downloaded and hashed.

## Latest M1-03 run

Run `20261112T190207668271Z` covers epoch 1064 slots 459648000–459649999. Its reproducible manifest, QC, raw response checkpoints, Parquet files, audit, RPC cross-check and explorer review list are under `derived/epoch=1064/slot_range=459648000-459649999/run=20261112T190207668271Z/` (large raw and Parquet files are locally ignored). Independent audit confirmed 2,000 unique slot rows, 1,988 present blocks matching the official slot index, 12 skipped slots, 2,369,349 unique transaction signatures, and all 1,988 compressed and decompressed raw response hashes matching the checkpoint. Three deterministic transaction samples match the public Solana RPC; explorer UI confirmation remains pending.
