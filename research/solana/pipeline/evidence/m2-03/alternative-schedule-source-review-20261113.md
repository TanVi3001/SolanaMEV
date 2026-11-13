# M2-03 alternative historical schedule source review — 2026-11-13

## Question

Can a free, reproducible public source replace the missing full slot-to-leader
mapping for the selected historical epochs without downloading multi-tens-of-GB
snapshots or relying on an authenticated paid archive?

## Bounded source review

| Source | Publicly documented coverage | What it can establish | Why it does not replace the required mapping |
|---|---|---|---|
| Solana `getSlotLeaders` | Up to 5,000 consecutive slot identities per request | Exact slot-to-leader values when the RPC has that epoch schedule | The read-only probe returned “leader schedule … unavailable” for e1020/e1024/e1037/e1053/e1064 on both public RPCs, while a current e1085 control worked. |
| DexData leader-schedule endpoint | Current slot through end of next epoch; up to 1,000 slots/call; requires an API key | Exact current/future slot assignments | The API explicitly rejects `startSlot` outside its current/next-epoch scheduled window, so it is not an archival source for the historical frame. |
| Mostly Right validator-history dataset | Epochs 642–1052; includes `assigned_slots`, `produced_blocks`, and `skipped_slots` by vote account | Potential aggregate per-validator cross-check for e1020/e1024 | It does not publish one leader identity for every slot. Its page says the validator rows come from Marinade public epoch snapshots; this is not independent of the already checked schedule producer. Its usage rights are not stated. |
| Marinade `stakes.json` + `validators.json` sidecars | Per-stake-account active delegation/validator identity plus validator-epoch vote-account/stake rows | Could support an aggregate stake/identity check | An 8 KiB byte-range inspection of both files for e1020/e1024 found that both were generated at each epoch's final slot. `stakes.json` rows have a stake-account key and validator identity but no vote-account key; `validators.json` rows have vote account and stake but no node identity in the sampled pre-Alpenglow shape. No exact join between vote account and node identity is established. The pinned parser uses `epoch_stakes(E)` captured at the first slot of E-1, not a proved equivalent of these end-of-epoch sidecars. |
| Solarchive | Public Parquet for user transactions, token snapshots, and account snapshots; CC-BY-4.0 for its curated distribution | Transaction/block-slot evidence for blocks present in the archive | Its documented datasets do not offer a scheduled-leader-by-slot table; transaction data cannot identify the assigned leader for slots with no block. |
| Bitquery Data Store | Block/transaction Parquet exports | Potential paid historical block metadata/transaction checks | Full access is sold via the Data Store; block metadata does not itself provide scheduled leaders for skipped slots. |
| Trawl / Old Faithful scanning | Paid scanning service over archived Solana ledger data | Historical produced-block/archive research, subject to service scope | The checked pricing is paid per TB, and the service has not been shown to return the complete assigned leader schedule including skipped slots. |
| Pipe Network leader/vote performance | Documentation lists free no-key `/perf/leaders.json?epoch=` and `/perf/slots.json?from=&to=` endpoints and describes produced/skipped-slot performance by epoch and slot | Potential historical leader/performance cross-check | The docs do not establish that the response is a complete assigned-leader map for every slot, especially slots with no produced block. A bounded no-key probe for status, e1020, e1024, and an 11-slot e1020 range timed out on all 4 requests; no payload/schema was returned. This lead is not verified as a usable source. |

## Conclusion

No source has yet been confirmed to meet all three requirements for M2-03:
free access, an independent source, and an exact historical slot-to-leader
mapping that includes slots with no produced block. Pipe is a newly identified
free/no-key lead for per-slot performance data, but the bounded endpoint probe
timed out and the documentation alone does not prove schedule completeness.
The Mostly Right table may be useful as an **aggregate** cross-check for epochs
in its stated range, but it is not a replacement leader schedule and its
source lineage overlaps Marinade snapshots. The public transaction/block
sources describe blocks that exist; they cannot fill the leader for every
skipped slot.

This is a bounded documentation review, not proof that no such source exists.
No API key was used, no data table or Parquet was downloaded, and no archive
snapshot was staged. A paid/authorized archive or an approved snapshot
reconstruction environment is still needed to resolve the missing mappings.
S-01 must also keep the final epoch frame fixed before a full schedule run.

## References

- [Solana `getSlotLeaders` RPC](https://solana.com/docs/rpc/http/getslotleaders)
- [DexData historical-window limits](https://dexdata.io/endpoints/chain-analysis/leader-schedule)
- [Mostly Right validator-history dataset and schema](https://mostlyright.md/datasets/solana-validator-performance-and-behavior)
- [Pinned Marinade stake-sidecar parser](https://github.com/marinade-finance/solana-snapshot-parser/blob/80676f563d29e43216ea15fe0eb69be65c36c4ce/snapshot-parser/src/stake_meta.rs)
- [Pinned Marinade validator-metadata parser](https://github.com/marinade-finance/solana-snapshot-parser/blob/80676f563d29e43216ea15fe0eb69be65c36c4ce/snapshot-parser-validator-cli/src/validator_meta.rs)
- [Pinned Marinade leader-schedule parser](https://github.com/marinade-finance/solana-snapshot-parser/blob/80676f563d29e43216ea15fe0eb69be65c36c4ce/snapshot-parser-validator-cli/src/leader_schedule.rs)
- [Solarchive datasets, coverage, and license](https://solarchive.org/)
- [Bitquery Solana Data Store](https://docs.bitquery.io/docs/cloud/solana/)
- [Trawl Old Faithful scanner](https://trawl.run/)
- [Pipe leader and vote performance endpoint](https://pipe.network/solana/services/perf-stats)
- [Pipe Solana endpoint documentation and free-tier limits](https://pipe.network/dashboard/docs/solana)
- [Machine-readable RPC probe](get-slot-leaders-probe-20261113.json), SHA-256 `ec0b73e81f1649a6659858004454cc085b55dad330be35ba7b7bc0a823168e20`
- [8 KiB stake/validator sidecar prefix probe](stake-sidecar-prefix-probe-20261113.json), SHA-256 `b13001f76d566ed6d6df8dfea03946f3e1c3fd33efa66d6f6a4c29af6419b37a`
- [Bounded Pipe endpoint probe](pipe-leader-endpoint-probe-20261113.json), SHA-256 `aed46519567e23dfe4dbbfa95cf270da121441cf4fd6a34e45efca3af2cfa4f8`
