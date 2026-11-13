# Old Faithful CAR to Parquet pilot

This pipeline reads a reproducible 2,000-slot window from the official Old Faithful epoch 1064 CAR, writes raw block-response checkpoints, and exports typed Parquet tables. It uses the official `faithful-cli` RPC server against the CAR and indexes over HTTP range requests. The full CAR is about 466 GB, so this workflow does not download the whole epoch.

## Scope and safety rules

- Pilot range: slots **459648000–459649999**, inclusive (2,000 slots).
- Source identity is pinned by the official epoch CID and published SHA-256 in `configs/pilot-epoch1064.json`.
- The reader checks the remote `.cid` and `.sha256` metadata, HTTP range support, CARv1 header and root CID. It records that the full-file SHA-256 is published by Old Faithful but is not recomputed locally.
- `faithful-cli` is pinned to v0.7.34 and checked against the SHA-256 published for its Linux amd64 release.
- `checkpoint.jsonl` plus one gzip JSON response per present slot lets the run resume. A slot listed as skipped is recorded as skipped; a failed read for a slot listed as present is recorded as `fetch_error`, never silently converted into a skip.
- Every transaction index is the zero-based position in the unfiltered full block. Instructions are a separate table. Exact raw token amounts stay decimal strings.
- The automated decoder only attempts Raydium CPMM `swap_base_input`. Other registered pool/curve instructions remain `unsupported`; missing decimals, transfer evidence, or account mappings stay `unknown`/`ambiguous`. Transaction fee is recorded; protocol fee is null unless separately evidenced.

## Run on the prepared WSL2 / Apptainer environment

From PowerShell at `E:\BlockChain\NCKH_BlockChain`:

```powershell
wsl -d SolMEVBuilder -u root -- apptainer exec --cleanenv `
  --bind /mnt/e/BlockChain/NCKH_BlockChain/research/solana:/work/solana `
  /mnt/e/BlockChain/NCKH_BlockChain/research/solana/environment/build/solmev.sif `
  /opt/venv/bin/python /work/solana/pipeline/run_pilot.py
```

The script downloads and verifies the pinned `faithful-cli` binary if it is missing, validates the remote CAR metadata/header, starts the local Old Faithful RPC server, compares `getBlocks` with the epoch slot index, and fetches the selected window with eight concurrent block requests. For a restartable connectivity smoke run, use `--max-present-blocks 2`; then rerun without that option to complete the same window from saved responses.

Cached responses are processed one at a time to avoid retaining the decompressed full window in RAM. The 2,000-slot resource replay and its local CPU/RSS measurements are recorded in `../validation/m1-05-resource-benchmark.json`; this benchmark reprocessed saved responses and did not download a full CAR or run on UIT HPC.

No private RPC URL or API key is required. The source is read-only. The complete CAR is not copied to disk.

## Outputs

Raw and checkpoint data are written below:

```text
data/raw/epoch=1064/slot_range=459648000-459649999/
  epoch-1064.slots.txt
  epoch-1064-rpc.yaml
  checkpoint.jsonl
  faithful-cli.log
  blocks/slot-<slot>.json.gz
```

Each run writes:

```text
data/derived/epoch=1064/slot_range=459648000-459649999/run=<UTC timestamp>/
  slots.parquet
  transactions.parquet
  instructions.parquet
  swaps.parquet
  errors.parquet
  qc.json
  manifest.json
  audit_report.json
  rpc_validation.json
  explorer_review.csv
  run.log
```

`slots.parquet` has one row for each requested slot and distinguishes `present`, `skipped`, and `fetch_error`. `transactions.parquet` includes signature, full-block transaction index, status, fee payer, lamport fee, balances and instruction counts. `instructions.parquet` preserves top-level and inner instruction provenance. `swaps.parquet` reports decoded evidence and unsupported/unknown candidates separately. `manifest.json` records source IDs, tool hashes, output hashes and row counts.

The task's explorer cross-check is a separate acceptance gate. The CAR run manifest records `explorer_crosscheck: pending` as of ingestion time; the later browser-rendered UI review and screenshots are recorded separately in `../validation/explorer-ui-20261113/`.

## M1-03 pilot evidence

Run `20261112T213943766014Z` completed for epoch 1064, slots 459648000–459649999 inclusive. The official epoch CAR is 465,879,819,491 bytes, so the pipeline used the official `faithful-cli` JSON-RPC server over HTTP Range CAR/index reads instead of downloading the full CAR. The manifest records the published whole-file SHA-256; the local run validated the remote metadata, CARv1 header/root CID, and range support, but did not recompute a whole-file hash.

| QC measure | Result |
|---|---:|
| Requested / processed slots | 2,000 / 2,000 |
| Present blocks / skipped slots / fetch errors | 1,988 / 12 / 0 |
| Transactions / unique signatures | 2,369,349 / 2,369,349 |
| Instructions | 7,864,175 |
| Registered pool/curve instruction candidates | 524,728 |
| Decoder statuses | 1,319 decoded; 522,931 unsupported; 74 out-of-scope; 400 failed; 4 unknown |
| Parse/QC errors | 0 |

The 400 `failed` candidate rows join to failed transactions, so committed token movement is unavailable. The 4 `unknown` rows contain an unexpected 40-byte `swap_base_input` payload and remain unclassified. `unsupported` includes other DEX/launch-curve products without an implemented decoder; they are not treated as validated swaps.

Independent post-run audit confirmed the exact 2,000-slot range and match to the official `slots.txt` index, checkpoint hash and coverage, unique transaction signatures, all Parquet row counts/checksums/schema version, and compressed plus decompressed hashes for all 1,988 raw block responses. The audit is `data/derived/epoch=1064/slot_range=459648000-459649999/run=20261112T213943766014Z/audit_report.json`.

Three deterministic decoded transaction samples were queried from the public Solana mainnet RPC with `getTransaction` at finalized commitment. All three matched slot, full-block transaction index, success status, fee payer, fee, Raydium CPMM program, token decimals and exact input/output token transfers; details are in `../data/derived/epoch=1064/slot_range=459648000-459649999/run=20261112T213943766014Z/rpc_validation.json`. The browser-rendered Solana Beach UI review also matched full signature, slot, success status, fee, fee payer and CPMM program for all three samples. Its screenshots, parsed checks and SHA-256 values are in `../validation/explorer-ui-20261113/`. The explorer default view does not expose all token transfer fields; those remain covered by the finalized RPC check. The initial direct Solscan and Solana Explorer requests were blocked, but the alternative UI review completes the sample cross-check.

To reproduce the UI capture on a Windows machine with Chrome, run `../validation/capture_m1_03_explorer_review.ps1` with the pilot's `explorer_review.csv` as `-InputCsv` and an output directory as `-OutputDir`. It uses an isolated headless Chrome profile and does not bypass site challenges.

Official source references: [Old Faithful OF1 file layout](https://docs.old-faithful.net/references/of1-files), [Old Faithful `faithful-cli` RPC reference](https://docs.old-faithful.net/references/cli-arguments), and [yellowstone-faithful project](https://github.com/rpcpool/yellowstone-faithful).

## M2-03 leader-schedule source pilot

The historical `getLeaderSchedule` RPC probe is not sufficient for the older
draft epochs: the standard mainnet endpoint returned `null` for epochs 1020
and 1024. A separate public history source is available through Marinade's
snapshot-parser output bucket. The project documents that schedule rows are
reconstructed from `epoch_stakes(epoch)`, keyed by vote account with node
identity and stake vintage included; see the [source-pilot report](evidence/m2-03/README.md).

The pilot script `leader_schedule.py` downloads only the small JSON schedule
objects and Old Faithful slot indexes, never CAR bodies. It validates GCS
length/MD5, computes SHA-256, checks one schedule row per slot and stake-vintage
fields, compares the assignments to archived block-slot presence, then writes
`leader_schedule.parquet`, `leader_epoch.parquet`, and a local manifest. Full
raw/Parquet outputs stay under ignored `data/`; compact source and run reports
are kept in `evidence/m2-03/`.

The current source probe is a feasibility pilot, not a finalized Tier A/B
selection. Epochs 1037, 1053, and 1064 are source-available; 1020 and 1024 were
not published at the checked bucket paths. S-01 must verify feature-gate and
protocol dates before M2-01 can freeze the windows. The schedule indicates
assignment only; archived block presence is tracked separately and does not
establish BAM adoption.

The epoch 1064 Old Faithful index includes one slot immediately before the
schedule range. The exporter records it as a boundary overlap and excludes it
from epoch counts; it does not label it as a schedule gap or silently discard
the source row.

The three-epoch source/export/QC pilot for 1037, 1053, and 1064 produced
1,296,000 schedule rows and a compact checksum report at
[`evidence/m2-03/pilot-run-20261113.json`](evidence/m2-03/pilot-run-20261113.json).
The detailed status, source availability, and limitations are in the
[M2-03 evidence note](evidence/m2-03/README.md). This remains a source pilot;
S-01 has not locked the final event windows, and 1020/1024 are unavailable from
the checked historical endpoints.

## M2-05 J1 job array, checkpoint and manifest

`j1_jobs.py` compiles a reviewed source-window manifest into deterministic
array units of at most approximately 10,000 requested slots. It pins plan and
config hashes, rejects overlapping windows within an epoch, tracks unit
attempts/checkpoints, and validates child QC plus Parquet checksums/row counts
before publishing each `.tmp` range directory by atomic rename. See the [job
runner guide](../jobs/README.md) and [M2-05 evidence note](evidence/m2-05/README.md).

The offline smoke passed using only synthetic rows and a stub worker subprocess;
it made no RPC calls and submitted no HPC jobs. It validates retry/resume and
the output publisher, not real-source throughput or cluster behavior. The real
source windows remain unapproved pending S-01, and UIT Slurm/storage/Apptainer
remain unverified pending S-05. M2-05 is therefore waiting for verification.

## M2-01 Tier-A source preflight

`epoch_preflight.py` checked the six draft candidate epochs (854, 1020, 1024,
1037, 1053, 1064) against Old Faithful CAR sidecars/header/range support and
public slot indexes. All six preflights passed; CAR bodies were not downloaded.
It generated per-epoch source configs and a checksummed provenance report in
[`evidence/m2-01/`](evidence/m2-01/). The index is a block-presence index, so
slots without an index row are not automatically labelled missing data.

This is source readiness only. S-01 has not verified actual protocol feature
activation/validator adoption or approved final windows; the M2-03 leader
schedule source is unavailable for draft epochs 1020 and 1024; and S-05 has not
verified enough HPC capacity for the multi-terabyte full-epoch collection.
M2-01 remains waiting for verification, not collected.

To independently rerun the local checksum, slot-coverage, signature-uniqueness and Parquet audit on the prepared WSL2 / Apptainer environment:

```powershell
wsl -d SolMEVBuilder -u root -- apptainer exec --cleanenv `
  --bind /mnt/e/BlockChain/NCKH_BlockChain/research/solana:/work/solana `
  /mnt/e/BlockChain/NCKH_BlockChain/research/solana/environment/build/solmev.sif `
  /opt/venv/bin/python /work/solana/pipeline/audit_pilot.py `
  /work/solana/data/derived/epoch=1064/slot_range=459648000-459649999/run=20261112T190207668271Z `
  --raw-dir /work/solana/data/raw/epoch=1064/slot_range=459648000-459649999 `
  --slot-index /work/solana/data/raw/epoch=1064/slot_range=459648000-459649999/epoch-1064.slots.txt
```

## M2-02 Tier-B sampling plan

`tier_b_sampling.py` fixes a reproducible 40-epoch, two-stage sample for the requested 2025-02–2026-11 window. It ranks epochs and 64-slot clusters with SHA-256 and seed `20261113`, records each slot's inclusion probability, adds adjacent boundary clusters, validates public Old Faithful metadata/indexes, and compiles a bounded J1 plan. See the [M2-02 evidence note](evidence/m2-02/README.md) and [machine-readable report](evidence/m2-02/tier-b-sampling-manifest-20261113.json).

The preflight passed for 40/40 selected epochs. The 10% rate applies within the 40 selected epochs; the realized rate across the full 349-epoch frame is 1.1461%. Boundary buffers are 2,955,840 slots and are excluded from the sample denominator. No CAR body, block response or Parquet was collected, and no Slurm job was submitted. S-01 treatment windows and S-05 UIT capacity remain unresolved, so this is a sampling/source plan and M2-02 remains waiting for verification.
