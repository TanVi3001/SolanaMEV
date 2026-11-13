# M1-04: independent public-RPC comparison

## Decision

The Dune UI account is view-only, so no executable Dune query or CSV export is available. A free alternative is available for a reproducible, instruction-level comparison: Solana mainnet's shared public JSON-RPC (`getBlocks` and `getBlock`). It returns raw finalized blocks rather than a second curated DEX table. This can independently validate the pilot's CPMM swap count and instruction keys over the same slot window, but it cannot reproduce Dune's USD valuation or prove that Dune's curated model emits exactly the same rows.

Use the public-RPC comparison as the external data source for the user's authorized M1-04 fallback, and keep the missing Dune result explicit. The fallback comparison is complete; do not describe the Dune-specific `<1%` benchmark as measured unless a Dune result is later obtained.

## Locked comparison scope

- Cluster: Solana mainnet, finalized commitment.
- Pilot: Old Faithful epoch 1064.
- Slot interval: `[459648000, 459650000)` (2,000 slots, including skipped slots).
- CPMM program: `CPMMoo8L3F4NbTegBCKVNunggL7H1ZpdTHKxQB5qKP1C`.
- Counting unit: one **successful** top-level or CPI instruction for each recognized Raydium CPMM swap instruction. Multiple swap instructions in one transaction count separately. Failed transactions are recorded separately and excluded from the successful-swap total.
- Recognized variants: `swap_base_input` and `swap_base_output`. Raydium documents these as its exact-input and exact-output swap instructions.
- Local row key: `(signature, outer_instruction_index, inner_instruction_index)`; RPC rows use the same identity, with top-level instructions represented by a null inner index.
- Local pilot input: `run=20261112T213943766014Z/{slots,swaps}.parquet`.

The locked Dune SQL filters the same slot interval and CPMM program, then reads `dex_solana.trades`. Dune describes this as trade-level data that can have one or many trades per transaction. Its schema includes the transaction and instruction indices used for row matching, but does not expose the Raydium instruction variant. The RPC parser therefore reports both known swap variants and unknown CPMM discriminators separately; do not silently merge unknown instructions into the swap count.

## Source and reproducibility

The official public cluster endpoint is `https://api.mainnet.solana.com`. The comparison first requests finalized slot inventory with `getBlocks`, then requests full block transaction data using `getBlock` (`encoding=json`, `transactionDetails=full`, `rewards=false`, `maxSupportedTransactionVersion=1`). Solana's RPC JSON structure includes the full transaction and metadata fields needed to resolve address lookup tables and CPI instructions.

Runner: `compare_public_rpc.py`. It is independent of the Old Faithful CAR reader and local CPMM instruction decoder. Every response body is compressed, SHA-256 recorded, and linked to per-slot records in `checkpoint.jsonl`. A rerun with the same scope resumes only from response batches whose body checksum verifies. Shared public RPC is best-effort and rate limited; throttling is recorded and retried.

Run from PowerShell:

```powershell
wsl -d SolMEVBuilder -u root -- apptainer exec --cleanenv `
  --bind /mnt/e/BlockChain/NCKH_BlockChain/research/solana:/work/solana `
  /mnt/e/BlockChain/NCKH_BlockChain/research/solana/environment/build/solmev.sif `
  /opt/venv/bin/python /work/solana/pipeline/validation/compare_public_rpc.py `
  --local-slots /work/solana/data/derived/epoch=1064/slot_range=459648000-459649999/run=20261112T213943766014Z/slots.parquet `
  --local-swaps /work/solana/data/derived/epoch=1064/slot_range=459648000-459649999/run=20261112T213943766014Z/swaps.parquet `
  --output-dir /work/solana/data/derived/epoch=1064/slot_range=459648000-459649999/run=20261112T213943766014Z/public_rpc `
  --start-slot 459648000 --end-slot-exclusive 459650000 `
  --workers 1 --interval-seconds 10 --timeout-seconds 90 --retries 6 `
  --rpc-url https://api.mainnet.solana.com `
  --rpc-url https://api.mainnet-beta.solana.com
```

After a complete run, create the source-count table and verify the response-body hashes:

```powershell
wsl -d SolMEVBuilder -u root -- apptainer exec --cleanenv `
  --bind /mnt/e/BlockChain/NCKH_BlockChain/research/solana:/work/solana `
  /mnt/e/BlockChain/NCKH_BlockChain/research/solana/environment/build/solmev.sif `
  /opt/venv/bin/python /work/solana/pipeline/validation/finalize_public_rpc.py `
  --output-dir /work/solana/data/derived/epoch=1064/slot_range=459648000-459649999/run=20261112T213943766014Z/public_rpc `
  --local-slots /work/solana/data/derived/epoch=1064/slot_range=459648000-459649999/run=20261112T213943766014Z/slots.parquet `
  --local-swaps /work/solana/data/derived/epoch=1064/slot_range=459648000-459649999/run=20261112T213943766014Z/swaps.parquet `
  --comparator /work/solana/pipeline/validation/compare_public_rpc.py
```

This writes `source_comparison.csv`, `comparison_summary.json` and `sha256_manifest.json`. The summary reports the like-for-like base-input discrepancy separately from the raw RPC total that also includes base-output swaps, and explicitly leaves the Dune-specific `<1%` value unmeasured.

## Findings

### Preflight evidence

- The official public RPC returned 1,988 finalized block slots in the 2,000-slot interval. The local pilot has 1,988 present blocks and 12 skipped slots; the two inventories match exactly (no missing or extra block slots).
- A four-slot full-block probe (slots `[459649996, 459650000)`) matched transaction counts and block times on all four blocks. It contained one successful `swap_base_input` and one successful `swap_base_output`. The input instruction matched the local row key and all eight checked fields (pool, token accounts, vaults, mints, and raw input argument). This probe is only a parser smoke sample, not the full-window result.
- Alternative-source screening: PublicNode's no-key endpoint was rejected because its historical ledger floor was later than the pilot. SolanaFM's free API exposes block summaries but its documented block responses contain no transaction or instruction arrays. Solarchive's available Parquet coverage did not extend to this 2026-10 pilot and its published transaction export does not provide the raw inner-instruction trace needed here. Pipe documents long-term history downloads as key-gated. The official public RPC is the only verified no-key source used here that returned full transactions and instruction metadata for this interval.

### Full-window scan

The full scan completed on 2026-11-13. The authoritative machine-readable result is `comparison.json`; the summary table is `source_comparison.csv` and the file/body checksums are in `sha256_manifest.json`.

| Measurement | Old Faithful local decoder | Solana Labs public RPC | Result |
|---|---:|---:|---|
| Successful `swap_base_input` instructions | 1,319 | 1,323 | Absolute difference 4; 0.302343% of RPC count |
| Successful `swap_base_output` instructions | Not included in local decoder count | 25 | Reported separately, not mixed into the like-for-like row |
| All recognized successful CPMM swap instructions | Not a comparable local total | 1,348 | 1,323 input + 25 output |
| Failed recognized swap instructions | Not included in successful count | 402 | Reported separately |

Coverage and row-level checks:

- The interval contains 2,000 requested slots: 1,988 finalized blocks and 12 skipped slots. RPC and local inventories match exactly; 1,988/1,988 blocks were fetched, with 0 unresolved slots.
- Transaction counts, block times, and transaction metadata matched for all fetched blocks: 0 mismatches and 0 transactions missing metadata.
- The local set has 1,319 unique keys and no duplicates. All 1,319 local keys appear in RPC; RPC has four additional keys. All eight checked fields match on the 1,319 shared rows; there are 0 local-only keys and 0 shared-row field mismatches.
- Each of the four RPC-only `swap_base_input` rows is a successful instruction with a 40-byte payload. The local decoder expects exactly 24 bytes and did not include these rows in its transfer-reconciled set. The count difference therefore points to an instruction-payload-version/decoder scope gap; it does not establish that the four rows are false swaps or that Dune would count them.
- RPC returned 25 successful `swap_base_output` instructions; these are outside the local M1-03 count. Four successful base-input rows have extended payloads (`payload_length=40`); the RPC parser flags them as non-expected-length, and the local decoder excludes them under its exact-24-byte rule.
- The current-scope checkpoint resolves all 1,988 slots. All 497 unique response bodies verify against SHA-256, with 0 checksum errors. The response-body total is 2,594,692,580 bytes; slot-inventory SHA-256 is `516255624a3d3d57b4e68b884b8c342c8db764b281f622717b57d20c869deda2`.

The observed raw-RPC/local count difference (0.302343%) is **not** the Dune discrepancy and does not measure the Dune-specific `<1%` target. Dune remains unrun because the account is view-only. The public RPC is independent of the local CAR ingestion/decoder path, but the two configured hostnames are part of the same shared public RPC service, not two independent data providers. The requested fallback deliverable is complete under the user's explicit alternative-source instruction; record M1-04 as complete via raw RPC, not as a Dune comparison. Keep the Dune-specific result unmeasured and create a separate follow-up if an adviser later requires Dune itself.

The report's `rpc_request_retry_count=0` records the final resume invocation only, not all retries over the complete multi-resume acquisition. Earlier invocations encountered rate limiting and truncated HTTP responses; all affected slots were later fetched successfully. A cumulative retry total was not persisted, so treat that field as per-final-invocation only.

## Interpretation limits

- Public Solana RPC is a free shared endpoint with documented rate/traffic limits and no production SLA. Request responses are independently reproducible while the endpoint still serves this historical range; preserved, checksummed responses make this particular acquisition auditable.
- The RPC source is raw chain data, not an independent curated DEX indexer. It verifies recognized instruction-level swaps, not Dune's model logic.
- This comparison checks raw instruction arguments and account identities. It does not independently calculate token transfer outputs, price trades in USD, or verify Dune pricing.
- The Dune model may change. Record the Dune catalog/schema observation date if a future UI export is compared.

## Source links

- [Solana public clusters and RPC endpoints](https://solana.com/docs/references/clusters)
- [Solana `getBlocks`](https://solana.com/docs/rpc/http/getblocks)
- [Solana RPC JSON structures](https://solana.com/docs/rpc/json-structures)
- [Dune `dex_solana.trades` data catalog](https://dune.com/data/dex_solana.trades)
- [Raydium CPMM instruction reference](https://github.com/raydium-io/raydium-docs-v1/blob/main/products/cpmm/instructions.mdx)
- [Raydium CPMM instruction modules](https://github.com/raydium-io/raydium-cp-swap/blob/master/programs/cp-swap/src/instructions/mod.rs)
- [SolanaFM specific-block API](https://docs.solana.fm/reference/get_block)
- [Pipe Solana endpoint access and free-tier limits](https://pipe.network/dashboard/docs/solana)

