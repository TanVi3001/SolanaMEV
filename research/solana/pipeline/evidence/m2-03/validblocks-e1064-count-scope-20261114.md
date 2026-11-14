# e1064 ValidBlocks count-scope recheck

**Status:** partial evidence; M2-03 remains `Chờ kiểm chứng`

**Capture:** 2026-11-14T13:28:15Z scripted report; one prior manual PowerShell recheck
**Reproduction script:** `research/solana/pipeline/probe_validblocks_e1064_scope.py`

Script SHA-256: `e93d5f1be68aba3225c730b7ab48869b6eefb8aca69d99da7b54d1084274bf94`. Test SHA-256: `0492703b67de1217af62ee8efbca812efdca4f9911cdc695e5a58f296f7855b6`.

## Checks performed

The manual PowerShell recheck and scripted capture each requested only:

1. `GET /api/blocks-epochs`, to read the e1064 stored-block metadata row.
2. `GET /api/blocks-live?epoch=1064&page=1&limit=5000`, to inspect one bounded page and its reported totals.

The script limits responses to 1 MB, uses a 45-second request timeout and a one-second delay, and stores response digests and selected metadata rather than raw bodies. The scripted capture is [`validblocks-e1064-count-scope-20261114.json`](validblocks-e1064-count-scope-20261114.json), SHA-256 `731816bf35518c925b470546745fb148cc303bde0570f35a935b48fbbecb38a8`.

## Results

| Check | Run 1: manual PowerShell | Run 2: scripted capture | Assessment |
|---|---:|---:|---|
| `/blocks-epochs` response | 16,747 bytes; SHA-256 `0fe54328…` | 16,747 bytes; SHA-256 `d2a215e0…` | Different complete payload digests; e1064's `startSlot`, `lastSlot`, `totalBlocks`, `sealed`, and `live` values matched. No byte-identical catalog claim. |
| `/blocks-live` page 1 | 500 rows; SHA-256 `0e3a9d14…` | 500 rows; SHA-256 `0e3a9d14…` | Page payload byte-identical. |
| Reported e1064 total | 430,364 | 430,364 | Catalog and page totals agree within each capture. |
| Page metadata | Requested 5,000; 861 pages; slots 460079999–460079497 | Same | Only page 1 was read; 860 pages were not fetched. |
| Local Old Faithful slot index | 430,955 unique rows total; one row at slot 459647999 is outside e1064 | Same checksum and counts | 430,954 rows lie within `[459648000, 460080000)`. |
| Difference | — | `430,364 - 430,954 = -590` | Still unexplained. It is not evidence that 590 slots were skipped or omitted by a particular source. |

The independent local index had SHA-256 `8ce76822263b3e85d344628fc13ddd644c42d3d888cdb2ad8dc8a808289f9841` and size 4,309,550 bytes. Its only out-of-epoch row is the preceding boundary slot 459647999; no duplicate rows were found.

The ValidBlocks documentation describes `/blocks-live` as a per-block listing for a selected epoch and documents `totalBlocks`, `totalBlocksAll`, `page`, and `totalPages`; `/blocks-epochs` lists epochs with stored block data. The same docs state that responses are cached and endpoints rate-limited ([API documentation](https://dashboards.validblocks.com/api-docs)). Old Faithful lists the per-epoch `.slots.txt` file among artifacts used to validate archive results ([OF1 file reference](https://docs.old-faithful.net/references/of1-files)). These descriptions do not explain the observed 590-count difference.

## QC and scope

- `catalog_vs_live_total_within_each_capture`: **PASS**.
- Manual vs scripted `/blocks-live` payload hash: **PASS**.
- Manual vs scripted `/blocks-epochs` payload hash: **DIFFERENT**; selected e1064 row values: **PASS**.
- Old Faithful index integrity and boundary accounting: **PASS**.
- Full ValidBlocks pagination and reason for the −590 delta: **NOT VERIFIED**.
- Focused offline tests: **11/11 PASS** for the scope probe and full predecessor-sidecar validator.
- No full API pagination, Solana RPC, CAR, block body, snapshot, or HPC was used. No raw API body or raw Old Faithful index was added to Git.

The probe reads an existing local Old Faithful index at `research/solana/data/raw/epoch=1064/epoch-1064.slots.txt`; it does not download it. To repeat the bounded capture, first provide the same local index and then use a fresh report path so the no-overwrite guard remains effective:

```powershell
python research\solana\pipeline\probe_validblocks_e1064_scope.py `
  --report research\solana\pipeline\evidence\m2-03\validblocks-e1064-count-scope-rerun.json
```

The capture will record the local index SHA-256 and refuse an oversized or missing index. It requests only the catalog and page 1. The checked-in report can be integrity-checked with `Get-FileHash -Algorithm SHA256` and its `.sha256` sidecar.

## M2-03 disposition

This check does not supply the missing assigned-leader map for e1020/e1024 and does not resolve the e1064 −590 count discrepancy. DoD remains unmet; task status stays `Chờ kiểm chứng`. Do not interpret the count delta as skipped slots or complete leader coverage.
