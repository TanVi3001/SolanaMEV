# Solana DEX and launch-program registry

This registry is the M1-02 handoff for mainnet-beta. It separates pool venues, launch curves, and routers because they have different instruction and account models. A router label alone does not prove one pool or one hop.

## Files

- `registry.json` — program IDs, protocol role, swap model, source links, explorer links, decoding rule, and current decoder status.
- `verify_programs.py` — standard-library script that checks every listed ID through `getMultipleAccounts` at finalized commitment.
- `evidence/mainnet-program-verification.json` — most recent live RPC verification snapshot.
- `capture_explorer_accounts.ps1` — reproducible browser-rendered account-page capture for registry IDs.
- `evidence/explorer-ui-2026-11-13/` — UI verification JSON and one screenshot per program account.
- `evidence/sample_manifest.json` — transaction signatures, slots, file hashes, observed CPI programs, and decoder limitations.
- `evidence/transactions/*.json` — full normalized public `getTransaction` JSON-RPC responses retained as reproducible samples.

## Verification result

The IDs were checked against protocol documentation/source and browser-rendered Solana Beach account pages. On 2026-11-13, all 14 requested account URLs loaded an account-details page and showed the upgradeable BPF loader as owner; the full address was visible in 13 pages. For Raydium AMM v4, the explorer displayed the label `Raydium AMM Program` instead of the full address, while the exact registry ID was supplied in the page URL. The saved finalized `getMultipleAccounts` snapshot confirms all 14 registry IDs exist and are executable on mainnet-beta at context slot 468623408. The UI report records screenshots, SHA-256 values, page labels and this one display-name exception. These are point-in-time checks; they do not prove source equivalence, safety, or that a program will remain deployed.

To repeat the UI capture from the repository root, run:

```powershell
./research/solana/programs/capture_explorer_accounts.ps1
```

The script uses an isolated headless Chrome profile and writes the report and screenshots under `research/solana/programs/evidence/explorer-ui-2026-11-13/`.

## Decoder scope

Only Raydium CPMM `swap_base_input` is selected for the initial automated decoder. The implementation is in `../pipeline/decoders.py` and was validated against the retained sample's Anchor discriminator, account mapping, exact input/output transfers, token decimals and transaction fee. The retained sample still documents the manual vault-delta reconciliation. The decoder leaves protocol fee unknown and returns unknown/ambiguous when transfer evidence is incomplete; this does not imply that other Raydium or DEX instructions are supported.

Other venue and launch programs are explicitly outside the initial decoder scope. Captured transaction samples are retained where available, but they are marked unsupported until their own versioned instruction, state, and transfer rules are implemented and reviewed. Raydium AMM Routing and Jupiter are classified as routers, not pool venues. The multi-hop samples show distinct venue program invocations inside one transaction.

## Re-run live ID verification

From the repository root, using Python 3.11+ (standard library only):

```powershell
python research/solana/programs/verify_programs.py `
  --output research/solana/programs/evidence/mainnet-program-verification.json
```

To use a private archive or commercial RPC, set `SOLANA_RPC_URL` locally. The script only stores the RPC hostname in its output, not the URL path, query string, or API key. Do not commit credentials.

## Re-fetch a saved transaction

Use the signature and `slot` from `evidence/sample_manifest.json`:

```powershell
$signature = "KUQtqh58MN6qgyrqg7KazW1qkBjozSNhsQ3sw6vpPLSK2ZTL3sLnxSV1zjpNCsxVJ5yYvWz9LrfprZKSSQUHX3C"
$body = @{
  jsonrpc = "2.0"
  id = 1
  method = "getTransaction"
  params = @($signature, @{
    commitment = "finalized"
    encoding = "jsonParsed"
    maxSupportedTransactionVersion = 1
  })
} | ConvertTo-Json -Depth 8
Invoke-RestMethod -Method Post -Uri "https://api.mainnet-beta.solana.com" `
  -ContentType "application/json" -Body $body
```

Public RPC retention, rate limits, and transaction-version support can change. The saved JSON responses and SHA-256 values in the manifest preserve the observations made for this task.

## Sample interpretation

The CPMM sample is a Jupiter V6 top-level route with one observed Raydium CPMM venue CPI. A separate Raydium router sample executes both CPMM and CLMM; the Meteora DLMM sample invokes both PumpSwap and DLMM. These are transaction-level route observations, not evidence that every route is single-hop or that a whole transaction has only one swap.

The remaining unknowns are decoder implementation, historical pool state for arbitrary slots, instruction-version drift, and full per-hop accounting for multi-program transactions. These belong to the later decoder and data-pipeline tasks.
