# RQ2, BAM: secondary outcomes on the 10,000-cluster sample

Written 2026-12-15, before any outcome of that sample was read by us. An addition: the pre-registered primary analysis (`rq2-prereg-20261213`) does not
change, is run first and once, and is reported first. Tried before on the exploratory clusters (`rq2_bam_secondary_pilot.json`): no outcome differed from zero there.

- Why: strict-rule cases are rare after epoch 964, so the primary test can miss even large effects. These outcomes do not need the rule.
- Outcomes per leader turn: mean log10 fee and failed share of DEX transactions; share of Pump.fun launches bought by an outsider in the launch slot.
- Tips: 20,000 successful transactions, the smallest sha256("bamtip-20261215:" + signature) among turns with known leader and BAM status. Outcome: share in a Jito
  bundle, same model, each transaction with weight 1. BAM blocks may land bundles by another path, so this one is descriptive.
- Code: `turn_fee_extract.py`, `boundary_fee_launch_extract.py`, `rq2_bam_secondary.py` (hashes in `BAM_SECONDARY_FROZEN.sha256`). Epochs from 940; 999 placebo draws.
- Model: weighted least squares with leader and epoch effects, leader-clustered interval. Holm adjustment over the first three outcomes.
- Claim an effect only if the adjusted p < 0.05, the estimate lies outside the central 95% of the placebo draws, and the joint test of the two leads has p >= 0.10.
  Otherwise report the interval as a bound. The word causal is not used if the lead test fails.
- BAM status, leader map and dropped turns as in the primary plan.
