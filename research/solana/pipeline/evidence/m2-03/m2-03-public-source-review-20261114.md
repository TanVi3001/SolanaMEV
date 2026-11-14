# M2-03 public-source review — 2026-11-14

## Result

**BLOCKED — keep `Chờ kiểm chứng`.** The bounded public-source review did not find a verified, small public object that supplies a complete assigned `slot → leader` map for e1020/e1024. No snapshot or CAR body was downloaded.

The official Solana RPC reference documents `getLeaderSchedule`, but the recorded historical mainnet probes at e1020/e1024 returned `null`. The method definition does not promise archival retention, so this is evidence about the checked endpoint rather than proof that no archive exists.

The pinned Marinade snapshot parser is a technically plausible reconstruction route: it rebuilds one row per slot from `epoch_stakes(epoch)` and includes vote identity, node identity, and stake vintage. The checked public bucket has no schedule object for the target epochs. The available snapshot objects are metadata-only, `NEARLINE`, and roughly 110 GB each; their bodies exceed the current local free-space budget and remain untouched. Existing smaller sidecars have not been proven sufficient to reconstruct the required vintage and vote-to-node join.

The independent produced-block sample still matches 849/849 identities across e1037/e1053/e1064, but it cannot assign leaders to skipped slots. At e1064, the independent provider reports 590 fewer blocks than the Old Faithful in-epoch index. The cause and provider completeness remain unresolved. The earlier Pipe probe timed out on all four requests and supplied neither a response schema nor an alternative complete map.

## Evidence and sources

- [Solana RPC methods](https://solana.com/docs/rpc/http) — official method reference.
- [Marinade snapshot parser at the pinned producer commit](https://github.com/marinade-finance/solana-snapshot-parser/tree/80676f563d29e43216ea15fe0eb69be65c36c4ce) — documents `--output-leader-schedule` reconstruction from `epoch_stakes(epoch)`.
- [Valid Blocks API documentation](https://dashboards.validblocks.com/api-docs) — source for the bounded produced-block identity spot check.
- [Pipe Solana data documentation](https://pipe.network/dashboard/docs/solana) — candidate source whose existing bounded probe timed out.
- [Old Faithful OF1 file layout](https://docs.old-faithful.net/references/of1-files) — block archive/index source; the slot index does not provide assigned leaders for skipped slots.
- Machine-readable review: `m2-03-public-source-review-20261114.json`.
- Existing double recheck and independent sample: `m2-03-sequential-audit-20261114.json` and `leader-crosscheck-sequential-20261114.json`.

The local sequential audit already ran the three saved schedule exports twice; both rechecks were idempotent, the 22-test pipeline suite passed twice, and the 849/849 produced-block identity comparison is independent of the schedule exporter. This new source review is deliberately limited and does not claim an exhaustive survey of every commercial archive provider.

## Decision

Keep M2-03 in `Chờ kiểm chứng`. Reopen only when a complete source or an approved reconstruction environment is available, the e1064 count discrepancy is explained, and S-01 has approved the final windows. Do not infer assigned leaders from produced blocks or from adjacent epochs.
