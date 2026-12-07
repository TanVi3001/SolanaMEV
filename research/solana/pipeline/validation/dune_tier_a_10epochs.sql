-- Tier-A 10-epoch daily swap count query for Dune Analytics (`dex_solana.trades`).
-- Covers all 5 approved SIMD-0525 & Alpenglow epoch pairs (e1019..e1064).
-- Output columns expected by compare_tier_a_dune.py: epoch, block_date, dune_swap_rows, dune_tx_count

WITH tier_a_epochs AS (
    SELECT epoch, start_slot, end_slot FROM (VALUES
        (1019, 440208000, 440640000),
        (1020, 440640000, 441072000),
        (1023, 441936000, 442368000),
        (1024, 442368000, 442800000),
        (1036, 447552000, 447984000),
        (1037, 447984000, 448416000),
        (1052, 454464000, 454896000),
        (1053, 454896000, 455328000),
        (1063, 459216000, 459648000),
        (1064, 459648000, 460080000)
    ) AS t(epoch, start_slot, end_slot)
)
SELECT
    e.epoch,
    DATE_TRUNC('day', t.block_time) AS block_date,
    COUNT(*) AS dune_swap_rows,
    COUNT(DISTINCT t.tx_id) AS dune_tx_count
FROM dex_solana.trades t
JOIN tier_a_epochs e
  ON t.block_slot >= e.start_slot
 AND t.block_slot < e.end_slot
WHERE t.block_month >= DATE '2026-07-01'
  AND t.block_month <  DATE '2026-12-01'
GROUP BY 1, 2
ORDER BY 1, 2;
