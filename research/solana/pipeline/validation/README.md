# M1-04 Dune comparison

This directory contains the reproducible query and row-key comparison for the epoch-1064 Solana pilot.

## Locked scope

- Solana mainnet, Old Faithful epoch 1064.
- Slots `[459648000, 459650000)`; this is the exact 2,000-slot M1-03 window.
- Raydium CPMM program `CPMMoo8L3F4NbTegBCKVNunggL7H1ZpdTHKxQB5qKP1C` only.
- Local rows are successful `swap_base_input` instructions whose input/output transfers were reconciled by the decoder.
- Row-level join key: `(signature / tx_id, outer_instruction_index, inner_instruction_index)`.

The Dune query selects the public `dex_solana.trades` curated table. That table exposes slot, transaction signature, program ID, instruction indices, token mints/amounts, vaults and project metadata. It does not expose the Raydium instruction variant, so a CPMM-program count can include scope beyond local `swap_base_input`. For exact-key matches, the comparator also reconciles sold/bought mint, vault and raw amount fields against local input/output evidence. Report missing fields as unverified and differences as mismatches; do not call raw count disagreement a decoder error until rows are classified.

## Prepare the query

Run the preflight using the prepared Apptainer image:

```powershell
wsl -d SolMEVBuilder -u root -- apptainer exec --cleanenv `
  --bind /mnt/e/BlockChain/NCKH_BlockChain/research/solana:/work/solana `
  /mnt/e/BlockChain/NCKH_BlockChain/research/solana/environment/build/solmev.sif `
  /opt/venv/bin/python /work/solana/pipeline/validation/compare_dune.py `
  --swaps /work/solana/data/derived/epoch=1064/slot_range=459648000-459649999/run=20261112T213943766014Z/swaps.parquet `
  --slots /work/solana/data/derived/epoch=1064/slot_range=459648000-459649999/run=20261112T213943766014Z/slots.parquet `
  --output-dir /work/solana/data/derived/epoch=1064/slot_range=459648000-459649999/run=20261112T213943766014Z/dune
```

The preflight reports UTC block-month bounds `2026-10-01` to `2026-11-01`; these are already fixed in `m1_04_dune.sql`.

There are two execution paths:

1. **Dune UI:** run `m1_04_dune.sql`, export the result as CSV, and record the query ID, execution ID and UTC execution time.
2. **Dune API:** run the included script interactively in a WSL terminal. It uses an exported `DUNE_API_KEY` if present; otherwise it prompts with hidden input and keeps the key in process memory only:

```bash
apptainer exec --cleanenv \
  --bind /mnt/e/BlockChain/NCKH_BlockChain/research/solana:/work/solana \
  /mnt/e/BlockChain/NCKH_BlockChain/research/solana/environment/build/solmev.sif \
  /opt/venv/bin/python /work/solana/pipeline/validation/run_dune_query.py \
  --sql /work/solana/pipeline/validation/m1_04_dune.sql \
  --output-dir /work/solana/data/derived/epoch=1064/slot_range=459648000-459649999/run=20261112T213943766014Z/dune
```

The API runner defaults to the `small` performance tier and writes `dune_execution.json` plus `dune_trades.csv`. Dune API queries consume account credits; the runner submits only this locked query and records the execution ID and result checksum. Do not paste the key into chat or commit it.

The current WSL default-user and root login shells do not have `DUNE_API_KEY` set. In an interactive WSL terminal, enter it with hidden input and source the wrapper in that same shell; it forwards the key through `APPTAINERENV_DUNE_API_KEY` into the clean SIF without echoing or placing the key in process arguments:

```bash
read -rsp 'Dune API key: ' DUNE_API_KEY; printf '\n'
export DUNE_API_KEY
source /mnt/e/BlockChain/NCKH_BlockChain/research/solana/pipeline/validation/run_dune_pilot_wsl.sh
```

Do this only in the local WSL terminal. Do not put the key in chat, a command argument, a tracked file, or a shell startup file. Alternatively, execute the SQL in Dune UI and place the exported CSV in the run's `dune/` directory.

## Compare after export

Run the same command with `--dune-csv /work/solana/.../dune/dune_trades.csv` and the Dune metadata flags. The script writes `comparison.json` and `mismatches.csv`. It reports the row-count discrepancy against Dune's exported trade rows, unique-key overlap, and duplicate keys. The `<1%` value is a target from the task, not an acceptance override; report the measured value even if it misses.

## Current execution state

The Dune query itself remains unrun: a 2026-11-13 re-check found the key absent from Windows process/user environments and both default-user and root WSL login shells. The wrapper stopped before sending an API request, so no query credit was consumed. Do not report a Dune count or Dune-specific discrepancy.

The M1-04 deliverable is complete through the user-authorized public-RPC fallback documented below and in `m1_04_public_rpc.md`. That completion is for the raw-chain comparison over the exact pilot scope; it does not claim a Dune result. Use the hidden-input setup above or a Dune UI export only if a Dune-specific follow-up is required.

## Independent raw-RPC fallback

Because the Dune account is currently view-only, a separate runner acquires finalized raw blocks from Solana's public mainnet RPC, independently parses the Raydium CPMM swap variants, and compares successful exact-input instruction keys and selected fields to the local pilot. It uses the same `[459648000, 459650000)` window and CPMM program ID, with per-batch response caching and SHA-256 checkpoints. After acquisition, `finalize_public_rpc.py` writes a comparison table and verifies response hashes into a manifest. The methodology, source review, exact commands, and interpretation limits are in [m1_04_public_rpc.md](m1_04_public_rpc.md). This can validate instruction-level counts against public raw-chain data; it cannot claim the Dune-specific curated-table discrepancy or USD fields without a Dune result.
