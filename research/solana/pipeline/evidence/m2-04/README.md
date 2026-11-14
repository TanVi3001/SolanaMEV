# M2-04 â€” BAM status and validator client history

## Result and scope

**M2-04 source/coverage audit accepted; evidence is insufficient for RQ2 cohort assignment or M4 DiD.** On 2026-11-13, the collector captured the current and delinquent vote accounts returned by Solana mainnet-beta `getVoteAccounts` at finalized commitment, then queried the corresponding Jito Validator History PDAs at finalized commitment. The current-epoch boundary was 1085, so the exported history frame is epochs **736â€“1084** (349 complete epochs). This is a current-survivor panel, not the historical network universe; validators that exited before the snapshot are absent.

The BAM signal is the on-chain `ValidatorHistoryEntry.is_bam_connected` byte: `0` means not connected, `1` means connected, and `255`/missing/unrecognized is retained as `unknown`. Client type and version are separate fields. The public Jito Kobe history endpoint was queried for five representative client IDs; all five client labels matched the on-chain IDs, and none of the five responses exposed `is_bam_connected`. A client label, Jito software version, JIP eligibility, or reward is not used as a substitute for BAM connection evidence.

The on-chain layout and sentinel semantics come from the [Jito Validator History account source](https://github.com/jito-foundation/stakenet/blob/master/programs/validator-history/src/state.rs); Solana's RPC methods document the current/delinquent vote-account snapshot and finalized multiple-account reads ([`getVoteAccounts`](https://solana.com/docs/rpc/http/getvoteaccounts), [`getMultipleAccounts`](https://solana.com/docs/rpc/http/getmultipleaccounts)). The [Jito API documentation](https://www.jito.network/docs/stakenet/validator-history/developers/api/) describes epoch-filtered client-history responses. The data-fields guide documents client type/version as software-client observations, separate from BAM status ([Jito data fields](https://www.jito.network/docs/stakenet/validator-history/data-fields/)).

## Measured coverage

| Measure | Result |
|---|---:|
| Vote accounts in snapshot | 699 (660 current, 39 delinquent) |
| Frame | 349 epochs Ã— 699 accounts = 243,951 validatorâ€“epoch cells |
| History accounts found / missing | 679 / 20 |
| BAM status observed / unknown | 79,013 / 164,938 |
| BAM status coverage | 32.39% of full frame |
| Client type observed | 199,337 / 243,951 (81.71%) |
| M2-02 selected epochs | 40 Ã— 699 = 27,960 cells |
| BAM status observed on selected epochs | 8,506 / 27,960 (30.42%) |
| Selected-epoch BAM status | 4,612 connected; 3,894 not connected; 19,454 unknown |
| Client API spot checks | 5/5 labels matched; API BAM bit present in 0/5 |
| Fully observed validators across all 349 epochs | 0/699 |
| Adjacent observed status changes | 942 `0â†’1`; 871 `1â†’0` |

The on-chain flag is not absorbing in the observed adjacent pairs. No validator can be classified as fully observed never-treated, and there are zero prefix-complete not-yet-treated cells under the draft window. Therefore **M4 DiD cohorts are not ready**. This is a data-coverage result; it does not estimate causal effects.

## S-01 launch-window cross-check â€” 2026-11-13

The S-01 protocol-timeline verification compared the 2025-09-25 BAM early-mainnet announcement with this validator-history panel. The project maps that date to epoch 854, but the panel has **0/699 BAM statuses observed** there: 0 connected, 0 not connected, and 699 unknown. Client type is present for 552/699 accounts; it is not a proxy for the BAM connection bit. The first epoch with any BAM status in this current-survivor panel is epoch 964 (629/699 observed: 301 connected, 328 not connected, 70 unknown). This does not identify networkwide first adoption because the panel excludes validators that exited before the current snapshot.

Consequently epoch 854 is not a usable validated BAM treatment boundary from this source. Unknown cells remain unknown, not untreated. See the [S-01 protocol timeline](../../validation/protocol-timeline-20261113.md) and its [machine-readable RPC evidence](../../validation/protocol-timeline-20261113.json).

## Artifacts and integrity

Only compact aggregate evidence is committed. The identity-level panel, account responses, and full validatorâ€“epoch export remain in ignored local `research/solana/data/` paths.

- [`m2-04-summary-20261113.json`](m2-04-summary-20261113.json), SHA-256 `6ff5342bcf32bfb50bc3b2aba1b65994e3e86c41c406dc43ad55184104a5a6c2`.
- [`m2-04-epoch-coverage-20261113.csv`](m2-04-epoch-coverage-20261113.csv), 349 epoch-level aggregate rows, SHA-256 `9363a9a1625efc3986c9ec56ae2e2d0accb08fce5bc3b189363313722f61add5`.
- Raw local report: `data/raw/m2-04/run-20261113T120658Z/m2-04-history-report.json`, SHA-256 `ccbe8315c77cc32786c02a228c2046abd6e093a0e5d30d83d1fb3e74273444dd`.
- Full local gzip CSV: `data/derived/m2-04/run-20261113T120658Z/validator_epoch_bam.csv.gz`, 243,951 rows, SHA-256 `406328c1064a21be3c299aecbbfb362b2685e951dd1d4df47f9d5456555ec994`.
- The raw report records 35 account-batch checkpoints and their SHA-256 values. All 35 were rechecked; the report sidecar, gzip decode, exact row count, sorted unique `(vote_account, epoch)` keys, coverage counts, and 5 API cross-check results matched.

The report hash binds the local raw report, whose `artifacts` section records the batch hashes and local paths. Raw account data and the identity-level derived table are intentionally excluded from Git; reproduce from the retained local checkpoints rather than treating this compact aggregate as a replacement for the source data.

## Reproduction

To resume collection from validated local checkpoints (the five client API spot checks run again unless disabled):

```powershell
python research\solana\pipeline\bam_history.py `
  --resume-dir research\solana\data\raw\m2-04\run-20261113T120658Z `
  --start-epoch 736 --end-epoch-exclusive 1085 --batch-size 20
```

To re-export the committed aggregate evidence from the saved raw report without RPC calls:

```powershell
python research\solana\pipeline\bam_history.py `
  --evidence-from-report research\solana\data\raw\m2-04\run-20261113T120658Z\m2-04-history-report.json
```

## Remaining gates

- S-01 still needs to verify protocol/treatment windows and approve the design interval.
- The snapshot does not cover validators that exited before collection; historical survivor bias remains.
- Missing/unset epochs are unknown, not non-adoption. Account history has 32.39% status coverage over this frame.
- Epoch 854 (BAM launch-announcement candidate) has no observed BAM status in the 699-account survivor panel; first observed status in this panel is epoch 964, not a networkwide adoption date.
- The available output supports describing direct on-chain BAM history where observed, but it does not meet the Notion completion gate for reliable treated/control cohort construction. M2-04 remains **Chá» kiá»ƒm chá»©ng**.


## Expanded ValidatorHistory program-account panel â€” 2026-11-13

To check the earlier current-survivor limitation, `bam_history.py` now also supports `--panel-source validator-history-program-accounts`. A finalized `getProgramAccounts` snapshot enumerated every initialized account returned for the Jito ValidatorHistory program with the expected 65,856-byte size. The returned 36-byte slice contains the vote account and account index; every vote-account-to-PDA mapping was independently derived and matched before its history was fetched. This expands the panel beyond current `getVoteAccounts`, but it is still not a complete historical validator universe: accounts never initialized or no longer present are not represented.

| Measure | Result |
|---|---:|
| Finalized program-account snapshot | 3,711 unique vote accounts at context slot 468,945,945 |
| History accounts fetched / missing | 3,711 / 0 |
| Frame | 349 epochs x 3,711 accounts = 1,295,139 cells |
| BAM status observed / unknown | 369,724 / 925,415 |
| BAM status coverage | 28.55% |
| M2-02 selected epochs | 40 x 3,711 = 148,440 cells |
| Selected-epoch BAM status observed | 39,736 / 148,440 (26.77%): 4,856 connected, 34,880 not connected, 108,704 unknown |
| First epoch with any observed BAM bit in this panel | 964 (not a networkwide adoption date) |
| Fully observed validators across the 349-epoch frame | 0 / 3,711; no DiD cohorts ready |
| Client API cross-checks | 6 / 6 client labels matched; API does not provide the BAM bit |

At the candidate launch epoch 854, **0/3,711 BAM statuses are observed**: 3,048 history entries have the BAM byte unset and 663 validator-epoch entries are missing. Client type exists for 958 accounts at that epoch but is not evidence of BAM connection. At epoch 964, 3,056 statuses are observed (352 connected, 2,704 not connected, 655 unknown: 20 unset and 635 missing). Unknown is not treated as non-adoption.

A cross-check against the earlier 699-account panel found 679 shared accounts with history and **236,971 shared validator-epoch cells**. BAM status and client type both matched in all 236,971 cells. The remaining 20 accounts in the earlier `getVoteAccounts` panel did not have a corresponding ValidatorHistory account and remain absent/unknown in this program-account panel.

The wider denominator lowers the measured status coverage relative to the 699-account panel; it does not resolve sparse historical BAM status. M2-04 remains **Chá» kiá»ƒm chá»©ng**, and M4-02 cohort construction is not ready. S-01 has not approved a treatment window.

Artifacts for the expanded panel:

- Compact summary [`m2-04-program-panel-summary-20261113.json`](m2-04-program-panel-summary-20261113.json), SHA-256 `b7a95b98cb05e1418c1a5d90c2d47b217f423c8609806ea0105b188b941ab53c`.
- Epoch coverage [`m2-04-program-panel-epoch-coverage-20261113.csv`](m2-04-program-panel-epoch-coverage-20261113.csv), SHA-256 `1395ef2b842ea2341fb9589d7536cd4a43c77fabaf9af3ac68f76c6f8e102e0b`.
- Identity-free overlap comparison [`m2-04-program-panel-comparison-20261113.json`](m2-04-program-panel-comparison-20261113.json), SHA-256 `668c34bafe7e9fb0b81cdb22cbeae5bcff8d91da98f897612e34a31ddd575e1d`; the script uses a streaming merge join and records only aggregate match counts plus source hashes.
- Local raw report SHA-256 `dd4876aecda5fef5837958482efbb7f2478385c8288344cf5bf4185bc9155968`; its sidecar matches and all 186 account-batch hashes match. Snapshot SHA-256 `13d4cb13f82207ea3baecadda9752c88fc18cf86523ff15eb3f62ea55f01204f`.
- Local run `data/raw/m2-04/run-20261113T133819Z`; full derived gzip CSV contains 1,295,139 rows and has SHA-256 `5e390ae32e19474f9ee856b7594e1f420c6a505a1f9c65cc4c05f51a8e01a2cd`. Raw identity data and checkpoint files remain ignored by Git.

Reproduce or resume on the same public finalized RPC source:

```powershell
python research\solana\pipeline\bam_history.py `
  --panel-source validator-history-program-accounts `
  --batch-size 20 --request-delay-seconds 0.75
```

```powershell
python research\solana\pipeline\bam_history.py `
  --panel-source validator-history-program-accounts `
  --resume-dir research\solana\data\raw\m2-04\run-20261113T133819Z `
  --batch-size 20 --request-delay-seconds 0.75
```

## Client-type 6 cross-check against direct BAM status â€” 2026-11-13

A new aggregate-only analysis compares `client_type_id=6` with the direct on-chain `bam_status` field across all 1,295,139 rows in the saved 3,711-account Ã— 349-epoch program-account panel. The script verifies the gzip input hash, row/account/epoch counts, direct BAM status totals, and client-type coverage against the checksum-verified M2-04 program-panel summary. It emits epoch aggregates only; no vote-account identities are included in the committed report.

| Measure | Result | Interpretation |
| --- | ---: | --- |
| Rows labeled `client_type_id=6` | 74,740 across 710 of 3,711 panel accounts | Client-type observations are sparse relative to the panel. |
| Earliest observed label in this panel | Epoch 832; one account's first observed row | Lower bound within this current program-account panel, not network-wide adoption. At e832 and candidate e854, that row's direct BAM status is unknown. |
| Direct status among all e6 client-label rows | 43,548 connected; 820 not connected; 30,372 unknown | `client_type_id=6` is not equivalent to `is_bam_connected=1`; keep software label and direct connection status separate. |
| Epoch 964 e6 client-label rows | 352 total: 346 connected, 6 not connected, 0 unknown | Even where both fields are observed, the labels differ for some rows. |

This finding does not establish BAM's first network-wide adoption or validate epoch 854 as the treatment boundary. Unknown status remains unknown; the panel also excludes validators whose history accounts are absent from the saved finalized snapshot. M2-04 remains **Chá» kiá»ƒm chá»©ng** and the S-01 treatment window remains unresolved.

A targeted, read-only GET to Jito's documented history endpoint for the selected e832 row returned one matching record with `client_type=BAM`, ID 6, version `2.3.4`; the response still did not include `is_bam_connected`. The vote account and request URL are omitted from the report. This confirms the software label only; the on-chain BAM status for this row remains unknown.

- [Aggregate signal report](m2-04-client-bam-signal-20261113.json), SHA-256 `0e8ce28af148cd42ed92f252f91d9e70e484a060a35c3fb09a2ec943608fd5db`.
- [Reproducible analysis script](../../../validation/analyze_m2_04_client_bam_signal.py), SHA-256 `927f8b2cfc5d8ac139e499ec4ab22798de30b6cb6607ab9dd7d09da1aa0e18ac`.
- [Jito e832 client-label cross-check](../../../validation/jito-client-label-e832-crosscheck-20261113.json), SHA-256 `3d197cfdf4c62e7f5b10b1e223ef7dc2edb7f513461428fd8d1ebbfa67f51151`; [reproducible one-row probe](../../../validation/probe_m2_04_earliest_bam_client_label.py).
- Input gzip SHA-256 `5e390ae32e19474f9ee856b7594e1f420c6a505a1f9c65cc4c05f51a8e01a2cd`; the identity-level CSV remains in ignored local `research/solana/data/`.

M2-06 then checksum-verified this cross-tab and targeted API report alongside their source and implementation hashes. See the [labeled QC report](../m2-06/m2-06-data-quality-20261113-client-bam-jito-crosscheck.json), SHA-256 `b3310555d243bd6d88bb21600d3acdc3dce9ab93f3ef46303f18e32ba3ec7309`. This integrity check does not resolve the unknown direct status or establish an adoption date.

## BAM status definition and alternate-source audit â€” 2026-11-13

Jito's current field documentation says the `is_bam_connected` value is derived from a per-validator BAM connection rate using a configurable threshold (currently documented as 0.90); the keeper writes the previous epoch's rate-derived flag into that epoch's history entry after the epoch has started. The field is therefore an epoch-level thresholded measure, not an instantaneous connection event. Jito's docs derive client type separately from gossip version information. Public StakeNet PR history shows the keeper logic and coverage metrics changed during Mayâ€“June 2026; it does not prove full historical backfill or the threshold used in earlier epochs. See the [bounded source audit](../../../validation/m2_04_bam_status-source-audit-20261113.md).

The audit also checked two outside archives. StakeMap has per-validator stake history since e820 but does not publish BAM connection-rate history. BAMservatory publishes recent public BAM API snapshots starting 2026-06-20; it is useful for recent corroboration but begins after e854 and its own methodology says membership remains sourced from Jito's public APIs. Neither resolves the early treatment history. The 0/3,711 e854 cells remain unknown, and S-01 must approve any later replacement window before collection.

M2-06 rechecked the source-audit limits and implementation/evidence integrity in [the `bam-source-semantics` QC report](../m2-06/m2-06-data-quality-20261113-bam-source-semantics.json), SHA-256 `07d494e41b83c71954c5d145a0d3b41cf493f91165adb02a2c7fe63a5f68d592`.

Reproduce with the existing environment, using the saved local panel only:

```powershell
wsl -d SolMEVBuilder -u root -- apptainer exec --cleanenv `
  --bind /mnt/e/BlockChain/NCKH_BlockChain:/repo `
  /mnt/e/BlockChain/NCKH_BlockChain/research/solana/environment/build/solmev.sif `
  python /repo/research/solana/validation/analyze_m2_04_client_bam_signal.py
```

## M2-04 checklist decision and independent saved-table audit â€” 2026-11-14

The exact Notion Definition of Done asks for (1) validatorâ€“epoch BAM data with evidence-based observed rates and (2) a source log/classification rule that explicitly marks RQ2 as insufficient for DiD when the history is incomplete. Both checklist items are met for this source-and-coverage audit. This acceptance is limited to documenting what the saved source can establish; it does **not** mean the historical network-wide adoption date or causal cohorts were established. M4 DiD remains not ready.

An offline audit reread the saved gzip table and source report without making RPC calls. It checked required columns, row count, uniform epoch panel size, status totals against the source report, direct status-code mapping, confidence mapping, and nonempty row-level source attribution.

| Check | Result |
| --- | ---: |
| Frame | 3,711 accounts Ã— 349 epochs (736â€“1084) = 1,295,139 rows |
| BAM status observed | 369,724 / 1,295,139 (28.55%) |
| Status counts | 44,534 connected; 325,190 not connected; 925,415 unknown |
| Classification/provenance violations | 0 |
| RQ2 BAM DiD eligibility | Insufficient evidence; not ready |

The machine-readable audit is [`m2-04-acceptance-audit-20261114.json`](m2-04-acceptance-audit-20261114.json), SHA-256 `ecf6286aafd37bab93fef020cc5be4100cf3cde2de2f0f6471a46cce00b3222f`. Reproduce it locally with the saved, ignored identity-level table:

```powershell
python research\solana\pipeline\audit_m2_04_saved_history.py
```

The script and aggregate audit are committed; the 5.1 MB identity-level gzip and raw account batches remain local under ignored `research/solana/data/`. A fresh clone needs those inputs before it can rerun the audit. No unknown status was converted to not-connected, no BAM adoption date was inferred from client labels or announcements, and no DiD analysis was run.

## M2-04 regression check (2026-11-14)

The accepted offline BAM source/coverage audit was rerun twice from the retained local table and report; no RPC or collector was used. Both outputs report PASS for 1,295,139 rows (3,711 accounts x 349 epochs, e736-e1084), 369,724 observed BAM statuses, 925,415 unknown, and zero status-mapping, confidence-mapping, or source-provenance violations. After excluding only `generated_at_utc`, Run 1 and Run 2 are identical and both match the committed acceptance audit.

Independent M2-06 aggregate QC agrees: 3,711 program-panel accounts, observed rate 28.547%; e854 has 0 observed and 3,711 unknown; 236,971 common panel cells have zero BAM-status and client-type mismatches. This regression confirms the accepted source/coverage checklist only. It does not establish network-wide adoption or DiD cohorts; those limits are preserved and M4 remains not ready. M2-04 Notion status remains unchanged under the existing accepted checklist.

Reproduce inside the existing SIF with `audit_m2_04_saved_history.py`, writing each run to a separate `research/solana/data/tmp/` output. The local identity-level gzip and source report are required and are ignored by Git.

Evidence: [`m2-04-regression-20261114.json`](m2-04-regression-20261114.json), SHA-256 `711c3b2de38f756326986c663d9ee5ab9f71da348bb2d499f2721551fd26e069`. Run outputs (retained locally in ignored E:/data/tmp) have SHA-256 `d94db80c6decc2a8d3cc7ba8a64a4a4e233f57cb6b1a91b97568de4751fc19b1` and `0fc481e1d6b1796709b68b52f264cd99d235263aafc8763e6814a723a1ddb65b`. No identity-level or raw account data was committed.
