# M2-01 — Tier A source preflight

## Status

**Candidate-source preflight: 6/6 passed. Full Tier A collection: not started.**

The six draft candidate epochs from the M1-05/Todo inventory were checked
without downloading their CAR bodies. For each epoch, the preflight rechecked
the Old Faithful CAR sidecars, HTTP range support, CARv1 header/root CID, and
content length, then validated the public slot-index format, sorted uniqueness,
epoch boundaries, byte size, and SHA-256. It created one portable reader config
per candidate under `pipeline/configs/m2-01/` and put the shared index at the
path expected by the J1 worker. Existing M1/M2 indexes were reused/copied; the
three absent indexes were fetched once. Total local E-disk use for this
preflight was approximately 24.83 MiB, including those indexes and small
reports/configs. The final report records the exact filesystem free-space
snapshot.

| Draft epoch | Candidate interpretation | Slot range `[start,end)` | CAR size (bytes, HEAD) | In-epoch index rows | Slots without index entry | CAR header / root |
|---:|---|---:|---:|---:|---:|---|
| 854 | Contains 2025-09-25 by the M1-05 finalized-RPC date mapping; not a validator-level BAM treatment date | 368,928,000–369,360,000 | 603,146,347,310 | 431,763 | 237 | Pass |
| 1020 | Todo/M2 candidate; protocol role not verified | 440,640,000–441,072,000 | 1,083,582,470,456 | 431,527 | 473 | Pass |
| 1024 | Todo/M2 candidate; protocol role not verified | 442,368,000–442,800,000 | 919,599,891,804 | 431,649 | 351 | Pass |
| 1037 | Todo/M2 candidate; protocol role not verified | 447,984,000–448,416,000 | 745,801,651,345 | 431,792 | 208 | Pass |
| 1053 | Todo/M2 candidate; protocol role not verified | 454,896,000–455,328,000 | 627,293,342,751 | 431,893 | 107 | Pass |
| 1064 | Alpenglow candidate in Todo; activation timing not verified | 459,648,000–460,080,000 | 465,879,819,491 | 430,954 | 1,046 | Pass |

Every Old Faithful index had one preceding-boundary slot; it is recorded
separately and excluded from the in-epoch row count. “Slots without index
entry” is deliberately not labelled as missing block data: this preflight
cannot distinguish a legitimate skipped slot from an omission by the archive
index. The source check proves metadata/header availability, not full CAR
completeness; the published whole-file SHA-256 was matched to its sidecar but
the multi-hundred-GB CAR body was not downloaded or rehashed.

The machine-readable checksums, CAR metadata/headers, slot-index row
counts, candidate roles and configuration hashes are in
[`source-preflight-20261113.json`](source-preflight-20261113.json). The command
is reproducible in WSL with the existing SIF. These are Linux paths on the
E-backed filesystem, not Windows paths passed into a Linux shell:

```bash
export SOLMEV_SOLANA_ROOT=/mnt/e/BlockChain/NCKH_Blockchain/research/solana
export SOLMEV_DATA_ROOT="$SOLMEV_SOLANA_ROOT/data"
export SOLMEV_SIF_PATH="$SOLMEV_SOLANA_ROOT/environment/build/solmev.sif"
apptainer exec --cleanenv \
  --bind "$SOLMEV_SOLANA_ROOT:/work/solana" \
  --bind "$SOLMEV_DATA_ROOT:/data" \
  "$SOLMEV_SIF_PATH" \
  /opt/venv/bin/python /work/solana/pipeline/epoch_preflight.py \
    --data-root /data \
    --measurement /work/solana/validation/m1-05-tier-a-car-sizes-20261113.json \
    --template-config /work/solana/pipeline/configs/pilot-epoch1064.json \
    --output /work/solana/pipeline/evidence/m2-01/source-preflight-20261113.json
```

The script has a 1-GiB minimum free-space guard and a 32-MiB slot-index limit.
Do not use this source preflight as permission to collect full epochs.

## Full-collection gate recheck — 2026-11-13

A fresh local capacity read reported 32,774,672,384 bytes free on E: (PowerShell
`Get-PSDrive -Name E`). The smallest of the six candidate CARs is epoch 1064 at
465,879,819,491 bytes, about 14.21 times that free space; the other five are
larger. The earlier 6/6 result is only metadata/header/index preflight, and no
CAR body, Tier-A range, or Tier-A Parquet was downloaded or created.

The machine-readable recheck is
[`collection-gate-recheck-20261113.json`](collection-gate-recheck-20261113.json).
S-01 has not established the validator-level BAM treatment start or approved a
final Tier-A manifest, and S-05 has not verified UIT quota/runtime. The result
is therefore **NO-GO for full-epoch local ingest**; M2-01 remains
**Chờ kiểm chứng**. Do not interpret a successful preflight as permission to
start a full CAR transfer.

## Why M2-01 remains pending

- **S-01 is still open.** The date-to-epoch mapping places 2025-09-25 in epoch
  854; it does not identify the actual BAM adoption date for every validator.
  The roles of 1020/1024/1037/1053 and the Alpenglow activation window also
  require the feature-gate/ledger evidence requested by S-01. No final window
  manifest was produced.
- **Leader history is incomplete in the checked source.** The public
  leader-schedule source used by M2-03 did not publish epochs 1020/1024, and the
  standard historical `getLeaderSchedule` endpoint returned `null`. A second
  source or reconstruction is required before claiming full leader coverage.
- **S-05 is still open.** The M1-05 estimate is 8.188 TB for one copy of the
  raw-plus-Parquet M2 plan with its provisional margin; mirroring the six
  candidate CARs alone is about 4.445 TB. E has about 30.8 GiB free. UIT quota,
  filesystem, Slurm and Apptainer access have not been verified, so no full CAR
  or epoch-wide Parquet was downloaded.

Accordingly, M2-01 is **Chờ kiểm chứng**. The six configs are source configs,
not approved event windows or evidence that an epoch has been collected.
