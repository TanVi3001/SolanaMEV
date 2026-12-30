# Jito tips around the slot-time steps and Alpenglow: sample and analysis

Written 2026-12-15, before any tip of this sample was read. Exploratory (Tier A, 39 windows). No BAM status, no RQ2 confirmatory data.

- Blocks: the 5,000-slot blocks of `boundary_fee_launch_analysis.py` (before and after each of the 5 activations, and its 14 placebo pairs).
- Sample: 400 successful transactions per block from the J1 tables (DEX, launchpad), the 400 smallest sha256("tip-20261215:" + signature).
- Tip: Jito bundle API. A transaction in a landed bundle gets landedTipLamports / number of transactions of the bundle; not in a bundle = 0.
- Check on 40 of the 400 per block (next hash order within the sample): full transaction from a public RPC. On-chain tip = SOL received by the
  eight Jito tip accounts in that transaction. This measures what the API misses. If the missing share differs by more than 5 points
  between the two sides of a step, the API outcomes of that step are reported as unreliable.
- Outcomes: (1) share of transactions in a bundle; (2) mean log10(1 + tip per transaction in lamports); (3) tip share of cost = sum tip / (sum tip + sum fee).
- Estimate: as for fees. Mean of the four steps; Alpenglow alone; noise scale = placebo jumps (SD around zero), t interval, Holm over three outcomes.
- Not covered: tips to services other than Jito.
