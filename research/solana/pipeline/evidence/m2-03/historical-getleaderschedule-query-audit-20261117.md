# M2-03 historical `getLeaderSchedule` query audit — 2026-11-17

## Result

**Query semantics: PASS. Historical schedule availability from the tested public RPC: unavailable for e1020/e1024. M2-03 acceptance: still incomplete.**

The official Solana RPC documentation says a numeric first parameter to `getLeaderSchedule` is a **slot selector**: the RPC returns the schedule for the epoch containing that slot. `null` or an omitted first parameter selects the current epoch. A returned schedule maps validator identities to slot offsets relative to the requested epoch's first slot; `null` means that the requested epoch is unavailable from that RPC response. See [Solana `getLeaderSchedule` documentation](https://solana.com/docs/rpc/http/getleaderschedule).

The saved Run 1 and Run 2 used the correct request form for the historical epochs:

| Epoch | Slot used to select epoch | `getLeaderSchedule` | `getSlotLeaders` (16-slot probe) |
|---:|---:|---|---|
| 1020 | 440,640,000 | `NULL` | RPC error: leader schedule for e1020 unavailable |
| 1024 | 442,368,000 | `NULL` | RPC error: leader schedule for e1024 unavailable |

Both saved runs used the official `https://api.mainnet-beta.solana.com` endpoint with finalized commitment. This is not an independent-provider check: Run 1 and Run 2 are repeated observations from the same RPC source. The official documentation independently confirms that the earlier request did not accidentally pass an epoch number where a slot was required.

The RPC responses establish only that this endpoint did not serve the requested schedules in those saved runs. They do not establish that no historical schedule exists elsewhere. The current checked sources still do not provide vintage-correct maps for e1020/e1024 or a complete map over the final research frame. The internal ValidBlocks e1064 listing omission cause also remains unknown; finalized RPC separately confirms that all 590 Old Faithful-only slots are produced-block slots.

## Reproduction and checks

This is an offline verifier. It reads the saved R1/R2 JSON, their SHA-256 sidecars, and the source probe's epoch-slot constants. It makes no RPC request and downloads no chain data.

```powershell
py -3.11 -B research/solana/pipeline/evidence/m2-03/verify_historical_getleaderschedule_queries.py
```

| Validation | Result |
|---|---|
| Run 1: project-independent report/sidecar and request-shape verification | PASS |
| Run 2: repeat offline verification | PASS; semantic JSON identical |
| Independent read-back: Windows SHA-256 sidecar check | PASS |
| All saved request slots match e1020/e1024 epoch-start constants | PASS |
| New network calls / downloaded data | 0 / 0 bytes |

Verifier: [`verify_historical_getleaderschedule_queries.py`](verify_historical_getleaderschedule_queries.py). Machine-readable result: [`historical-getleaderschedule-query-audit-20261117.json`](historical-getleaderschedule-query-audit-20261117.json), SHA-256 `5d3e4a5c119b7c98efc031ebee75df1338f819caa25b22eacd120f8e053dfc59`.

The source reports are [`historical-rpc-configured-r1-20261114.json`](historical-rpc-configured-r1-20261114.json) and [`historical-rpc-configured-r2-20261114.json`](historical-rpc-configured-r2-20261114.json); their sidecars were independently validated by the verifier.

**Notion recommendation: keep `Chờ kiểm chứng`.** This closes the request-semantics question only; it does not satisfy the slot-to-leader mapping DoD.
