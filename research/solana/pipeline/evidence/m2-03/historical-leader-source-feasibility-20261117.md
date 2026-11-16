# M2-03 historical leader-source feasibility review - 2026-11-17

## Result

**Status: PARTIAL/BLOCKED.** The documentation-only review did not find a directly accessible, independently verifiable full historical slot-to-scheduled-leader map for epochs 1020 and 1024. It made no RPC/API calls, used no credentials, and downloaded no chain data.

| Source | What its published interface provides | Fit for the missing maps |
|---|---|---|
| [Solana `getLeaderSchedule`](https://solana.com/docs/rpc/http/getleaderschedule) | Schedule selected by a slot, when available from that RPC; null means unavailable from that response. | Saved R1/R2 for e1020/e1024 returned null. This is not proof that no other provider has them. |
| [ValidBlocks API](https://dashboard.validblocks.com/api-docs) | Its leader-schedule endpoint documents current-epoch slots for one validator; blocks-live provides per-block observations for a selected epoch. | The documented schema does not provide a complete scheduled-leader map for historical absent slots. This is inferred from the endpoint scope and response shape. |
| [validators.app API](https://www.validators.app/api-documentation) | Per-validator/per-epoch aggregates including leader slots, produced blocks, and skipped slots; docs require an API token. | Useful only for aggregate cross-checks if authorized access is available; not a per-slot schedule map. No token was used. |
| [Marinade snapshot parser](https://github.com/marinade-finance/solana-snapshot-parser) | Can reconstruct one row per slot from epoch stake state in a snapshot; publishing the result is handled by a separate pipeline. | A possible route if a vintage-correct snapshot or already-published schedule artifact can be obtained. No direct public artifact URL was identified in the reviewed repo page; no full snapshot was fetched. |

## e1064 difference

The previously saved independent finalized `getBlocks` check confirms all 590 slots present in Old Faithful but absent from the ValidBlocks listing are produced-block slots. Do not label them skipped. The ValidBlocks omission cause remains **UNKNOWN**; this source review does not identify it.

## Reproduction and limits

This report records public documentation reviewed on 2026-11-17 and the scope of the already-saved RPC evidence. It does not claim an exhaustive search of all commercial archive providers. It is not a live independent-provider validation and does not complete M2-03.

Machine-readable source matrix: [`historical-leader-source-feasibility-20261117.json`](historical-leader-source-feasibility-20261117.json).

**Notion recommendation: keep `Chờ kiểm chứng`.** The remaining acceptance gap is a vintage-correct historical slot-to-leader map over the required research frame, plus resolution or bounded characterization of the ValidBlocks 590-slot omission.
