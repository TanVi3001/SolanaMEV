-- M1-04: comparable Raydium CPMM trade rows for Old Faithful epoch-1064 pilot.
-- The UTC month bounds were derived from the local slots.parquet preflight.
-- Keep the slot bounds and program ID fixed for this comparison.
-- Dune table: dex_solana.trades (public Spellbook-curated Solana DEX data).

SELECT
    block_slot,
    block_time,
    project,
    version,
    version_name,
    trade_source,
    project_program_id,
    project_main_id,
    tx_id,
    tx_index,
    outer_instruction_index,
    inner_instruction_index,
    token_sold_mint_address,
    token_bought_mint_address,
    token_sold_amount_raw,
    token_bought_amount_raw,
    token_sold_vault,
    token_bought_vault,
    amount_usd
FROM dex_solana.trades
WHERE block_month >= DATE '2026-10-01'
  AND block_month <  DATE '2026-11-01'
  AND block_slot >= 459648000
  AND block_slot <  459650000
  AND project_program_id = 'CPMMoo8L3F4NbTegBCKVNunggL7H1ZpdTHKxQB5qKP1C'
ORDER BY block_slot, tx_index, outer_instruction_index, inner_instruction_index;
