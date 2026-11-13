# M2-02 — Tier-B sampling plan and source preflight

## State

**Sampling plan and source preflight: 40/40 passed. Tier-B block/Parquet collection: not started.** The Notion task remains **Chờ kiểm chứng** because the deliverable is a Parquet sample and the S-01/S-05 gates are still open.

## Sampling frame and realized rate

The requested UTC interval is `[2025-02-01, 2026-12-01)`. On 2026-11-13 the finalized RPC reported epoch 1085. The epoch containing the start date (735) is only partially inside the interval, so the plan begins with the next complete epoch, 736. It samples from the 349 complete epochs 736–1084 and is truncated before the incomplete current epoch.

The frozen draft design uses seed `20261113`, namespace `SolanaMEV-M2-02-v1`, SHA-256 rank without replacement, and four chronological equal-epoch-count strata. Ten epochs are selected per stratum. Inside each selected epoch, 675 of 6,750 clusters are selected, where each cluster is 64 slot positions. This is exactly 10% of slot positions within the 40 selected epochs: 27,000 clusters or 1,728,000 sample slots.

Because the epoch stage selects only 40 of 349 eligible epochs, the realized coverage over the **entire eligible frame** is 1,728,000 / 150,768,000 = **1.1461%**, not 10%. The report records both the within-selected-epoch rate and the full-frame rate. Epoch-level and cluster-level inclusion probabilities are recorded separately and their product is the per-slot inclusion probability for weighting.

One adjacent 64-slot cluster is added on each side of each sampled contiguous run when it is outside the sample. These buffers total 46,185 clusters / 2,955,840 slots and are excluded from the sample denominator. The J1 plan contains 73,185 non-overlapping 64-slot windows in 625 units, capped at 10,000 slots and 128 ranges per unit.

## Source and local-storage checks

All 40 selected Old Faithful sources passed sidecar, content-length, CARv1 root CID, HTTP range, and slot-index checks. The indexes total 172,516,370 bytes; some were already present locally and reused. The retry of epoch 1059 passed after its first index request timed out. Index rows are block-presence entries; an absent slot-index row is not classified as an archive omission or skipped slot.

No CAR body or raw block response was downloaded. No Parquet was generated and no Slurm job was submitted. This run used 32,751,616 additional bytes on E; 32,852,631,552 bytes remained free at the end. The validated index total is larger than the incremental disk use because pre-existing indexes were reused.

The M1-05 linear estimate with its provisional 25% margin projects raw plus Parquet storage at 3,275,345,793,960 bytes without buffers and 8,878,006,738,184 bytes with buffers. These are projections, not measured M2 storage or proof of UIT capacity.

## Artifacts and checksums

- This source/provenance report: [`tier-b-sampling-manifest-20261113.json`](tier-b-sampling-manifest-20261113.json), SHA-256 `365e3abc630f050cb4479fc4fdd1541c89ec193aba93316953e40061cc65024f`.
- Source-window manifest on the E-backed ignored data filesystem: `data/raw/m2-02/tier-b-source-windows.json`, SHA-256 `b14de7a0fbab358ef23d091a902609f7a51f7e0c2e0f991c8205b78c8ac39a62`.
- J1 job plan on the E-backed ignored data filesystem: `data/raw/m2-02/tier-b-job-plan.json`, plan SHA-256 `5330cf8f104a94b96ea07ecb5dddaf6b1893cf41310b728b5084a44ef75cec6b`.
- Per-epoch source configurations: `pipeline/configs/m2-02/epoch-<epoch>.json`; every path and SHA-256 is listed in the report.
- Slot indexes and per-epoch preflight checkpoints remain under ignored `data/raw/` and are not committed.

## Reproduction

From PowerShell, run the existing E-backed WSL2/Apptainer image. The command validates public sources and compiles the plan; it does not collect CAR bodies or Parquet.

```powershell
wsl -d SolMEVBuilder -- bash -lc 'apptainer exec --cleanenv --bind /mnt/e/BlockChain/NCKH_BlockChain/research/solana:/work/solana --env PYTHONDONTWRITEBYTECODE=1 --env TMPDIR=/work/solana/data/tmp --env TMP=/work/solana/data/tmp --env TEMP=/work/solana/data/tmp /mnt/e/BlockChain/NCKH_BlockChain/research/solana/environment/build/solmev.sif python /work/solana/pipeline/tier_b_sampling.py --data-root /work/solana/data'
```

The script reuses prior source checks only when the report, source configs, and slot indexes match their checksums. Add `--refresh-source-preflight` to contact every source again.

## Remaining gates and interpretation limits

- **S-01:** the four strata are time quartiles, not verified protocol treatment windows. The partial start epoch is excluded. Do not treat this draft selection as a frozen causal design.
- **S-05:** UIT SSH/VPN, quota, Slurm, storage, and GPU/MIG capacity remain unverified. No HPC work is authorized by this local source preflight.
- There is no Tier-B Parquet, DEX/leader distribution comparison, or empirical estimate of rare-event coverage yet. Cluster sampling can miss cross-window activity; buffers are retained for later boundary checks but are not observations in the sampling denominator.
- If the research requirement means 10% of every slot in the full 349-epoch frame, this plan does not satisfy that interpretation. It applies 10% within each of 40 sampled epochs and reports the resulting 1.1461% frame coverage explicitly.

Accordingly, M2-02 is **Chờ kiểm chứng**, not complete.
