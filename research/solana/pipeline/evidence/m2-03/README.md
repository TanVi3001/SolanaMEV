# M2-03 leader-schedule pilot evidence

This directory contains compact, versioned source-availability and pilot-run
reports. The full JSON schedules, Old Faithful slot-index files, and Parquet
outputs are local-only under `research/solana/data/` and excluded from Git.

The pilot epochs are 1037, 1053, and 1064 because the public snapshot bucket
currently serves those schedule objects. Epochs 1020 and 1024 were probed and
returned HTTP 404. These epochs are source-probe candidates from the draft, not
final Tier A windows; S-01 must verify the protocol dates first.

An additional read-only RPC source check on 2026-11-13 used the same valid
`getLeaderSchedule(slot, {commitment: finalized})` parameters. The standard
mainnet endpoint and the public PublicNode endpoint both returned `null` for
the 1020/1024 effect-start slots (440,640,000 and 442,368,000). OnFinality
returned HTTP 429 for both requests, so those responses are rate-limit errors,
not evidence that the schedules are absent. This check did not retrieve or
store a schedule.

The schedule publisher is [Marinade's snapshot parser](https://github.com/marinade-finance/solana-snapshot-parser),
pinned in the reports to commit `80676f563d29e43216ea15fe0eb69be65c36c4ce`.
Its documentation says the schedule is rebuilt from `epoch_stakes(epoch)`,
keyed by vote account, with a node identity and the stake vintage recorded.
The repository has no license declaration in its GitHub metadata as checked
on 2026-11-13; the project therefore keeps the large source files local and
records the source/commit rather than redistributing them.

For each fetched epoch the pipeline separately retrieves the Old Faithful
`<epoch>.slots.txt` index, checks sorted unique slot coverage, and adds an
`archived_block_observed` field. A slot assigned to a leader but absent from
that index is counted as a scheduled slot without an archived block. This is
not an assertion about BAM and does not download block bodies. The epoch 1064
index contains one block slot immediately before the schedule's first slot;
the pipeline records it as a boundary overlap and excludes it from epoch
counts instead of silently dropping it or calling it a schedule gap.

## Reproduce

Run the script from the existing SolMEVBuilder WSL distribution inside the
already-built SIF; this does not rebuild the container or CAR data:

```powershell
wsl -d SolMEVBuilder -u root -- apptainer exec --cleanenv `
  --bind /mnt/e/BlockChain/NCKH_BlockChain/research/solana:/work/solana `
  /mnt/e/BlockChain/NCKH_BlockChain/research/solana/environment/build/solmev.sif `
  /opt/venv/bin/python /work/solana/pipeline/leader_schedule.py probe `
  --epochs 1020 1024 1037 1053 1064 `
  --report /work/solana/pipeline/evidence/m2-03/source-probe-20261113.json
```

The fetch command is intentionally limited to the three source-available pilot
epochs. After S-01 finalizes the windows and storage/HPC gates are reviewed, the
same command can accept additional epochs:

```powershell
wsl -d SolMEVBuilder -u root -- apptainer exec --cleanenv `
  --bind /mnt/e/BlockChain/NCKH_BlockChain/research/solana:/work/solana `
  /mnt/e/BlockChain/NCKH_BlockChain/research/solana/environment/build/solmev.sif `
  /opt/venv/bin/python /work/solana/pipeline/leader_schedule.py fetch `
  --epochs 1037 1053 1064 `
  --data-root /work/solana/data `
  --report /work/solana/pipeline/evidence/m2-03/pilot-run-20261113.json
```

The fetch command validates GCS object length and published MD5, computes
SHA-256, writes downloads and Parquet atomically, records output checksums, and
refuses to overwrite a conflicting completed version. It writes 432,000 rows
per epoch and an aggregated leader–epoch Parquet table. It does not fetch the
CAR or any block body.

## Evidence files

- `source-probe-20261113.json` — initial HEAD-only probe, retained as a run trace.
- `source-probe-20261113T1022Z.json` — corrected probe with public RPC results,
  GCS generation and transfer hashes for the five candidate epochs.
- `sif-probe-20261113.json` — one-epoch probe through the existing Apptainer SIF.
- `pilot-run-20261113-1064.json` — original 1064 conversion result.
- `pilot-run-stage-20261113-1037-1053.json` — original 1037/1053 conversion result.
- `pilot-run-20261113.json` — idempotent recheck of all three manifests and
  Parquet row counts/checksums; it did not overwrite the outputs.

The final pilot report covers three epochs and 1,296,000 assigned-slot rows.
All have 432,000 unique schedule assignments and zero schedule gaps. The
Old Faithful index lists 431,793, 431,894, and 430,955 slots for epochs 1037,
1053, and 1064 respectively. Each index includes one slot immediately before
the schedule boundary, so the in-epoch block-index counts are 431,792, 431,893,
and 430,954. The corresponding scheduled slots absent from the in-epoch index
are 208, 107, and 1,046. These are absence-from-archive counts, not transaction
or BAM observations. All three source downloads passed the provider MD5 and
local SHA-256 checks; each Parquet file passed its recorded byte/hash and row
count recheck.

The local pilot occupies 296,386,555 bytes of raw source/index files and
13,346,568 bytes of Parquet. Git contains compact reports and code only; raw
and Parquet bodies remain under the ignored `data/` directory.

## External producer spot-check — 2026-11-13

To check the saved assignment against actual produced blocks, the pipeline
queried the public historical [`/api/blocks-live`](https://dashboards.validblocks.com/api-docs)
endpoint at the first, midpoint, and final pages for each pilot epoch (page size
100, nine requests total, one-second delay). It compared each returned
`(slot, identity)` with that slot's saved schedule `node_pubkey`. This is a
deterministic page sample, not a random sample. The API documents historical
epoch block pages and notes that the service is rate-limited; its underlying
ledger source is not independently certified here.

| Epoch | Sampled producer rows | Producer identity matches | API total blocks | Old Faithful in-epoch block-index slots | Difference |
|---:|---:|---:|---:|---:|---:|
| 1037 | 292 | 292 | 431,792 | 431,792 | 0 |
| 1053 | 293 | 293 | 431,893 | 431,893 | 0 |
| 1064 | 264 | 264 | 430,364 | 430,954 | -590 |

All **849/849** sampled produced-block identities match the saved schedule;
there were no sampled slots missing from the schedule. The API's e1064 total is
590 below the in-epoch Old Faithful slot-index count. The cause is unresolved;
this is recorded as a source coverage/definition discrepancy, not attributed
to missing leaders or a protocol effect. A producer sample validates only
slots with returned blocks and does not supply the assigned leader for skipped
slots.

Reproduce with:

```powershell
python research\solana\pipeline\leader_schedule_crosscheck.py `
  --epochs 1037 1053 1064 --delay-seconds 1.0
```

The script streams the local schedule JSON, so it does not load the 95 MB file
into memory at once. It writes only a compact public-identity sample report.
See [cross-check report](leader-crosscheck-20261113.json), SHA-256
`2f99476f3d90158da563df4a4cebfbf930eea1762b9e01168858fdaa2fe87580` and
[Solana's `getLeaderSchedule` contract](https://solana.com/docs/rpc/http/getleaderschedule).

## Current task status

M2-03 is **awaiting final epoch selection and source coverage**, not complete.
The draft's epochs 1020 and 1024 returned `null` from public mainnet
`getLeaderSchedule` and HTTP 404 from the checked Marinade bucket paths. The
pilot output proves the source/export/QC path for epochs 1037, 1053, and 1064,
but does not replace S-01's protocol-date verification or provide schedules for
the final Tier A/B frame. A leader assignment is not a BAM/runtime label, and
the pilot does not yet join schedule rows to a transaction panel.

The M2-03 task remains in progress until the final research windows are locked,
all required epoch schedules have public evidence or explicit limitations, and
the schedule/epoch outputs have been audited for every selected epoch. The
external spot-check strengthens identity validation for the three existing
pilot schedules, but it does not close the missing 1020/1024 schedules or the
full selected Tier B frame.


## Additional unauthenticated RPC probes — 2026-11-13

A narrow follow-up checked the public Ankr and Alchemy “docs-demo” endpoints for e1020 at slot 440,640,000. Both returned HTTP 403 to the unauthenticated request, so neither returned a schedule result; access denial is not evidence that the schedule is absent. [Trawl](https://trawl.run/) describes a paid Old Faithful scanning service (launch price USD 2/TB), not a free independent archive endpoint, so it is not used as a substitute source. No source among these probes resolves e1020/e1024.

See [machine-readable probe](alternative-rpc-probe-20261113.json), SHA-256 `9dda404685bd998b686282cb0222aa73b1fe82a35c3bcbe69c128d973b9e0c59`. M2-03 remains **Chờ kiểm chứng**. The current evidence is a bounded availability search, not an exhaustive claim that no other archive can provide the schedule.

## Snapshot-bucket index and reconstruction route — 2026-11-13

A metadata-only Google Cloud Storage JSON API listing shows that the e1020 and e1024 prefixes contain historical snapshot inputs even though neither prefix has a published leader-schedule.json. Each prefix has five objects. The e1020 snapshot is 110,149,887,382 bytes; the e1024 snapshot is 111,218,198,613 bytes. Both also list stakes.json, validators.json, and past-validators.json. The comparison prefix e1037 has six objects, including its 94,477,761-byte leader-schedule.json.

The pinned [Marinade parser README at commit 80676f563d29e43216ea15fe0eb69be65c36c4ce](https://github.com/marinade-finance/solana-snapshot-parser/blob/80676f563d29e43216ea15fe0eb69be65c36c4ce/README.md) documents an optional --output-leader-schedule path that rebuilds one row per slot from epoch_stakes(epoch). This makes parsing the available historical snapshot a possible reconstruction route; the metadata listing itself is not a schedule, and no schedule has been reconstructed for e1020 or e1024.

At the local capacity check immediately before this probe, E: had 32,776,765,440 bytes free. Each compressed snapshot object alone is more than three times that amount and is marked NEARLINE. No snapshot or data-object body was downloaded. The 665 MB stakes.json and validator metadata were not tested as sufficient inputs and are not treated as a schedule substitute. Processing the snapshots therefore waits on S-05 verification of UIT storage, scratch, and quota, while S-01 still must lock the protocol windows. Do not stage these objects on E: under the current free-space budget.

The metadata-only probe is reproducible inside the existing SIF and makes no RPC call or object-body download. Run: wsl -d SolMEVBuilder -u root -- apptainer exec --cleanenv --bind /mnt/e/BlockChain/NCKH_BlockChain:/repo /mnt/e/BlockChain/NCKH_BlockChain/research/solana/environment/build/solmev.sif python /repo/research/solana/pipeline/snapshot_index_probe.py --epochs 1020 1024 1037 --report /repo/research/solana/pipeline/evidence/m2-03/snapshot-index-probe-20261113.json

See the [machine-readable listing](snapshot-index-probe-20261113.json), SHA-256 `90bb8974cc50215e7d88c778656017d3b8b23189e5ea6be3e1f5fc2d45b3523f`, and [reproducible probe code](../../snapshot_index_probe.py). M2-03 remains waiting for verification: the snapshot route is identified, but final window selection, resource authorization/capacity, schedule reconstruction, and full-frame audit are still outstanding.

## Tier-B schedule-source sweep — 2026-11-13

The metadata-only probe was rerun from the exact 40-epoch M2-02 sampling manifest (SHA-256 365e3abc630f050cb4479fc4fdd1541c89ec193aba93316953e40061cc65024f). All 40 GCS prefixes returned HTTP 200. Seven epochs have a published leader-schedule.json: 1036, 1038, 1055, 1059, 1060, 1070, and 1072. Twenty-nine of the other 33 epochs have at least one archived snapshot object; epochs 741, 744, 746, and 752 have no snapshot object in the listing. The catalog contains 50 candidate snapshot objects across 36 epochs, totaling 5,080,796,402,271 compressed bytes; several epochs have multiple candidates, so this sum is not a required download size or a storage estimate for one chosen snapshot per epoch.

All listed snapshots are marked NEARLINE and the smallest individual object is 89,769,918,845 bytes, above the 32,776,765,440 bytes free on E: at the capacity check. No object body was fetched. Reconstructing the missing schedules from snapshots remains only a possible route for 29 epochs; the four epochs without snapshot objects require another source. This does not produce Tier-B Parquet and does not pass S-01 or S-05.

Reproduce directly from the hashed M2-02 manifest with the existing SIF: wsl -d SolMEVBuilder -u root -- apptainer exec --cleanenv --bind /mnt/e/BlockChain/NCKH_BlockChain:/repo /mnt/e/BlockChain/NCKH_BlockChain/research/solana/environment/build/solmev.sif python /repo/research/solana/pipeline/snapshot_index_probe.py --manifest /repo/research/solana/pipeline/evidence/m2-02/tier-b-sampling-manifest-20261113.json --report /repo/research/solana/pipeline/evidence/m2-03/snapshot-index-probe-tier-b-manifest-20261113.json --request-delay-seconds 0.25

See [machine-readable sweep](snapshot-index-probe-tier-b-manifest-20261113.json), SHA-256 08b5334fdf6fc34a58b8c21369dc805c6f1f3e492762b82bc3f2f5f64fe0bee1. M2-03 and M2-02 remain waiting for verification: schedule coverage is incomplete, source reconstruction has not been run, and no Tier-B data was collected.

## Historical RPC method cross-check — 2026-11-13

A reproducible, read-only probe checked `getSlotLeaders` against the standard
mainnet RPC and PublicNode. For each endpoint, a five-slot query at the start
of current epoch 1085 returned five leaders, confirming that the method was
available for the current schedule. The same five-slot query at the epoch
starts for 1020, 1024, 1037, 1053, and 1064 returned JSON-RPC error
`-32602: Invalid slot range: leader schedule for epoch … is unavailable` on
both endpoints (10/10 historical requests). This is a bounded test of two
public RPCs, not proof that every provider lacks archival schedules.

The probe also requested `getBlockProduction` for e1020. The standard endpoint
returned HTTP 403; PublicNode returned `firstSlot … is too small` and reported
its minimum retained slot as 467,931,169. The aggregate method cannot replace
the required slot-to-leader map even if a provider returns its per-identity
counts.

Reproduce with:

```powershell
python research\solana\pipeline\probe_slot_leaders_history.py `
  --report research\solana\pipeline\evidence\m2-03\get-slot-leaders-probe-20261113.json
```

The report covers five historical epochs plus a current-epoch control and is
versioned separately from the earlier `getLeaderSchedule` probes. Its SHA-256
is `ec0b73e81f1649a6659858004454cc085b55dad330be35ba7b7bc0a823168e20`.
The method contracts are documented for [`getSlotLeaders`](https://solana.com/docs/rpc/http/getslotleaders)
and [`getBlockProduction`](https://solana.com/docs/rpc/http/getblockproduction).
This does not supply any missing schedule or change M2-03's status.

## Alternative public-source review — 2026-11-13

A bounded documentation review found no free independent source that provides
an exact historical leader assignment for every slot, including slots without
a produced block. DexData's endpoint is limited to the current and next epoch
and requires a key. Mostly Right publishes validator-epoch aggregates such as
assigned/produced/skipped counts through e1052, but not a slot map; its stated
source is Marinade snapshots and its usage rights are unspecified. Solarchive
publishes transaction/account/token Parquet but no documented scheduled-leader
table. Bitquery's full exports are paid; aggregate block data still cannot
assign leaders to skipped slots. The service/source limitations are recorded
in [alternative-schedule-source-review-20261113.md](alternative-schedule-source-review-20261113.md).

This search is bounded, so it does not prove that no suitable archive exists.
No API key was used and no third-party datasets were downloaded. A paid or
authorized archive, or approved snapshot processing capacity, remains needed
for missing slot-level schedules. S-01 must still lock the selected frame.

## Small stake/validator-sidecar prefix check — 2026-11-13

To check whether the smaller public sidecars are an obvious alternative to
the 110+ GB snapshots, a reproducible probe requested only the first 8,192
bytes from `stakes.json` and `validators.json` for e1020 and e1024 (HTTP 206
for all four requests; 32,768 bytes total). Both files report the epoch's final
slot: 441,071,999 for e1020 and 442,799,999 for e1024. Sampled `stake_metas`
rows contain stake-account pubkey, active/activating/deactivating delegation,
and validator identity, but no vote-account key. Sampled pre-Alpenglow
`validator_metas` rows contain vote-account key and stake, but no node identity.

At the pinned parser commit, `stakes.json` is generated from stake accounts at
the snapshot bank slot; the schedule parser separately reads
`epoch_stakes(E)`, which the README documents as captured at the first slot of
E-1. The two sidecar schemas therefore do not establish an exact vote-account
to node-identity join at the schedule vintage. A key-based exact reconstruction
has not been demonstrated. No complete sidecar or snapshot was downloaded.

Run with:

```powershell
python research\solana\pipeline\inspect_stake_sidecar_prefix.py `
  --report research\solana\pipeline\evidence\m2-03\stake-sidecar-prefix-probe-20261113.json
```

See the [machine-readable prefix report](stake-sidecar-prefix-probe-20261113.json),
SHA-256 `b13001f76d566ed6d6df8dfea03946f3e1c3fd33efa66d6f6a4c29af6419b37a`,
the [stake-meta parser](https://github.com/marinade-finance/solana-snapshot-parser/blob/80676f563d29e43216ea15fe0eb69be65c36c4ce/snapshot-parser/src/stake_meta.rs),
the [validator-meta parser](https://github.com/marinade-finance/solana-snapshot-parser/blob/80676f563d29e43216ea15fe0eb69be65c36c4ce/snapshot-parser-validator-cli/src/validator_meta.rs),
and the [schedule parser](https://github.com/marinade-finance/solana-snapshot-parser/blob/80676f563d29e43216ea15fe0eb69be65c36c4ce/snapshot-parser-validator-cli/src/leader_schedule.rs).
This is a schema/vintage feasibility probe, not schedule reconstruction.

## Pipe public performance endpoint check — 2026-11-13

Pipe's service documentation advertises no-key endpoints for leader and slot
performance, describing produced and skipped slots by epoch/slot. This is a
potential lead, but the documentation does not establish that the endpoint
returns the assigned leader for every slot, including slots with no produced
block. A bounded probe sent no API key and requested only the status file,
epochs 1020/1024, and slots 440,640,000–440,640,010; all four requests timed out
after six seconds. No response body or schema was observed. Therefore the
service is not yet counted as a usable source and does not change M2-03 status.

Reproduce with the existing E-backed SIF:

```powershell
wsl -d SolMEVBuilder -u root -- apptainer exec --cleanenv `
  --bind /mnt/e/BlockChain/NCKH_BlockChain/research/solana:/work/solana `
  /mnt/e/BlockChain/NCKH_BlockChain/research/solana/environment/build/solmev.sif `
  /opt/venv/bin/python /work/solana/pipeline/probe_pipe_leader_endpoint.py `
  --epochs 1020 1024 --slot-start 440640000 --slot-end 440640010 `
  --timeout-seconds 6 `
  --report /work/solana/pipeline/evidence/m2-03/pipe-leader-endpoint-probe-20261113.json
```

The compact report is [here](pipe-leader-endpoint-probe-20261113.json),
SHA-256 `aed46519567e23dfe4dbbfa95cf270da121441cf4fd6a34e45efca3af2cfa4f8`.
The probe implementation is
[`probe_pipe_leader_endpoint.py`](../../probe_pipe_leader_endpoint.py).
Pipe's [service page](https://pipe.network/solana/services/perf-stats) lists
the endpoint in its free tier; its [endpoint guide](https://pipe.network/dashboard/docs/solana)
also documents the free tier's request/data limits. No paid plan or credential
was used.

## Predecessor-snapshot metadata check — 2026-11-14

To test whether the missing schedules for e1020/e1024 could use a smaller
adjacent-epoch source, I listed public bucket metadata for e1019/e1023, the
immediately preceding epochs. Both listings returned HTTP 200; neither prefix
contains a published `leader-schedule.json`. Each has one snapshot object in
`NEARLINE`: e1019 is 110,136,239,359 bytes and e1023 is 110,340,259,467 bytes.
E: had 31,309,230,080 bytes free at the check, so either snapshot is more than
3.5 times current free space. No snapshot, stake, validator, or schedule body
was downloaded.

The prefixes also list `stakes.json` (667,751,476 and 661,922,186 bytes) and
`validators.json` (about 1.77 MB each). These small exports are not accepted as
a schedule substitute: the earlier [sidecar prefix audit](stake-sidecar-prefix-probe-20261113.json)
did not establish the exact stake vintage or a vote-account-to-node-identity
join required to reconstruct the assigned leader for every slot. This source
check therefore does not resolve M2-03 or justify transferring the large
snapshots.

The [metadata-only report](snapshot-index-probe-predecessor-20261114.json) has
SHA-256 `f50add13ae6bc6d5cd54287b0fc201849c3445744287959dd3df97fac23bb00b`.
It records GCS object names, generations, published MD5 values, sizes, storage
classes and update times; the report's source script hash is also recorded.
Re-run with the existing E-backed SIF:

```powershell
wsl -d SolMEVBuilder -- bash -lc 'apptainer exec --cleanenv --bind /mnt/e/BlockChain/NCKH_BlockChain/research/solana:/work/solana --env PYTHONDONTWRITEBYTECODE=1 --env TMPDIR=/work/solana/data/tmp --env TMP=/work/solana/data/tmp --env TEMP=/work/solana/data/tmp /mnt/e/BlockChain/NCKH_BlockChain/research/solana/environment/build/solmev.sif python3 /work/solana/pipeline/snapshot_index_probe.py --epochs 1019 1023 --report /work/solana/pipeline/evidence/m2-03/snapshot-index-probe-predecessor-20261114.json'
```

This is an evidence-limited source check, not an exhaustive search. S-01 still
has no approved final epoch/window list and validator-level BAM adoption start;
S-05 access, quota, Slurm, scratch and GPU/MIG remain unverified. Keep M2-03 at
**Chờ kiểm chứng** and do not download or reconstruct the snapshots until the
required design and capacity gates are satisfied.

## Sequential recheck and acceptance — 2026-11-14

The three committed schedule pilots were rechecked twice in the existing
SolMEVBuilder WSL2 / Apptainer SIF. Each run verified the source generation,
local schedule and Old Faithful index hashes, Parquet hashes, byte counts, and
row counts. Both runs returned `already_complete` for e1037, e1053, and e1064;
each epoch still has 432,000 assigned-slot rows. Run 1 and Run 2 reported the
same epoch statuses and artifact hashes. No schedule or index body was
downloaded and no completed artifact was overwritten.

A fresh metadata/RPC probe again found no published schedule object for e1020
or e1024 (HTTP 404); the public mainnet `getLeaderSchedule` calls returned
`null` for those historical slots. The same RPC returned `null` for the three
pilot epochs, while their pinned bucket objects remained available. The
[official RPC documentation](https://solana.com/docs/rpc/http/getleaderschedule)
defines the method but does not establish historical archive retention. This
probe is availability evidence only; `null` is not proof that no other archive
source exists.

The independent Valid Blocks producer check made nine requests and sampled 849
produced blocks. All 849 leader identities matched the saved schedule, with
zero identity mismatches. The e1064 provider count remains 590 below the
Old Faithful in-epoch slot-index count. The provider's ledger source and count
definition are not independently certified, so this discrepancy remains
unresolved.

The new offline validation tests cover contiguous assignments, duplicate and
missing slots, wrong epoch/stake vintage, vote-to-node consistency, non-object
rows, and boundary-overlap reporting. The full pipeline unit suite passed
**22/22 twice** in the pinned SIF (1.984 s and 2.080 s). The real local
recheck command was also run twice and passed its idempotent artifact checks.

No full CAR or snapshot, HPC/Slurm job, or new epoch schedule was collected.
E: had at least 31,307,419,648 bytes free before these runs. The e1019/e1023
snapshot metadata recorded above remains about 110 GB per object; the e1020/e1024
candidate snapshots are likewise beyond local capacity. M2-03 is therefore
**BLOCKED / Chờ kiểm chứng**: only three pilot epochs are mapped, the e1064
count discrepancy is unresolved, and final windows plus S-01/S-05 gates are
not closed.

Machine-readable acceptance report:
[`m2-03-sequential-audit-20261114.json`](m2-03-sequential-audit-20261114.json),
SHA-256 `cd38c8023db8520e51610fd08086d1d5fb945a6686b742dabf60f55a8c6f0372`.
It links both pipeline runs, the source probe, independent producer check, test
results, and their checksums. New offline tests are in
[`test_leader_schedule.py`](../../test_leader_schedule.py).

## Bounded public-source review — 2026-11-14

A follow-up review of the official Solana RPC reference, the pinned Marinade
snapshot parser, Old Faithful, Valid Blocks, and the already-probed Pipe endpoint
found no accessible small source that supplies a complete assigned-leader map
for e1020/e1024. Marinade's parser can rebuild the map from `epoch_stakes`, but
the available snapshots are NEARLINE and roughly 110 GB each; neither was
downloaded. The 849/849 produced-block identity sample remains a useful
independent check, not a schedule for skipped slots, and the e1064 −590 count
discrepancy remains unresolved. See
[`m2-03-public-source-review-20261114.md`](m2-03-public-source-review-20261114.md)
and its checksummed JSON (SHA-256
`c35ccc3a17bb455e69271d2fd5490aa039b604d8321f256a3d6b215a35784ad8`). The
PowerShell independent check passed twice; its report hash is
`4d37e27a12ee9d0d299b91f5bdb2280244b353bde114b2c3cebac4d8ac77bb38`. This is a bounded source review, not an exhaustive
survey; M2-03 remains **BLOCKED / Chờ kiểm chứng**.

## Predecessor validator-sidecar feasibility check (2026-11-14)

To see whether small sidecars could replace the unavailable e1020/e1024 schedule
objects, two 8,192-byte HTTP Range prefixes were read from e1019/e1023
`validators.json`. Run 1 and Run 2 returned identical epoch, generation, ETag,
object size, and complete first-record field lists. A separate GCS JSON object
index report independently matched the generation, total size, and MD5/ETag for both
objects. The recorded object sizes are 1,772,482 bytes (e1019) and 1,774,050
bytes (e1023); no full sidecar or snapshot was downloaded.

| Predecessor sidecar | Target schedule | Fields in complete sampled record | Independent object check |
| --- | ---: | --- | --- |
| e1019 `validators.json` | e1020 | `vote_account`, `stake`; no direct node identity field | generation and size match GCS index |
| e1023 `validators.json` | e1024 | `vote_account`, `stake`; no direct node identity field | generation and size match GCS index |

The pinned [leader-schedule implementation](https://github.com/marinade-finance/solana-snapshot-parser/blob/80676f563d29e43216ea15fe0eb69be65c36c4ce/snapshot-parser-validator-cli/src/leader_schedule.rs)
creates each slot assignment from `epoch_stakes(E)` and carries both the vote
account and node identity from the same schedule row. The pinned
[parser README](https://github.com/marinade-finance/solana-snapshot-parser/blob/80676f563d29e43216ea15fe0eb69be65c36c4ce/README.md)
states that `epoch_stakes(E)` is captured at the first slot of E−1. The
[stake-sidecar producer](https://github.com/marinade-finance/solana-snapshot-parser/blob/80676f563d29e43216ea15fe0eb69be65c36c4ce/snapshot-parser/src/stake_meta.rs)
serializes `validator` as the stake delegation's voter pubkey, not the node
identity. The pinned Buildkite workflow creates `past-validators.json` by
copying the previous epoch's `validators.json`; it is not a separate schedule
source.

This is bounded prefix and schema evidence, not a completeness claim about the
whole sidecar. It does not produce the exact slot-to-node mapping for e1020/e1024
and does not pass either M2-03 DoD. No leader was imputed for a skipped slot.
The compact [cross-check report](predecessor-validator-prefix-crosscheck-20261114.md)
contains the output table, independent comparisons, checksums, and reproduction commands;
its SHA-256 is `7652db67081db112b625eca4d658e6099ec2cb1694ae1b84c9928f2006fdd1b4`.
S-05 remains unverified; E: had 29,500,366,848 bytes free at this check, versus
about 110 GB per predecessor snapshot. The full snapshots remain outside local
capacity and were not fetched.

Reproduce on the same repository checkout:

```powershell
python research\solana\pipeline\inspect_stake_sidecar_prefix.py `
  --epochs 1019 1023 --objects validators.json --timeout-seconds 20 `
  --report research\solana\pipeline\evidence\m2-03\predecessor-validator-prefix-probe-20261114-r1.json

python research\solana\pipeline\inspect_stake_sidecar_prefix.py `
  --epochs 1019 1023 --objects validators.json --timeout-seconds 20 `
  --report research\solana\pipeline\evidence\m2-03\predecessor-validator-prefix-probe-20261114-r2.json

python research\solana\pipeline\verify_predecessor_validator_prefix.py `
  --run1 research\solana\pipeline\evidence\m2-03\predecessor-validator-prefix-probe-20261114-r1.json `
  --run2 research\solana\pipeline\evidence\m2-03\predecessor-validator-prefix-probe-20261114-r2.json `
  --index-report research\solana\pipeline\evidence\m2-03\snapshot-index-probe-predecessor-20261114.json `
  --output research\solana\pipeline\evidence\m2-03\predecessor-validator-prefix-crosscheck-20261114.json

python -m unittest discover -s research\solana\pipeline\tests `
  -p 'test_m2_03_predecessor_validator_prefix.py' -v
```

Evidence files: Run 1 SHA-256 `ef4c2346066c84e19c934e959a1fc3f0656a647bed4b6997b57537fb63d39117`,
Run 2 SHA-256 `af24c6369b58109445213aad186da9026f5ae59fc34dce98879d12e1b72ab26d`,
and cross-check JSON SHA-256 `8beb247b027b61841719a47ebaef86869df579ca87cfe24f60e14a12134a8335`.
The probe implementation SHA-256 is `a79a515cb6b25923bcc1fbf5015e8b710324949ccb58498db863b21fcae6af5e`.
The offline verifier tests passed 6/6, including negative checks for wrong
range, identity-field presence, generation mismatch, MD5/ETag mismatch, and probe-script hash mismatch. The checksum sidecar for the earlier
predecessor GCS index report was added after its digest matched the value
already recorded here. M2-03 stays **Chờ kiểm chứng**: a vintage-correct,
complete assigned-leader source for the required frame and resolution of e1064
−590 are still outstanding.

## e1064 full-range block-presence attempt (2026-11-14)

A new metadata-only 10,000-slot chunked `getBlocks` attempt did not receive its first response before manual cancellation after more than 150 seconds. No chunk, report, or checkpoint was produced, and no second run or full-range independent check was started. The −590 difference between Old Faithful and ValidBlocks remains unresolved. The utility and exact scope/limitations are documented in [the attempt report](e1064-block-presence-attempt-20261114.md); this is not a completed data result.

## e1064 ValidBlocks count-scope recheck (2026-11-14)

A manual PowerShell check and a scripted capture queried only the e1064 epoch catalog and page 1 of the ValidBlocks block list. Both reported 430,364 blocks. The `/blocks-live` response was byte-identical across the two checks; `/blocks-epochs` response hashes differed, although the e1064 row's bounds/count/sealed/live values matched. Do not treat the catalog payloads as byte-identical.

The local Old Faithful index contains 430,954 in-epoch block-slot rows and one preceding boundary row (the full file has 430,955 unique rows). The count delta remains **−590 and unexplained**. Only 500 of 430,364 reported provider rows were returned on page 1 (861 pages reported); no full pagination was done. The counts do not establish skipped slots or identify which source accounts for the difference.

The [cross-check report](validblocks-e1064-count-scope-20261114.md) includes both run summaries, response and index hashes, scope, QC and reproduction instructions (SHA-256 `d4c646fc64dce149be8e441bd3d2eb4c698fca485aa32414ef9443a69221e0c6`). The machine-readable [JSON comparison](validblocks-e1064-recheck-crosscheck-20261114.json) has SHA-256 `96d9d0596ee105c730ef48a45b7b5525d4b562f7d583767475ee447d73e085d4`; the scripted capture JSON SHA-256 is `731816bf35518c925b470546745fb148cc303bde0570f35a935b48fbbecb38a8`. The probe script SHA-256 is `e93d5f1be68aba3225c730b7ab48869b6eefb8aca69d99da7b54d1084274bf94`. Focused tests passed **11/11**. No RPC, CAR, block body, snapshot, or HPC was used. M2-03 remains **Chờ kiểm chứng**; e1020/e1024 assigned-leader maps and the e1064 discrepancy are still open.

## e1064 full ValidBlocks pagination and independent check — 2026-11-14

The subsequent checkpointed capture completed all **861/861** ValidBlocks pages and recorded **430,364 rows / unique slots**. There were no duplicate slot occurrences or conflicting producer identities. The full response set is in the local SQLite checkpoint (87,007,232 bytes; ignored), not Git. The independent report and difference CSV are compact tracked outputs with SHA-256 sidecars.

| Check | Result |
|---|---|
| Run 1 capture | PASS: 861 pages; provider total 430,364; all page receipts, decoded body hashes, normalized rows, totals, ranges, and transfer metadata reconciled. |
| Run 2 | PASS: deterministic offline replay of saved responses; no second API crawl. Semantic sections and difference CSV match Run 1. |
| Independent check | PASS: separate stdlib verifier replayed every compressed payload and reconstructed the Old Faithful set difference; input and output sidecars verified. |
| Old Faithful comparison | PASS as a set/count comparison: 430,954 in-epoch indexed block slots; 430,364 intersection; 590 Old Faithful-only; 0 ValidBlocks-only; delta −590. |
| Interpretation | **Unresolved**: 590 slots form 125 contiguous runs. The largest is `[459740523, 459740841]` (319 slots); the other 271 slots occupy 124 runs from 459653236 to 459739954. This distribution does not identify skipped slots versus archive/provider omission. |
| Public RPC probe | **BLOCKED_NO_RPC_RESPONSE**: one finalized `getBlocks` range covering the 590 slots (87,606 slots inclusive) returned a transport `URLError` on three attempts; no HTTP status/body was received. This is not evidence that RPC lacks the data. |

The 797 gzip pages transferred 48,888,893 wire bytes for 152,857,221 decoded JSON bytes (68.0166% fewer bytes); the 64 legacy pages used identity encoding. The independent result is [portable-check JSON](validblocks-e1064-full-pagination-independent-check-portable-20261114.json), SHA-256 `0f2a1acb98d8438a88043e571bc039c6517ae6207deb7083f69a06bb95fa3a9e`. Run 1 JSON SHA-256: `1538874efa0c1d19b2f5a90069fa8f1326685d7028db6b0e7855a5c4b2810bc6`; difference CSV SHA-256: `cebecf3abf048eabc69314280f0256108c0897d8ac0dc11fd528b039b5180455`. The captured public-RPC attempt is recorded in [its report](validblocks-e1064-public-rpc-attempt-20261114.json).

### Reproduce after cloning

The verifier no longer requires the ignored pre-migration SQLite copy or machine-local Run 2 files. To repeat the full source comparison, fetch only the 4.31 MB Old Faithful slot index (not a CAR), then let the checkpointed ValidBlocks script fetch its paginated API rows. The scripts refuse to overwrite existing outputs; use new paths if these files already exist.

```powershell
$index = 'research/solana/data/raw/epoch=1064/epoch-1064.slots.txt'
New-Item -ItemType Directory -Path (Split-Path $index) -Force | Out-Null
Invoke-WebRequest -Uri 'https://files.old-faithful.net/1064/1064.slots.txt' -OutFile $index

$database = 'research/solana/data/tmp/validblocks-e1064-pages.sqlite3'
$freshReport = 'research/solana/data/tmp/validblocks-e1064-replay.json'
$freshCsv = 'research/solana/data/tmp/validblocks-e1064-replay-diff.csv'
python research/solana/pipeline/compare_validblocks_e1064_pages.py `
  --database $database --index $index --report $freshReport `
  --difference-csv $freshCsv --delay-seconds 1 --min-free-bytes 10737418240

python research/solana/pipeline/verify_validblocks_e1064_pagination.py `
  --database $database --index $index `
  --run1-report research/solana/pipeline/evidence/m2-03/validblocks-e1064-full-pagination-20261114.json `
  --run1-difference-csv research/solana/pipeline/evidence/m2-03/validblocks-e1064-full-pagination-diff-20261114.csv `
  --run2-report $freshReport --run2-difference-csv $freshCsv `
  --allow-wire-drift `
  --output research/solana/data/tmp/validblocks-e1064-independent-check.json
```

The API recrawl may fail or return different page content; the verifier checks every decoded page hash and row against the committed capture and reports semantic drift instead of silently accepting it. `--allow-wire-drift` permits only transport-level gzip/identity or wire-size differences; decoded-body hashes, rows, and the reconstructed CSV must still match. The fresh report/CSV and SQLite checkpoint remain local/ignored. `--prior-database` is optional and only checks the original migration preservation evidence; it is not needed after clone.

M2-03 remains **Chờ kiểm chứng** and the milestone remains **2/6 complete**. The pagination closes the provider row-coverage audit for e1064; it does not supply e1020/e1024 assigned leaders, explain the 590-row source difference, establish skipped-slot causes, or satisfy the full leader-schedule DoD.

### Clone-portability regression recheck — 2026-11-14

The independent verifier was hardened for a fresh clone: local migration backup and Run 2 files are optional, input/output paths are configurable, and a recreated SQLite image is checked by replaying decoded bodies rather than requiring its machine-specific file hash. Transport differences require the explicit `--allow-wire-drift` option; response-body hashes, normalized rows, and the set-difference CSV remain exact checks. Run 2 here is the saved-response offline replay, not another API crawl.

| Check | Result |
|---|---|
| Pagination, verifier, and bounded RPC-probe tests | PASS: 19/19 |
| e1064 chunk planner / slot-summary tests | PASS: 5/5 |
| Python compile and `git diff --check` | PASS |
| Current offline verifier replay | PASS: 861/861 pages, 430,364 rows, Run 1/Run 2 semantic and CSV match, prior pages 1–64 preserved; no network calls |

The new replay report is [validblocks-e1064-full-pagination-independent-check-repro-v2-20261114.json](validblocks-e1064-full-pagination-independent-check-repro-v2-20261114.json), SHA-256 `9e4c66a3aa05d5b455630c766c346aaaf44136ee973ea3fdf1de07489c430f12`; the report includes the exact captured checkpoint hash comparison and confirms the 590-slot cause remains unknown. The test commands and code/report checksums are in [validation summary](validblocks-e1064-local-validation-summary-20261114.json). This improves replayability only; it does not close either M2-03 DoD gap.

## e1064 pagination order and boundary audit — 2026-11-15

The ValidBlocks pagination capture and independent verifier were hardened and
rerun against a byte-identical scratch copy of the saved SQLite checkpoint. The
original checkpoint SHA-256 remained unchanged at
`c0d3423f664816d3f80c36c96aca3138fe04ff11bd246dce28df1b825b0748e2`.

| Check | Result |
|---|---|
| Focused M2-03 tests in the existing pinned SIF | PASS: 33/33, including pagination ordering, page boundaries, duplicate/missing page rejection, block-count consistency, and null leader identity rejection |
| Complete saved ValidBlocks page list | PASS: 861/861 contiguous pages; 430,364 rows and unique slots |
| Page ordering and boundaries | PASS: all pages strictly descending; all 860 adjacent page boundaries strictly descending |
| Page-size semantics | PASS: request parameter 5,000; observed/inferred provider page size 500; 860 full pages and final page 364 |
| Duplicate slots / conflicting producer identities | PASS: 0 / 0 |
| Run 1 vs offline Run 2 | PASS: semantic sections and difference CSV match; no API recrawl |
| Independent page/slot-set replay | PASS: captured checkpoint hash matches; reconstructed difference CSV matches |
| Original checkpoint preservation | PASS: pre/post hashes are identical |

Old Faithful contains 430,954 in-epoch indexed block slots. The intersection is
430,364, with 590 Old Faithful-only slots and no ValidBlocks-only slots; the
delta remains **−590**. Because page numbers, response hashes, row counts, slot
order, and boundaries all reconcile, this is not explained by missing or
duplicated pagination pages. The exact cause remains unknown: no independent
RPC response classified those slots as produced or skipped, and a source/API
scope or definition difference has not been resolved.

The `leader_schedule.py` validator now rejects null/non-string vote or node
identity values instead of converting JSON null to the literal string `"None"`.
Its regression suite confirms this invariant; no preceding-validator fill is
performed. This closes that code-level DoD safeguard only, not the complete
slot-to-leader mapping requirement.

See the [acceptance report](validblocks-e1064-pagination-order-audit-20261115.md),
[machine-readable run record](m2-03-pagination-order-audit-20261115.json), SHA-256
`d9a2ccd992d30c44349550a73a9283f80ca5bcd4aece25da0a57afd469a9f42b`, and
[independent pagination report](validblocks-e1064-independent-check-pagination-order-20261115.json)
(SHA-256 `74347a72a3f4077fa1fe6a7c87a84f5cdc2304f3ebb422977e4b223736f727a5`).
The compact run record includes code, input, test-log, and replay checksums.
The SQLite checkpoint and raw slot index remain local/ignored; no CAR,
snapshot, RPC, or HPC job was used.

**Notion recommendation: keep `Chờ kiểm chứng`.** The final selected frame is
not fully mapped, e1020/e1024 assigned-leader schedules remain missing, and
the 590-slot source difference is unresolved. Neither the task status nor its
Definition of Done was changed.

## e1064 Old Faithful-only slots: finalized RPC reconciliation — 2026-11-17

The saved difference CSV was rechecked against its SHA-256 sidecar
(`cebecf3abf048eabc69314280f0256108c0897d8ac0dc11fd528b039b5180455`). It
contains 590 unique `old_faithful_only` slots in 125 contiguous runs. The
largest runs (319 and 47 slots) were verified first and reused from their
checksummed reports. A single 87,606-slot envelope request timed out and is
preserved as a failed attempt; it was not retried. The publicnode endpoint's
reported first available block was 469,557,433, above this historical range,
so no range query was sent to that endpoint.

Using the official Solana mainnet JSON-RPC endpoint, the saved floor check
returned `getFirstAvailableBlock = 0`. The targeted sweep then queried each of
the 125 exact contiguous runs with `getBlocks(start, end, {commitment:
finalized})`, at one request per second and without retries. All 125 runs
matched exactly: **590/590 unique target slots returned**, zero target slots
unlisted, zero duplicates, and zero range mismatches. The documented method
returns confirmed block slots for an inclusive range, with a maximum range of
500,000 slots ([Solana `getBlocks` documentation](https://solana.com/docs/rpc/http/getblocks)).

This resolves the slot-presence classification: these 590 Old Faithful-only
slots are present in finalized mainnet `getBlocks` results and must not be
called skipped slots. The ValidBlocks pagination still contains 430,364 slots
versus 430,954 in Old Faithful; the 590 are absent from the ValidBlocks list.
The source-level reason ValidBlocks omitted them (scope/filter/index behavior)
is still unknown. No full block/transaction payload, CAR, snapshot, or HPC job
was used. The failed envelope and publicnode floor results remain in separate
reports and are not hidden by the successful targeted sweep.

| Artifact | Result | SHA-256 |
|---|---|---|
| `validblocks-e1064-diff-runs-mainnet-rpc-20261117T011628.json` | 125/125 ranges, 590/590 matches | `93899b23e42f0bbf6b03b9b0e062e97b1b5272f876b781808cdee190bc84a74c` |
| `validblocks-e1064-rpc-independent-check-20261117.json` | Independent Python 3.11.9 reconciliation PASS | `2ba50dee47b578b947862f412eea6560368e9839902f15b439c9c4145dc90471` |
| `validblocks-e1064-diff-envelope-mainnet-rpc-20261117T011108.json` | 87,606-slot request timed out; no retry | `a0918f356b281af5481f96548311387e9efb69df2bf49657877a57c162fd17bc` |
| `validblocks-largest-oldfaithful-only-run-public-rpc-20261117T010838.json` | PublicNode floor above target; range request skipped | `0383f7758097860487a7fcd9a8d98854c54e24a7a8118c9b761c3bd02d97c489` |

Reproduce the offline independent reconciliation after clone (use a new,
nonexistent output path):

```powershell
py -3.11 research/solana/pipeline/evidence/m2-03/verify_validblocks_diff_rpc_evidence.py `
  --repo . `
  --rpc-report research/solana/pipeline/evidence/m2-03/validblocks-e1064-diff-runs-mainnet-rpc-20261117T011628.json `
  --output research/solana/pipeline/evidence/m2-03/validblocks-e1064-rpc-independent-check-replay.json
```

The targeted collector is
[`probe_oldfaithful_only_runs_rpc.ps1`](probe_oldfaithful_only_runs_rpc.ps1);
it checkpoints after each run, validates the input hash, enforces a delay, and
stops on the first RPC/transport error. Python verifier SHA-256 is
`56b28949a530d836054e7f6b9f181c383ab691a0281ccec1758fc0c70173509e`; PowerShell
collector SHA-256 is
`ad50ca95f57260a1df21245993122e2820eabd0fc1495581e76be620c1b2f25c`.

M2-03 remains **Chờ kiểm chứng**. Historical assigned-leader maps for
e1020/e1024 and complete mapping across the eventual selected frame are still
missing. This check resolves the 590-slot produced-versus-skipped question for
the listed slots; it does not close the leader-schedule DoD or explain the
ValidBlocks source's internal omission behavior.
## Historical leader source screen — 2026-11-17

A docs-only screen looked for a small source that could close the missing e1020/e1024 slot-to-leader maps. No endpoint was called, no API key was used, and no data was downloaded.

| Source | Documented scope | Finding for M2-03 |
|---|---|---|
| ValidBlocks API docs | /api/leader-schedule documents a validator's current-epoch slots; /api/blocks-live accepts a historical epoch and returns paginated produced-block rows. | The documented leader endpoint does not promise historical epochs. Historical block rows cannot assign leaders to skipped slots; this is also the source whose listing coverage is being audited, not an independent schedule source. |
| DexData leader-schedule endpoint | Requires an API key and serves the current schedule through the end of the next epoch, at most 1,000 consecutive slots per page. | No historical e1020/e1024 access; not usable for the missing maps. |
| Mostly Right validator-history dataset | Public description says coverage includes epochs 642–1052 and has per-validator/per-epoch fields such as assigned_slots, produced_blocks, skipped_slots, and raw_source_url. | This is aggregate epoch data, not slot-to-leader mapping. The page says usage rights are not stated. Its docs limit anonymous query results to a 500-row sample; queries beyond that need a personal API key. No query/key was used. It might support a separately approved aggregate cross-check, but cannot satisfy M2-03 mapping DoD. |
| Marinade snapshot parser | Rebuilds an epoch leader schedule from epoch_stakes(E) when run against a suitable snapshot. | Technically relevant existing route, but the e1020/e1024 snapshots are >110 GB each and were not downloaded or processed. |

**Result:** no new small, key-free historical slot-to-leader source was found in this screen. Existing e1020/e1024 map gap remains BLOCKED by source availability under the current storage/no-large-download constraints. This does not change the 590-slot finding: finalized RPC confirms block presence, while the ValidBlocks omission cause remains unknown.

Sources:
- [ValidBlocks API documentation](https://dashboard.validblocks.com/api-docs)
- [DexData leader-schedule documentation](https://dexdata.io/endpoints/chain-analysis/leader-schedule)
- [Mostly Right dataset description](https://mostlyright.md/datasets/solana-validator-performance-and-behavior)
- [Mostly Right validator-history table](https://mostlyright.md/datasets/solana-validator-performance-and-behavior/tables)
- [Mostly Right public dataset API limits](https://mostlyright.md/docs/reference/public-dataset-api/)
- [Marinade snapshot parser](https://github.com/marinade-finance/solana-snapshot-parser)

No M2 subtask status or Definition of Done was changed.

## `past-validators.json` alias check — 2026-11-17

A metadata-only check fetched the two public GCS object metadata records for
`1020/past-validators.json` and `1024/past-validators.json`, then compared size
and GCS MD5 with the already full-audited predecessor files `1019/validators.json`
and `1023/validators.json`. Both pairs match exactly in size and provider MD5;
the bodies were not fetched (2 metadata requests, 0 object-payload bytes).
This makes those `past-validators.json` paths aliases of the already inspected
payloads for this source screen, rather than a new mapping source. It is a same-
bucket check, not independent-provider validation, and does not itself prove
byte equality with SHA-256.

The pinned parser implementation distinguishes the outputs: stake metadata is
computed from stake accounts and their activation status at the bank slot,
whereas leader scheduling uses `bank.epoch_vote_accounts(epoch)` and emits
both vote and node public keys. See the [pinned stake metadata source](https://github.com/marinade-finance/solana-snapshot-parser/blob/80676f563d29e43216ea15fe0eb69be65c36c4ce/snapshot-parser/src/stake_meta.rs#L20-L53)
and [pinned schedule source](https://github.com/marinade-finance/solana-snapshot-parser/blob/80676f563d29e43216ea15fe0eb69be65c36c4ce/snapshot-parser-validator-cli/src/leader_schedule.rs#L962-L1077).
The existing predecessor sidecar audit found no node-identity fields, so this
alias check does not close the e1020/e1024 leader map gap.

Reproduce from repo root with Python 3.11+ and network access:

```powershell
python research/solana/pipeline/audit_m2_03_past_validator_alias.py
```

See [`past-validator-sidecar-alias-20261117.md`](past-validator-sidecar-alias-20261117.md),
[`past-validator-sidecar-alias-20261117.json`](past-validator-sidecar-alias-20261117.json),
and the [audit script](../../audit_m2_03_past_validator_alias.py). M2-03 remains
`Chờ kiểm chứng`; e1020/e1024 historical leader maps and the ValidBlocks
e1064 omission cause remain unresolved.

## Historical `getLeaderSchedule` request-semantics audit — 2026-11-17

An offline audit confirms that the saved official-mainnet R1/R2 probes used the documented numeric **slot** selector for e1020/e1024: slots 440,640,000 and 442,368,000, respectively. Both saved runs returned `NULL` for `getLeaderSchedule`; `getSlotLeaders` returned an RPC error that the epoch schedule was unavailable. The official docs define `null` as “requested epoch unavailable” for that RPC response, and explain that returned values are slot offsets from the epoch's first slot. This confirms the query shape was correct; it does not prove another archive source lacks the schedule. No new RPC call or data download was made.

Run 1, Run 2, and the independent local checksum/read-back all passed. The verifier checks saved report sidecars and the source script's epoch-slot constants. See [`historical-getleaderschedule-query-audit-20261117.md`](historical-getleaderschedule-query-audit-20261117.md), [JSON](historical-getleaderschedule-query-audit-20261117.json), and [offline verifier](verify_historical_getleaderschedule_queries.py). Source semantics: [official Solana `getLeaderSchedule` documentation](https://solana.com/docs/rpc/http/getleaderschedule). The e1020/e1024 slot-to-leader maps and complete selected-frame mapping remain missing; M2-03 stays pending validation.

### 2026-11-17 historical-source feasibility

A docs-only source audit found no directly accessible complete historical map for e1020/e1024 among the reviewed interfaces. The Solana RPC's saved responses were null; ValidBlocks documents current-epoch schedules plus per-produced-block observations; validators.app documents per-validator epoch aggregates; Marinade's parser can reconstruct a schedule from snapshot epoch stakes but the reviewed repo page did not identify a public per-epoch artifact URL. No API call, credential, or chain data was used. Details: [`historical-leader-source-feasibility-20261117.md`](historical-leader-source-feasibility-20261117.md). The 590 Old Faithful-only e1064 slots remain confirmed produced blocks; the ValidBlocks omission cause remains unknown. M2-03 stays `Chờ kiểm chứng`.

### Pipe endpoint attempt - outcome UNKNOWN

Pipe documentation lists a per-slot `/perf/slots.json?from=<slot>&to=<slot>` endpoint and a no-key free tier. A bounded read-only attempt was configured for two 16-slot windows at e1020/e1024 with no Authorization header. The execution tool did not retain either HTTP status or response body; no response artifact or data rows were saved. Therefore historical availability and response semantics remain **UNKNOWN**, and this attempt is not counted as evidence or a PASS. No retry was made. Source docs: [Pipe service endpoint and access limits](https://pipe.network/solana/services/perf-stats).

### Pipe historical endpoint check - timeout, 2026-11-17

A single no-credential GET to Pipe's documented `/perf/leaders.json?epoch=1020` endpoint timed out at the 8-second client limit. No HTTP status or payload was received, and no response data was saved. This shows only that the endpoint did not respond in time from this environment; it does not prove that historical e1020 data is absent. No retry was made. See the [probe record](pipe-historical-leader-endpoint-probe-e1020-20261117.json) and SHA-256 sidecar.
