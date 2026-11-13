# S-01 — Protocol activation timeline and M2 gate

**State: Chờ kiểm chứng.** The slot-time feature accounts and Alpenglow consensus handoff have direct finalized-mainnet RPC evidence. BAM's early-mainnet announcement date is verified, but the available validator-history panel cannot verify a common or per-validator BAM treatment start at that date.

## Verified chain milestones

The collector queried the five feature accounts in one finalized `getMultipleAccounts` request. Each account was owned by the Feature Gate program, was nine bytes long, and decoded as `Option<Slot>` with tag `1` and a little-endian activation slot. The account format follows Solana's [`Feature` struct](https://github.com/solana-labs/solana/blob/master/sdk/program/src/feature.rs); the Solana Foundation explains that the gates activate at an epoch start and the shorter slot duration takes effect at the following boundary ([SIMD-0525 rollout](https://solana.com/upgrades/reduced-slot-times)).

| Feature | Epoch / slot | Source | Confidence |
|---|---|---|---|
| SIMD-0525 target 350 ms | Gate e1019 at slot 440,208,000; runtime effect e1020 at slot 440,640,000; feature `iBRL5RuWhw4yqaAZu96RUULHckHTZAoe2b77qaV38JZ` | Finalized `getMultipleAccounts` observation in [machine evidence](protocol-timeline-20261113.json); [Solana Foundation rollout](https://solana.com/upgrades/reduced-slot-times) | High: finalized account stores the gate slot; Solana documents the next-epoch effect boundary. |
| SIMD-0525 target 300 ms | Gate e1023 at slot 441,936,000; runtime effect e1024 at slot 442,368,000; feature `iBRLL3k18HST852F1Mf3Lv83waTNQmmqvKDxvYGwQFL` | Finalized `getMultipleAccounts` observation in [machine evidence](protocol-timeline-20261113.json); [Solana Foundation rollout](https://solana.com/upgrades/reduced-slot-times) | High: finalized account stores the gate slot; Solana documents the next-epoch effect boundary. |
| SIMD-0525 target 250 ms | Gate e1036 at slot 447,552,000; runtime effect e1037 at slot 447,984,000; feature `iBRLMc81UjRa8fn8A6eE8bJTnRbgQoPTynM51akENCV` | Finalized `getMultipleAccounts` observation in [machine evidence](protocol-timeline-20261113.json); [Solana Foundation rollout](https://solana.com/upgrades/reduced-slot-times) | High: finalized account stores the gate slot; Solana documents the next-epoch effect boundary. |
| SIMD-0525 target 200 ms | Gate e1052 at slot 454,464,000; runtime effect e1053 at slot 454,896,000; feature `iBRLjhJnkmDZgNoZRDMW11d8ZV7HvsL3vAyRjZB5npW` | Finalized `getMultipleAccounts` observation in [machine evidence](protocol-timeline-20261113.json); [Solana Foundation rollout](https://solana.com/upgrades/reduced-slot-times) | High: finalized account stores the gate slot; Solana documents the next-epoch effect boundary. |
| Alpenglow gate and consensus handoff | Gate e1064 at slot 459,648,000; genesis block slot 459,652,999; consensus begins slot 459,653,000 | Finalized feature account and `getAgGenesisCert` observation in [machine evidence](protocol-timeline-20261113.json); [Solana Foundation rollout](https://solana.com/upgrades/alpenglow) | High: finalized feature account and certificate RPC identify distinct gate and consensus-switch slots. |
| BAM early-mainnet announcement and candidate exposure window | Announcement 2025-09-25; candidate epoch 854, slots `[368,928,000, 369,360,000)`; actual validator treatment slot/epoch unresolved | [Jito Foundation announcement](https://www.jito.network/blog/september-monthly-roundup-2025/); [M2-04 on-chain Validator History evidence](../pipeline/evidence/m2-04/README.md) | High for the announcement only; no treatment-start confidence because BAM status is unknown for all 699 sampled survivors at e854. |

For Alpenglow, the finalized `getAgGenesisCert` RPC returned genesis block slot **459,652,999**, so consensus starts at slot **459,653,000**. This is 5,000 slots after the epoch-1064 gate. The Solana Foundation describes the same transition and says the new consensus handoff, not merely gate activation, is the actual protocol switch ([Alpenglow rollout](https://solana.com/upgrades/alpenglow)).

The RPC capture used context slot **468,940,202** at finalized commitment. The report records each feature account's owner, nine-byte payload, hex and SHA-256, the full `getAgGenesisCert` result and its canonicalized SHA-256. The latest public observation verifies the historical activation slots because those are stored in the on-chain feature accounts; it is not a historical account-state proof for other data.

## BAM: launch announcement versus validator exposure

Jito's official [September 2025 roundup](https://www.jito.network/blog/september-monthly-roundup-2025/) says early mainnet launch was announced on **2025-09-25** and that initial validators were being onboarded. This is evidence of a launch/onboarding milestone, not a feature gate or a date when all validators became treated.

The project's date-to-epoch mapping places that date in epoch **854**, slots `[368,928,000, 369,360,000)`. In the M2-04 finalized account-history snapshot, the current-survivor panel has:

| Epoch | Panel | BAM connected | BAM not connected | BAM unknown | Client type observed |
|---:|---:|---:|---:|---:|---:|
| 854 (launch-date candidate) | 699 | 0 | 0 | 699 | 552 |
| 964 (first epoch with any BAM bit observed in this panel) | 699 | 301 | 328 | 70 | 625 |

Thus client history exists at epoch 854 for 552 accounts, while the BAM byte is unknown for all 699. The first explicit BAM status in this panel appears at epoch 964. Unknown is not the same as disconnected. The panel contains only the 699 accounts returned by a single current/delinquent vote-account snapshot and excludes validators that exited before capture; epoch 964 is **not** asserted to be the first BAM adoption in the network. These results mean that this history cannot identify a BAM treated/control cohort around the September 2025 launch.

## Consequences for the M2 windows

- Epochs 1020, 1024, 1037, and 1053 are genuine global slot-time steps. Their effect begins one epoch after the on-chain feature gate. They are not BAM adoption dates and are global interventions, so their time-varying outcomes may be confounders in a BAM analysis.
- Epoch 1064 contains the Alpenglow feature gate, but the consensus treatment starts at slot 459,653,000. Ingestion and outcome definitions must preserve this within-epoch boundary.
- Epoch 854 is source-available as a CAR window but does not supply an observed BAM treatment variable for this panel. Do not describe it as a validated BAM treatment window or force unknown statuses into controls.
- This timeline verifies the four slot-time gates and Alpenglow. **S-01 remains Chờ kiểm chứng** until the research design resolves BAM per-validator exposure/coverage and approves the treatment/control windows. S-05 HPC access/quota is separately still unverified.

## Reproduction and evidence

From PowerShell at the repository root:

```powershell
python research\solana\validation\verify_protocol_timeline.py
```

The command makes two read-only finalized RPC calls (`getMultipleAccounts` and `getAgGenesisCert`) and reads the committed M2-04 aggregate CSV/summary. It does not download CARs, contact HPC, or submit jobs.

- Machine-readable evidence: [`protocol-timeline-20261113.json`](protocol-timeline-20261113.json), SHA-256 `555b3ed73040054de6d3e9738f01456e2e268c32152c6645e3f3059904bb7423`.
- BAM coverage input: [`M2-04 epoch coverage`](../pipeline/evidence/m2-04/m2-04-epoch-coverage-20261113.csv), SHA-256 `9363a9a1625efc3986c9ec56ae2e2d0accb08fce5bc3b189363313722f61add5`.
- BAM source/account coverage note: [`M2-04 evidence`](../pipeline/evidence/m2-04/README.md).
- Project mapping and CAR candidate: [`M2-01 source preflight`](../pipeline/evidence/m2-01/README.md), candidate epoch 854. The mapping is not a treatment date.


## Additional official Jito API schema probe — 2026-11-13

The official [Validator History API documentation](https://www.jito.network/docs/stakenet/validator-history/developers/api/) documents an epoch-filtered per-vote-account history endpoint. A bounded live probe used the vote account shown in that documentation, not a random sample. Its e854 record returns client_type BAM and version 2.3.10; its e1064 record returns client_type BAM and version 4.3.2. Neither response contains an is_bam_connected field. These are client/version observations for one documented example account, not a representative validator sample and not direct connection status.

The official [data-field documentation](https://www.jito.network/docs/stakenet/validator-history/data-fields/) describes is_bam_connected separately: it is derived from a per-validator BAM connection-rate signal and written to a history entry by the keeper. The epoch-filtered bam_validators endpoint was also checked: e854 returned 0 rows, e895 returned 115 (49 eligible, 66 ineligible), and e1064 returned 377 (146 eligible, 231 ineligible). This endpoint is a BAM delegation-eligibility list, not a census of all connected validators; zero rows at e854 does not prove no validator was connected.

The probe therefore confirms a possible historical client-label source and a selected delegation-eligibility panel, but does not identify the network-wide per-validator BAM treatment start. S-01 remains waiting for an approved exposure definition and sufficient historical coverage. The machine-readable summary and exact request scope are in [jito-bam-api-probe-20261113.json](jito-bam-api-probe-20261113.json); the reproducible read-only probe is [probe_jito_bam_api.py](probe_jito_bam_api.py).

Report SHA-256: 5735fbff16b0b76fcf90590eff0b9727f025815b70545f4d3a77c8c1274fa7ca. Reproduce with: python research/solana/validation/probe_jito_bam_api.py --report research/solana/validation/jito-bam-api-probe-20261113.json --delay-seconds 0.25