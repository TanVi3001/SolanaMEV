# M1-04 — Swap-count comparison (Hoàn thành bằng public-RPC fallback)

## Current result

The comparison scope and reproducible query are prepared, and the local-data preflight ran successfully. The actual Dune query has **not** run, so there is no Dune-specific discrepancy result. The user authorized a free independent source as fallback; the full raw-RPC comparison below completes that fallback deliverable, but it must not be described as a Dune comparison.

| Source | Swap count | Scope | Discrepancy |
|---|---:|---|---:|
| Old Faithful local decoder | 1,319 | Successful Raydium CPMM `swap_base_input` instructions with input/output token transfers reconciled; 1,210 transactions in slots `[459648000, 459650000)` | 0.302343% vs raw RPC; Dune pending |
| Solana Labs public RPC | 1,323 | Successful CPMM `swap_base_input` instruction rows, same 2,000-slot interval; raw chain source | 0.302343% vs local |
| Dune `dex_solana.trades` | Not run | Same intended slot interval and Raydium CPMM program ID; no query result/export | Not measured; separate follow-up only if Dune itself is required |

Local preflight confirmed 2,000 slot rows in the requested window, 1,319 decoded rows, 0 duplicate local join keys, minimum/maximum present-block timestamps `2026-10-21T13:36:05Z` and `2026-10-21T13:43:17Z`, and the matching Dune partition month `2026-10`.

## Reproduction artifacts

- Query: [`m1_04_dune.sql`](../pipeline/validation/m1_04_dune.sql)
- API execution runner: [`run_dune_query.py`](../pipeline/validation/run_dune_query.py)
- Comparator: [`compare_dune.py`](../pipeline/validation/compare_dune.py)
- Instructions: [`README.md`](../pipeline/validation/README.md)
- Local preflight JSON: [preflight.json](../data/derived/epoch=1064/slot_range=459648000-459649999/run=20261112T213943766014Z/dune/preflight.json) (small generated audit artifact; the current data ignore rules only exclude large raw/Parquet/CAR files)

The query is pinned to the same 2,000 slots, Raydium CPMM program ID `CPMMoo8L3F4NbTegBCKVNunggL7H1ZpdTHKxQB5qKP1C`, and Dune's UTC `block_month` partition. SQL SHA-256: `08ed58e0ada9e465554d04ba7a4840a01836167f7798d62f150c1693b3ad0b42`. Comparison key is `(signature/tx_id, outer_instruction_index, inner_instruction_index)`. For unique matched keys, the comparator also checks input/output mints, vaults and raw amounts; missing fields remain unverified, and differences are saved in the mismatch CSV.

## Limitation and blocker

Dune's public table schema has trade rows, slot, program ID, signature, and instruction indices, but no Raydium instruction-variant field. Therefore its CPMM-program rows may include variants outside the local `swap_base_input` decoder. Count deltas must be accompanied by exact-key overlap and mismatch review; they are not by themselves precision, recall, or proof that either source is wrong.

The 2026-11-13 re-check found `DUNE_API_KEY` absent from the Windows process/user environments and from both default-user and root WSL login shells. The wrapper stopped before any API request; no Dune execution ID was created and no query credit was consumed. This supersedes the earlier note that a Dune-related variable was present in WSL, which is not reproducible now. The runner also supports a hidden interactive prompt, or the user can export the CSV from Dune UI. The `<1%` goal remains a target and must not be reported as achieved without measured output.

## Source references

- Dune public schema for [`dex_solana.trades`](https://dune.com/data/dex_solana.trades)
- [Dune Execute SQL API](https://docs.dune.com/api-reference/executions/endpoint/execute-sql)
- [Dune DEX data overview](https://docs.dune.com/data-catalog/curated/dex-trades/overview)

## Official source recheck — 2026-11-13

The current Dune data-catalog page confirms that `dex_solana.trades` is the public curated Solana DEX table and lists the fields used by the locked query and join: `block_slot`, `project_program_id`, `tx_id`, `outer_instruction_index`, and `inner_instruction_index`. It does not list a Raydium instruction-variant field, so the local scope limitation above still applies.

Dune's current raw-SQL execution endpoint is `POST /api/v1/sql/execute`; its official documentation marks `X-Dune-Api-Key` required and says execution consumes credits based on compute usage. The runner's endpoint and small-tier default match that documented path. The API key is still absent from this environment, and no query was submitted. An exported CSV from the Dune UI remains an alternate way to supply the result, but the public table preview is not the exact-window query result.

## Independent public-RPC fallback — 2026-11-13

The user confirmed that Dune is view-only, with no SQL execution or CSV export. I checked the available free sources and selected the official Solana Labs public mainnet RPC because it returned finalized transaction-bearing blocks for the pilot interval. This source can independently count raw successful Raydium CPMM swap instructions over the exact 2,000-slot interval. It is not another curated DEX indexer, so the output will be reported as a raw-RPC comparison rather than as a Dune result.

- `getBlocks` preflight: 1,988 finalized blocks, exactly matching the local pilot's 1,988 present blocks; 12 slots were skipped, with no inventory differences.
- Four-slot full-block probe: all transaction counts and block times matched. The sample contained one successful `swap_base_input` and one successful `swap_base_output`; the input instruction matched the local row and all eight checked fields.
- Full-window `getBlock` acquisition is complete: 1,988/1,988 blocks fetched; 12 skipped slots; no inventory, transaction-count, block-time, or missing-metadata discrepancies. The 1,319 local successful base-input rows all match RPC keys and all eight checked fields. RPC has four additional successful 40-byte `swap_base_input` instructions outside the local exact-24-byte decoder rule; counts, scope, and artifact paths are detailed in [the public-RPC report](../pipeline/validation/m1_04_public_rpc.md).
- PublicNode's no-key endpoint did not retain the needed historical window; the RPC probe returned a ledger floor later than the pilot. Dune remains unexecuted, so only the raw-RPC comparison can be measured here.

The full-window local/RPC successful `swap_base_input` counts are 1,319 and 1,323 (absolute difference 4; 0.302343% using RPC count as denominator). There are 25 successful `swap_base_output` rows and 402 failed recognized swap instructions in RPC. Exact-key overlap is 1,319; local-only keys 0; RPC-only keys 4; shared-row field mismatches 0. The four extra rows have 40-byte instruction payloads and are not included by the local decoder's exact 24-byte rule. All 497 response-body checksums verify. This 0.302343% is a raw-RPC/local comparison, not the Dune discrepancy; the fallback deliverable is complete under the user's instruction, while the Dune-specific `<1%` target remains unmeasured.

See [the public-RPC methodology and results](../pipeline/validation/m1_04_public_rpc.md) and the [runner README](../pipeline/validation/README.md). Keep the Dune-specific discrepancy marked pending unless an actual exact-window Dune result becomes available.
