# M2-06 — sequential QC, Table 2, and DEX decode validation

## Decision

Run 1 and Run 2 passed the offline M2-06 QC, Table 2 generation, and per-range DEX decoder scan. Their QC range CSVs, all Table 2 outputs, and all DEX decode outputs have identical SHA-256 hashes. The QC checked 14 M2 bounded ranges and 70 M2 Parquets, in addition to the M1 baseline files. **M2-06 remains Chờ kiểm chứng**: full Tier-A and full 40-epoch Tier-B data are absent, the DEX/pool universe denominator is incomplete, and no Dune query export is available.

## Run 1 / Run 2

| Output | Run 1 SHA-256 | Run 2 SHA-256 | Reconciled |
| --- | --- | --- | --- |
| Quality-by-range CSV | `6d9498b70ae158be88d339d1e25064b7fb2d9d4b3377ba39bda8d9910e5d8f8e` | same | Yes; 15 rows |
| Table 2 CSV | `f98527ea49f6f6206fbb1e0af4a45ea1ab78b93ca857dc2e1eb4cf6877f6bdee` | same | Yes; 5 dataset groups |
| Table 2 Markdown | `5a227a3813e283de9bb8a0a0887ccc8597f252210bafae1ae41a3d9f91743b01` | same | Yes |
| Table 2 JSON | `3a67b8960c8f380b85332362150cffd0a900e9cf039699ec111ddeb2ba194bb8` | same | Yes |
| DEX decode CSV | `917c5f92c7a6bf3ac61d784425ad38b6c07accf7f493c2b8d4e5394e28c581f4` | same | Yes; 143 protocol/product rows |
| DEX decode Markdown | `c6eac711e14a90b13260948da919aa4d7d17c13d3c48957c727108c2b841cbb6` | same | Yes |
| DEX decode JSON | `03503a86357aa206aa533c2399784be6c6f18c4cfcc8c6904f3344d0c4b33eba` | same | Yes |

QC JSON hashes are Run 1 `975baf2e73f67f077efee245a12a3bd286db59dc3d9501bfd9ec8b7485eb29b8` and Run 2 `9acdb7753deaedcf4ee966d1e25064b7fb2d9d4b3377ba39bda8d9910e5d8f8e`. The report timestamps differ; both regenerate the identical quality-by-range CSV and downstream outputs.

The quality manifest contains 15 rows: one M1 pipeline baseline, two separately named M2-01 bounded pilots, four M2-02 sampled clusters, and eight M2-02 boundary buffers. It rechecks 75 Parquets total across M1/M2 (5 M1 baseline + 10 M2-01 + 60 M2-02); 70 belong to M2. The 14 M2 ranges comprise two M2-01 pilot ranges and twelve M2-02 pilot ranges. The earlier e1064 manifest-digest discrepancy remains preserved and is reconciled by its separate verified erratum.

The DEX decoder scanned 421,498 registered candidate instructions across the 14 M2 ranges. On the e1020 range alone, 52,715 registered candidates comprised 73 decoded, 52,629 unsupported, 11 failed, 0 unknown, and 2 out-of-scope. The 73 decoded rows had no missing pool, input mint, or output mint. These figures describe only registered candidates in saved pilot ranges; they do not measure all Solana swaps or DEX/pool-universe coverage. Boundary buffers stay separate from the sample denominator.

The pinned-container unit suite passed twice, 43/43 tests (3.219 s and 2.920 s). M2-06 QC itself passed twice and revalidated the existing M2-04 source panel and M2-05 local-only smoke evidence; neither completed task was re-collected. No RPC, Dune query, HPC, or Slurm job was run for this QC refresh.

## Reproduction

Use the existing SolMEVBuilder distro and pinned SIF. These commands only read saved E:-backed Parquets/reports and write small reports under the repository evidence directory.

```powershell
wsl.exe -d SolMEVBuilder -u root -- apptainer exec --cleanenv --env TMPDIR=/repo/research/solana/data/tmp --env TMP=/repo/research/solana/data/tmp --env TEMP=/repo/research/solana/data/tmp --bind /mnt/e/BlockChain/NCKH_BlockChain:/repo /mnt/e/BlockChain/NCKH_BlockChain/research/solana/environment/build/solmev.sif /opt/venv/bin/python /repo/research/solana/pipeline/m2_06_qc.py --run-label m2-window-r1
wsl.exe -d SolMEVBuilder -u root -- apptainer exec --cleanenv --env TMPDIR=/repo/research/solana/data/tmp --env TMP=/repo/research/solana/data/tmp --env TEMP=/repo/research/solana/data/tmp --bind /mnt/e/BlockChain/NCKH_BlockChain:/repo /mnt/e/BlockChain/NCKH_BlockChain/research/solana/environment/build/solmev.sif /opt/venv/bin/python /repo/research/solana/pipeline/m2_06_qc.py --run-label m2-window-r2
```

For each QC report, run `m2_06_table2.py` with the matching `m2-06-quality-by-range-20261114-m2-window-r{1,2}.csv` and `m2-06-data-quality-20261114-m2-window-r{1,2}.json`, using a distinct output directory. Run `m2_06_dex_decode.py` with those same inputs and another distinct output directory.

## Evidence and remaining DoD

- Run 1 QC: [`m2-06-data-quality-20261114-m2-window-r1.json`](m2-06-data-quality-20261114-m2-window-r1.json) and [`m2-06-quality-by-range-20261114-m2-window-r1.csv`](m2-06-quality-by-range-20261114-m2-window-r1.csv).
- Run 2 QC: [`m2-06-data-quality-20261114-m2-window-r2.json`](m2-06-data-quality-20261114-m2-window-r2.json) and [`m2-06-quality-by-range-20261114-m2-window-r2.csv`](m2-06-quality-by-range-20261114-m2-window-r2.csv).
- Table 2 outputs: [`CSV`](table2-m2-window-r1/m2-06-table2-pilot.csv), [`Markdown`](table2-m2-window-r1/m2-06-table2-pilot.md), [`JSON`](table2-m2-window-r1/m2-06-table2-pilot.json). Run 2 copies have identical checksums.
- DEX outputs: [`CSV`](dex-decode-m2-window-r1/m2-06-dex-decode-by-range.csv), [`Markdown`](dex-decode-m2-window-r1/m2-06-dex-decode-by-range.md), [`JSON`](dex-decode-m2-window-r1/m2-06-dex-decode-by-range.json). Run 2 copies have identical checksums.

The current QC is complete for the saved pilot evidence, not the study dataset. Keep M2-06 **Chờ kiểm chứng** until approved Tier-A and complete Tier-B ranges, a defensible DEX/pool denominator, and a real Dune export (if that comparison remains a DoD item) are available.
