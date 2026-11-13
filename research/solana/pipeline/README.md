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

A bounded external producer spot-check now compares first/midpoint/final pages
of a public historical block API against the saved schedule for those three
epochs: 849/849 sampled identities match. Provider and Old Faithful block
counts agree for 1037/1053; at 1064 the provider reports 590 fewer block rows.
The discrepancy is unresolved, and these produced-block rows cannot assign a
leader to skipped slots. See
[`evidence/m2-03/leader-crosscheck-20261113.json`](evidence/m2-03/leader-crosscheck-20261113.json).

Alternative public RPC availability was also checked: unauthenticated Ankr and Alchemy docs-demo calls for e1020 returned HTTP 403 (no schedule result), while the earlier OnFinality call returned 429. These are access/rate-limit responses, not evidence that schedules are absent. The paid Trawl service is not treated as a free independent source. See the [probe report](evidence/m2-03/alternative-rpc-probe-20261113.json); M2-03 remains waiting for the final window list and a usable source for missing epochs.

Pipe documents free/no-key leader and slot performance endpoints, so it was
checked as an additional public lead. A bounded probe of service status,
epochs 1020/1024, and an 11-slot range timed out on all four requests; no
response schema or slot map was observed. The docs also do not establish a
complete assigned-leader map for unproduced slots. See the
[probe report](evidence/m2-03/pipe-leader-endpoint-probe-20261113.json) and
[bounded source review](evidence/m2-03/alternative-schedule-source-review-20261113.md).
M2-03 remains waiting for an accessible, complete source and the final window list.

## M2-05 J1 job array, checkpoint and manifest

`j1_jobs.py` compiles a reviewed source-window manifest into deterministic
array units of at most approximately 10,000 requested slots. It pins plan and
config hashes, rejects overlapping windows within an epoch, tracks unit
attempts/checkpoints, and validates child QC plus Parquet checksums/row counts
before publishing each `.tmp` range directory by atomic rename. See the [job
runner guide](../jobs/README.md) and [M2-05 evidence note](evidence/m2-05/README.md).

The offline smoke passed using only synthetic rows and a stub worker subprocess;
it made no RPC calls and submitted no HPC jobs. A fresh revalidation found and
fixed a stale smoke fixture that omitted source index bounds; the rerun now
asserts that those bounds survive range splitting. It validates retry/resume
and the output publisher, not real-source throughput or cluster behavior. See
the [rerun report](evidence/m2-05/smoke-rerun-20261113.json). The real source
windows remain unapproved pending S-01, and UIT Slurm/storage/Apptainer remain
unverified pending S-05. M2-05 is therefore waiting for verification.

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

A fresh E: capacity check found 32,774,672,384 bytes free, versus
465,879,819,491 bytes for the smallest candidate CAR (epoch 1064). No full CAR
was downloaded; see the [collection gate recheck](evidence/m2-01/collection-gate-recheck-20261113.json).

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

The preflight passed for 40/40 selected epochs. The 10% rate applies within the 40 selected epochs; the realized rate across the full 349-epoch frame is 1.1461%. Boundary buffers are 2,955,840 slots and are excluded from the sample denominator. The preceding collection status is a snapshot from 2026-11-13, when no CAR body, block response or Parquet had been collected.

On 2026-11-14, a bounded local pilot collected all 12 planned pilot windows across the four time strata: 4 sample clusters and 8 adjacent buffers (768 requested slots). The independent local audit passed, and four sampled blocks matched a public mainnet RPC on transaction count/order, first-transaction fee and status. The full 40-epoch Tier-B Parquet remains uncollected; S-01 design approval and S-05 UIT capacity remain unresolved. M2-02 stays **Chờ kiểm chứng**. See the [pilot evidence and acceptance table](evidence/m2-02/README.md).

## M2-04 validator BAM and client history

`bam_history.py` snapshots current and delinquent vote accounts, derives the Jito Validator History PDA for each account, and parses the epoch-indexed BAM connection byte separately from the client/version fields. It recorded epochs 736–1084 for 699 vote accounts in the finalized snapshot at current epoch 1085. The identity-level gzip CSV and account-response checkpoints stay under ignored `data/`; the committed evidence contains only aggregate per-epoch coverage and a checksum-pinned summary.

The BAM byte is interpreted as 0 = not connected, 1 = connected, and 255/missing/unrecognized = unknown. Five public Kobe API spot checks agreed on client IDs/labels; that response did not contain the BAM field, so BAM status is sourced from the finalized on-chain account. Status coverage is 32.39% over the 243,951-cell frame and 30.42% within the 40 M2-02 sample epochs. There are no fully observed validators across the frame, and both 0→1 and 1→0 transitions occur. This panel is not the historical network universe and does not qualify M4 DiD cohorts. See the [M2-04 evidence note](evidence/m2-04/README.md), [aggregate report](evidence/m2-04/m2-04-summary-20261113.json), and [epoch coverage CSV](evidence/m2-04/m2-04-epoch-coverage-20261113.csv).

To rebuild only the compact Git evidence from the saved local raw report, without RPC calls:

```powershell
python research\solana\pipeline\bam_history.py `
  --evidence-from-report research\solana\data\raw\m2-04\run-20261113T120658Z\m2-04-history-report.json
```

The expanded `validator-history-program-accounts` panel enumerated 3,711 initialized Jito ValidatorHistory accounts in a finalized `getProgramAccounts` snapshot at context slot 468,945,945. All 3,711 account histories were fetched, and PDA mappings were checked against the vote-account keys. Its 349 x 3,711 frame has 28.55% observed BAM status; all 3,711 cells at epoch 854 remain unknown (3,048 unset and 663 missing). In the 40 M2-02 epochs, status coverage is 26.77%. A cross-check of 236,971 cells for 679 accounts shared with the old panel matched exactly for both status and client type. This reduces dependence on current-validator membership but does not reconstruct a complete historical validator universe or enable DiD. See the [expanded-panel summary](evidence/m2-04/m2-04-program-panel-summary-20261113.json) and [epoch coverage](evidence/m2-04/m2-04-program-panel-epoch-coverage-20261113.csv).

An aggregate cross-tab of `client_type_id=6` against BAM status found 74,740 client-label rows across 710 accounts; 820 of those rows have status `not_connected`, and 30,372 are unknown. The earliest such client label in this panel is e832 for one account, with unknown BAM status; this is not a network-wide adoption date. A targeted Jito API request confirmed the e832 software label as BAM (ID 6, version 2.3.4) but also omitted `is_bam_connected`. Jito documents the BAM bit as an epoch-level thresholded connection-rate measure with a configurable threshold and previous-epoch write timing. See the [client/BAM signal report](evidence/m2-04/m2-04-client-bam-signal-20261113.json), [analysis script](../validation/analyze_m2_04_client_bam_signal.py), [targeted API cross-check](../validation/jito-client-label-e832-crosscheck-20261113.json), and [bounded status-source audit](../validation/m2_04_bam_status-source-audit-20261113.md).

The 2026-11-14 offline saved-table audit passes the two M2-04 checklist items for source/coverage measurement and explicit classification limits. This closes M2-04 within that scope; it does **not** make RQ2 eligible for DiD. BAM coverage is 28.55%, epoch 854 is unknown for all 3,711 accounts, and no complete historical cohort or network-wide adoption date is established. See the [acceptance audit](evidence/m2-04/m2-04-acceptance-audit-20261114.json) and [reproducible audit script](audit_m2_04_saved_history.py).

Reproduce or resume the expanded collection with:

```powershell
python research\solana\pipeline\bam_history.py `
  --panel-source validator-history-program-accounts `
  --batch-size 20 --request-delay-seconds 0.75
```

## M2-06 data quality report

`m2_06_qc.py` rechecks the saved M1-03 2,000-slot pilot Parquets and audit, the six M2-03 leader Parquets, and the external producer spot-check. The expanded-history run also validates both M2-04 panels, all 221 account-batch checkpoints, and the exact streaming comparison of their shared validator-epoch cells. It then reports the collection gate per M2 stage. The QC table contains one M1 pilot range as a baseline only; M2-03 provides three leader-schedule epochs (1,296,000 leader-slot rows) but no transaction data. That QC snapshot predates the later M2-01 256-slot Alpenglow-boundary feasibility run. M2-01 now has one bounded block/Parquet slice but no full-epoch Tier-A data; M2-02 still has zero Tier-A/Tier-B block ranges and Parquets. Swap/DEX coverage, epoch downtime, RPC fetch/error rates, and Dune comparison for a complete M2 sample remain unassessed. See the [M2-01 bounded pilot and acceptance note](evidence/m2-01/README.md).

The resulting report is explicitly **partial** and keeps M2-06 at **Chờ kiểm chứng**. It does not relabel the M1 pilot as M2 data, infer Dune discrepancies, or treat leader assignment as block completeness. See the [M2-06 evidence note](evidence/m2-06/README.md), [original QC](evidence/m2-06/m2-06-data-quality-20261113.json), [expanded-panel QC](evidence/m2-06/m2-06-data-quality-20261113-expanded-bam-panel.json), [source-index/Jito-probe QC](evidence/m2-06/m2-06-data-quality-20261113-source-index-and-jito-probe.json), [client-label/Jito cross-check QC](evidence/m2-06/m2-06-data-quality-20261113-client-bam-jito-crosscheck.json), and [BAM-source-semantics QC](evidence/m2-06/m2-06-data-quality-20261113-bam-source-semantics.json).

The 2026-11-14 post-pilot refresh adds a 14-row range table (M1 baseline + one M2-01 bounded pilot + 12 M2-02 pilot ranges) and verifies 65 M2 Parquet outputs by hash, byte size and row count. It records 4/4 independent M2-02 block spot checks and preserves the original M2-01 summary's manifest digest mismatch. A separate erratum now reconciles that field against the saved manifest, QC, audit, and five Parquet files. Full Tier-A/B samples, DEX/pool coverage, and Dune comparison remain incomplete, so M2-06 stays **Chờ kiểm chứng**. See the [post-erratum QC](evidence/m2-06/m2-06-data-quality-20261113-post-manifest-erratum.json), [quality-by-range CSV](evidence/m2-06/m2-06-quality-by-range-20261113-post-manifest-erratum.csv), and [M2-01 digest erratum](evidence/m2-01/alpenglow-boundary-pilot-manifest-erratum-20261114.json).

The `source-index-and-jito-probe` refresh re-hashes the M2-03 40-epoch object catalog, its input manifest and implementation, and the S-01 Jito API probe and implementation. It confirms 40/40 metadata-prefix responses, 7 epochs with a published schedule, 36 with snapshot objects (7 also have schedules), 29 snapshot-only, and 4 with neither. The 50 cataloged snapshot objects total 5,080,796,402,271 compressed bytes; no object bodies were downloaded. The five Jito endpoint samples returned HTTP 200, but the sampled history records lack `is_bam_connected` and the eligibility endpoint is not a validator census. Thus no network-wide treatment start is established, and Tier-A/Tier-B block QC remains unavailable.

The `client-bam-jito-crosscheck` refresh additionally verifies the aggregate M2-04 cross-tab and one saved e832 Jito response. It confirms the software label is `BAM`/ID 6/version `2.3.4`, while the direct status is unknown and the API response omits `is_bam_connected`. The result is one row, not a network-wide estimate; M2-06 remains partial with no Tier-A/Tier-B block ranges or Dune export.

The `bam-source-semantics` refresh records Jito's measurement definition and checks the bounded alternate-source audit. The BAM flag is a thresholded epoch-level rate field with previous-epoch write timing; the historical threshold is not available from the saved panel. The two public alternate archives checked do not establish an independent e854 treatment history.

Reproduce the offline integrity/QC pass with the existing E-backed SIF (the command reads local artifacts and makes no RPC or Slurm calls):

```powershell
wsl -d SolMEVBuilder -u root -- apptainer exec --cleanenv `
  --bind /mnt/e/BlockChain/NCKH_BlockChain:/repo `
  /mnt/e/BlockChain/NCKH_BlockChain/research/solana/environment/build/solmev.sif `
  python /repo/research/solana/pipeline/m2_06_qc.py --run-label expanded-bam-panel
```
## M2-03 historical snapshot source index

The new metadata-only probe script, snapshot_index_probe.py, lists public bucket objects and records generation, size, storage class, and provider MD5 without downloading any object body. It confirms that e1020/e1024 have archived snapshots and stake/validator outputs but no published leader-schedule.json; e1037 has a schedule object. The pinned parser documents reconstruction from epoch_stakes(epoch), but the e1020/e1024 compressed snapshots exceed current free E: capacity and are marked NEARLINE. No reconstruction or large transfer was attempted. Continue only after S-01 locks the windows and S-05 confirms storage, scratch, and quota. See the [M2-03 evidence note](evidence/m2-03/README.md) and [machine-readable probe](evidence/m2-03/snapshot-index-probe-20261113.json).


## M2-03 Tier-B schedule-source availability

The metadata sweep reads all 40 epochs directly from the pinned M2-02 sampling manifest. Seven have a published leader-schedule.json; 29 of the remaining 33 have at least one snapshot object; epochs 741, 744, 746, and 752 have neither a published schedule nor a snapshot object in the bucket listing. The 50 candidate snapshot objects across 36 epochs total 5,080,796,402,271 compressed bytes, including multiple snapshot candidates for some epochs. All are NEARLINE and exceed current local E: capacity individually. These are catalog sizes, not a planned transfer or local-storage measurement. No object bodies were downloaded. At the time of this metadata-only sweep (2026-11-13, before the Tier-B pilot), M2-02 had no Parquet; the later bounded pilot is recorded separately in the [M2-02 evidence note](evidence/m2-02/README.md). Full counts, source generations, and checksums are in the [M2-03 evidence note](evidence/m2-03/README.md) and [manifest-linked probe report](evidence/m2-03/snapshot-index-probe-tier-b-manifest-20261113.json).

## M2-03 historical RPC method cross-check

A five-slot `getSlotLeaders` query worked at the current epoch control but
returned “leader schedule … unavailable” for 1020, 1024, 1037, 1053, and 1064
on both the standard mainnet RPC and PublicNode (10/10 historical requests).
`getBlockProduction` did not provide an alternate e1020 result: one endpoint
returned HTTP 403 and the other rejected the slot range as older than its
retention floor. This is limited source-availability evidence; it does not
replace a full slot-to-leader mapping or establish that no other archive can
provide one. The reproducible probe and report are documented in the
[M2-03 evidence note](evidence/m2-03/README.md).

A bounded review of other public sources found no free independent source with
the required historical slot-level mapping, including skipped slots. The
review distinguishes aggregate validator history and produced-block datasets
from a complete schedule and is recorded in
[alternative-schedule-source-review-20261113.md](evidence/m2-03/alternative-schedule-source-review-20261113.md).

An 8 KiB range check of both e1020/e1024 sidecar types found `stakes.json`
stake-account rows and `validators.json` vote-account rows, both at each
epoch's final slot. The sampled shapes do not provide a key-based vote-account
to node-identity join, and the pinned schedule parser reads the earlier
`epoch_stakes(E)` vintage from E-1. The combination is not established as an
exact schedule input; no full sidecar or snapshot was downloaded. See the
[prefix report](evidence/m2-03/stake-sidecar-prefix-probe-20261113.json) and
[source review](evidence/m2-03/alternative-schedule-source-review-20261113.md).

## Latest M2 offline QC checkpoint — 2026-11-13

The latest labeled QC run verifies the M2-01 capacity report, M2-02 40-epoch
manifest, new M2-03 Pipe probe, M2-04 validator panels, and M2-05 synthetic
smoke rerun. It still reports 0 Tier-A/Tier-B block ranges and Parquets, so
M2-06 remains partial; the only slot-range row is the M1 baseline. See the
[QC report](evidence/m2-06/m2-06-data-quality-20261113-m2-goal-checkpoint.json),
[range table](evidence/m2-06/m2-06-quality-by-range-20261113-m2-goal-checkpoint.csv),
and [evidence note](evidence/m2-06/README.md).
