# M2-04 — BAM status and validator client history

## Result and scope

**Historical source collected; coverage is insufficient for cohort assignment or M4 DiD.** On 2026-11-13, the collector captured the current and delinquent vote accounts returned by Solana mainnet-beta `getVoteAccounts` at finalized commitment, then queried the corresponding Jito Validator History PDAs at finalized commitment. The current-epoch boundary was 1085, so the exported history frame is epochs **736–1084** (349 complete epochs). This is a current-survivor panel, not the historical network universe; validators that exited before the snapshot are absent.

The BAM signal is the on-chain `ValidatorHistoryEntry.is_bam_connected` byte: `0` means not connected, `1` means connected, and `255`/missing/unrecognized is retained as `unknown`. Client type and version are separate fields. The public Jito Kobe history endpoint was queried for five representative client IDs; all five client labels matched the on-chain IDs, and none of the five responses exposed `is_bam_connected`. A client label, Jito software version, JIP eligibility, or reward is not used as a substitute for BAM connection evidence.

The on-chain layout and sentinel semantics come from the [Jito Validator History account source](https://github.com/jito-foundation/stakenet/blob/master/programs/validator-history/src/state.rs); Solana's RPC methods document the current/delinquent vote-account snapshot and finalized multiple-account reads ([`getVoteAccounts`](https://solana.com/docs/rpc/http/getvoteaccounts), [`getMultipleAccounts`](https://solana.com/docs/rpc/http/getmultipleaccounts)). The [Jito API documentation](https://www.jito.network/docs/stakenet/validator-history/developers/api/) describes epoch-filtered client-history responses. The data-fields guide documents client type/version as software-client observations, separate from BAM status ([Jito data fields](https://www.jito.network/docs/stakenet/validator-history/data-fields/)).

## Measured coverage

| Measure | Result |
|---|---:|
| Vote accounts in snapshot | 699 (660 current, 39 delinquent) |
| Frame | 349 epochs × 699 accounts = 243,951 validator–epoch cells |
| History accounts found / missing | 679 / 20 |
| BAM status observed / unknown | 79,013 / 164,938 |
| BAM status coverage | 32.39% of full frame |
| Client type observed | 199,337 / 243,951 (81.71%) |
| M2-02 selected epochs | 40 × 699 = 27,960 cells |
| BAM status observed on selected epochs | 8,506 / 27,960 (30.42%) |
| Selected-epoch BAM status | 4,612 connected; 3,894 not connected; 19,454 unknown |
| Client API spot checks | 5/5 labels matched; API BAM bit present in 0/5 |
| Fully observed validators across all 349 epochs | 0/699 |
| Adjacent observed status changes | 942 `0→1`; 871 `1→0` |

The on-chain flag is not absorbing in the observed adjacent pairs. No validator can be classified as fully observed never-treated, and there are zero prefix-complete not-yet-treated cells under the draft window. Therefore **M4 DiD cohorts are not ready**. This is a data-coverage result; it does not estimate causal effects.

## S-01 launch-window cross-check — 2026-11-13

The S-01 protocol-timeline verification compared the 2025-09-25 BAM early-mainnet announcement with this validator-history panel. The project maps that date to epoch 854, but the panel has **0/699 BAM statuses observed** there: 0 connected, 0 not connected, and 699 unknown. Client type is present for 552/699 accounts; it is not a proxy for the BAM connection bit. The first epoch with any BAM status in this current-survivor panel is epoch 964 (629/699 observed: 301 connected, 328 not connected, 70 unknown). This does not identify networkwide first adoption because the panel excludes validators that exited before the current snapshot.

Consequently epoch 854 is not a usable validated BAM treatment boundary from this source. Unknown cells remain unknown, not untreated. See the [S-01 protocol timeline](../../validation/protocol-timeline-20261113.md) and its [machine-readable RPC evidence](../../validation/protocol-timeline-20261113.json).

## Artifacts and integrity

Only compact aggregate evidence is committed. The identity-level panel, account responses, and full validator–epoch export remain in ignored local `research/solana/data/` paths.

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
- The available output supports describing direct on-chain BAM history where observed, but it does not meet the Notion completion gate for reliable treated/control cohort construction. M2-04 remains **Chờ kiểm chứng**.
