# e1064 block-presence full-range attempt — 2026-11-14

## Result

**INCOMPLETE — no new full-range RPC result.** A metadata-only `getBlocks` run was started against the public Solana mainnet endpoint using 10,000-slot inclusive chunks. The first request did not return after more than 150 seconds. It was manually interrupted to avoid leaving a long-running request or adding traffic. No chunk completed, the independent full-range check was not run, and no Run 2 was started.

At the time of this attempt the utility did not yet write its initial checkpoint before the first HTTP request. Therefore no report or checkpoint was created. The script was then improved to write a small checkpoint before each request; the revised script passes the unit tests listed below. The attempted run itself is not evidence that the endpoint timed out or returned an error: it only establishes that no response was received before cancellation.

## Scope and resource use

- Range: e1064 `[459648000, 460080000)`; 432,000 slot positions.
- Request plan: 44 `getBlocks` calls, each at most 10,000 slots, finalized commitment.
- Persistence policy: only per-chunk counts/hashes and small discrepancy samples; no RPC slot list, block body, transaction, CAR, snapshot, or Parquet.
- Input index: `research/solana/data/raw/epoch=1064/epoch-1064.slots.txt` (4,309,550 bytes; local SHA-256 is recorded in prior evidence).
- E: had 29,507,321,856 free bytes before the attempt. No downloaded dataset was written.
- Output/checkpoint existence was checked after interruption; both were absent because the first response had not completed.

## Existing evidence retained

The prior bounded checks remain valid only for their sampled ranges: two 128-slot runs matched the Old Faithful index in all three windows; the independent check recomputed the local index and sampled comparisons. They do not establish full-epoch equality. The existing source audit records 430,954 unique Old Faithful block slots in e1064 versus 430,364 from ValidBlocks `/api/blocks-live`, a difference of −590. This attempt did not resolve that difference.

Historical assigned-leader schedule coverage is also still incomplete: no verified complete schedule was found for e1020/e1024, and produced-block metadata cannot fill leaders for slots without blocks.

## Reproduction and validation

The revised utility is [`audit_m2_03_block_presence_e1064.py`](../../audit_m2_03_block_presence_e1064.py). It refuses to overwrite a report, checkpoints before each HTTP request, and can resume completed chunks with `--resume`.

```powershell
python -m unittest discover -s research/solana/pipeline -p 'test_m2_03_block_presence_e1064.py' -v
python research/solana/pipeline/audit_m2_03_block_presence_e1064.py `
  --run-label e1064-full-range-r1-YYYYMMDD `
  --output research/solana/pipeline/evidence/m2-03/e1064-block-presence-r1-YYYYMMDD.json `
  --chunk-size 10000 --delay-seconds 0.5 --timeout-seconds 90 --max-retries 3
```

Only after Run 1 completes, run a second fresh label/output and verify both reports:

```powershell
python research/solana/pipeline/verify_m2_03_block_presence_e1064.py `
  --run1 research/solana/pipeline/evidence/m2-03/e1064-block-presence-r1-YYYYMMDD.json `
  --run2 research/solana/pipeline/evidence/m2-03/e1064-block-presence-r2-YYYYMMDD.json `
  --output research/solana/pipeline/evidence/m2-03/e1064-block-presence-independent-YYYYMMDD.json
```

Do not label absent `getBlocks` rows as skipped slots without consensus/leader evidence. M2-03 remains **Chờ kiểm chứng**.
