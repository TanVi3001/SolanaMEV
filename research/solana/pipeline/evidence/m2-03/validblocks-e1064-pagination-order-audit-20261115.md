# M2-03 acceptance addendum: e1064 ValidBlocks pagination audit

**Date:** 2026-11-15
**Status:** pagination evidence PASS; M2-03 remains PARTIAL/BLOCKED and `Chờ kiểm chứng` in Notion.
**Scope:** saved ValidBlocks pages and the existing Old Faithful slot index only. No new API crawl, RPC call, CAR/snapshot download, or HPC job was run.

## Result

The saved ValidBlocks response set is complete and internally consistent for the provider's reported listing:

| Check | Result |
|---|---:|
| Page numbers | 861/861, contiguous (1–861) |
| Requested limit / inferred page size | 5,000 / 500 rows |
| Page row counts | 860 pages × 500; final page 364 |
| Rows / unique slots | 430,364 / 430,364 |
| Within-page slot ordering | Strictly descending on every page |
| Inter-page boundaries | 860/860 strictly descending |
| Duplicate slots / identity conflicts | 0 / 0 |
| Run 1 ↔ offline Run 2 | Semantic report and difference CSV match |
| Independent replay | PASS; checkpoint SHA-256 matches captured report |

The requested `limit=5000` is not the observed page size. The API returned at most 500 rows per page, so 861 pages is consistent with 430,364 rows at an inferred page size of 500. The implementation now checks this against the observed page distribution instead of treating the request parameter as a provider guarantee. The [ValidBlocks API documentation](https://dashboards.validblocks.com/api-docs) describes `/api/blocks-live` as a per-block listing and exposes the page and total fields used here.

## The 590-slot difference

The Old Faithful index contains 430,954 in-epoch indexed block slots. The full ValidBlocks page set contains 430,364 unique slots. Their intersection is 430,364; 590 are Old Faithful-only and zero are ValidBlocks-only, yielding `ValidBlocks - Old Faithful = -590`. The 590 slots form 125 contiguous runs; the largest is `[459740523, 459740841]` (319 slots).

This rules out a pagination gap or duplicate-page explanation **within the saved ValidBlocks responses**: every provider page was replayed from its saved body and checksum, page numbering is contiguous, and slot order is monotonic across page boundaries. It does not explain why the two sources contain different sets. ValidBlocks documents `/api/blocks-live` as a produced-block listing; Old Faithful's input is a slot index derived from its CAR archive and [archive indexes](https://docs.old-faithful.net/references/cli-arguments). The provider's upstream inclusion policy and any source/definition difference remain unknown.

Solana's [`getBlocks` documentation](https://solana.com/docs/rpc/http/getblocks) says returned values are confirmed block slots and skipped slots are omitted, which could help classify the difference if a reliable finalized RPC response is available. The previous bounded public-RPC attempt returned no response, so none of the 590 is labeled skipped or produced based on that failed request. The difference remains **unresolved**.

## M2-03 Definition of Done review

The current Notion page was read on 2026-11-14; status is `Chờ kiểm chứng` and its DoD is unchanged.

| Notion DoD | Assessment |
|---|---|
| Checkable slot-to-leader mapping and count of unmatched slots | **PARTIAL / NOT PASS overall.** The three existing pilot epochs remain validated and the e1064 produced-block listing is now independently paginated, but the complete selected research frame is not mapped; e1020/e1024 assigned-leader schedules remain unavailable. The 590-slot source difference also remains unexplained. A producer listing is not a scheduled leader map for skipped slots. |
| Never fill a null leader with the preceding validator | **PASS as a code invariant.** The schedule validator requires non-null string vote/node identities; a regression test now rejects a null node identity. No forward-fill or prior-validator substitution is performed. This invariant alone does not complete the mapping deliverable. |

**Recommended Notion status: keep `Chờ kiểm chứng`.** Do not mark M2-03 complete. The remaining evidence gap is assigned-leader coverage for the final selected epochs, especially e1020/e1024, plus a reliable independent source to explain or classify the 590-slot difference.

## Validation evidence

- Pinned environment: existing `solmev.sif`, SHA-256 `97a5669c53f92e4b0897c2b9fcce547a05f4a724d26370759ad777195edaa834`; Apptainer 1.5.5; Python 3.11.18. No image rebuild.
- **33/33 tests PASS** across the ValidBlocks capture, independent verifier, e1064 chunk-summary, and leader-schedule suites. The test log is local/ignored at `research/solana/data/tmp/m2-03-pagination-tests-20261115.log` (SHA-256 recorded in `m2-03-pagination-order-audit-20261115.json`).
- Existing source checkpoint SHA-256 before and after audit: `c0d3423f664816d3f80c36c96aca3138fe04ff11bd246dce28df1b825b0748e2`. A byte-identical scratch copy was used for the two offline capture replays; the original checkpoint was not rewritten.
- Old Faithful index SHA-256: `8ce76822263b3e85d344628fc13ddd644c42d3d888cdb2ad8dc8a808289f9841`.
- Independent machine-readable report: [`validblocks-e1064-independent-check-pagination-order-20261115.json`](validblocks-e1064-independent-check-pagination-order-20261115.json), SHA-256 `74347a72a3f4077fa1fe6a7c87a84f5cdc2304f3ebb422977e4b223736f727a5`; its `.sha256` sidecar is committed beside it.
- Run 1 and Run 2 replays used only the local compressed response checkpoint. No network calls were made during these replays or the independent check.

The compact run record, exact checksums, and test command are in [`m2-03-pagination-order-audit-20261115.json`](m2-03-pagination-order-audit-20261115.json). The historical reports and original capture remain unchanged.

## Reproduction

Run inside the existing E-backed WSL builder and pinned SIF from the repository root. The full SQLite checkpoint and Old Faithful index are local/ignored inputs; no CAR is needed for this audit. Choose new output names because the scripts refuse to overwrite existing evidence.

```powershell
wsl.exe -d SolMEVBuilder -u root -- apptainer exec --cleanenv `
  --bind /mnt/e/BlockChain/NCKH_BlockChain:/repo `
  --env PYTHONDONTWRITEBYTECODE=1 `
  --env TMPDIR=/repo/research/solana/data/tmp `
  --env TMP=/repo/research/solana/data/tmp `
  --env TEMP=/repo/research/solana/data/tmp `
  /mnt/e/BlockChain/NCKH_BlockChain/research/solana/environment/build/solmev.sif `
  /opt/venv/bin/python -m unittest -v `
  test_validblocks_e1064_pages test_verify_validblocks_e1064_pagination `
  test_m2_03_block_presence_e1064 test_leader_schedule
```

The independent verifier command and expected input checksums are recorded in the JSON run record. It writes a new output file and never overwrites a report or changes the historical source evidence.
