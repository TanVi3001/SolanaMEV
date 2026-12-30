# RQ2 analysis plan (fixed before the confirmatory sample is collected)

Date: 2026-12-13. This file and its SHA-256 (in `ANALYSIS_PLAN.sha256`) are recorded before any confirmatory cluster is
fetched. Changes after that date go to `DEVIATIONS.md` with the date and the reason; this file is not edited.

## Question

Does a leader that runs BAM in an epoch host fewer sandwiches in its slots than it would without BAM?

## Data already seen (exploratory only)

- 546 Tier B clusters of the 12/2026 plan (seed 20261127) and 50 clusters of the extension test (seed 20261213).
- From these we took only design inputs: the case rate after epoch 964 (8 case turns in 2,124 turns), the concentration
  of cases in few leaders, the BAM adoption timing, and the fetch cost (222 s per cluster).
- Estimates on these data are reported as exploratory. They are not pooled into the primary analysis.

## Confirmatory sample

- **Frame:** all 64-slot blocks, aligned to the epoch start, in epochs 940 to 1084 whose Old Faithful archive is available.
  Blocks used by either exploratory plan are excluded.
- **Strata:**
  - pre: epochs 940 to 963, 2,000 clusters;
  - post: epochs 964 to 1084, 8,000 clusters.
- **Allocation:** clusters are spread equally across the epochs of each stratum. The remainder goes to epochs drawn at random.
  Within an epoch, blocks are drawn uniformly without replacement.
- **Seed and records:** the seed is 20261214. The inclusion probability of each cluster is recorded in the plan.
- **QC:** a cluster that fails the fetch QC after three attempts is dropped. The number dropped is reported by stratum.

## Variables

- **Unit:** a leader turn, made of 4 slots (`slot // 4`). Only slots inside the cluster interior count, i.e. slots
  `[start+8, end-9]`, the same trim as RQ1.
- **Leader:** the public key of the `Fee` reward in the turn's blocks, captured during the fetch. A turn is dropped if its
  blocks name different leaders, or if no block has a fee reward.
- **Treatment D:** the ValidatorHistory BAM flag for the leader identity and epoch, taken from one snapshot after the fetch.
  - `connected` gives D = 1 and `not_connected` gives D = 0.
  - Before the first epoch in which any leader is connected, every turn has D = 0. On current data that epoch is 964; it
    will be recomputed from the snapshot.
  - Unknown status is dropped. Its share is reported.
- **Outcome Y:** the number of cases of the frozen strict rule (`m3_09`, class `same_slot_adjacent`) whose entry slot lies
  in the turn.
- **Exposure:** the number of swap events (extractor 2.1.0) in the interior slots of the turn. Turns with no swap are dropped.

## Primary analysis

- **Model:** Poisson regression of Y with leader and epoch fixed effects and offset log(exposure).
- **Estimand:** exp(beta) - 1, the relative change in the case rate when the same leader runs BAM, net of the common epoch shocks.
- **Inference:** 95% Wald interval and two-sided p-value from the leader-clustered sandwich variance.
- **Robustness of the inference:** percentile interval from 999 bootstrap draws of leaders.
- **Weights:** none. Sampling depends only on epoch, which is a fixed effect.

## Secondary analyses

1. **Cohort comparison** in the style of Callaway and Sant'Anna: each adoption cohort against never-connected leaders, with
   the last sampled pre-adoption epoch as the base, aggregated by swaps. The event-time profile is also reported.
2. **Pre-trend test:** the primary model is extended with lead indicators for adopters, for 1–6, 7–12, 13–18 and 19–24
   epochs before adoption. The four leads get a joint Wald test.
3. **Placebo:** adoption epochs are permuted among adopters (999 draws). The primary estimate is compared with the
   permutation distribution.
4. **Sensitivity:**
   (a) unknown BAM status is set to 0;
   (b) the outcome is all strict tiers;
   (c) the exploratory and confirmatory data are pooled;
   (d) the leader fixed effects are dropped and only epoch effects are kept. This last model is descriptive only.

## Decision rules (fixed now)

- **Effect:** the 95% interval excludes 0 and the pre-trend test gives p ≥ 0.10. We report an effect of BAM in the
  direction of the sign.
- **Bound:** the interval includes 0. We report the lower limit as a bound, in the form "BAM did not reduce the rate by more
  than X% (95%)". We do not claim the absence of an effect.
- **Descriptive only:** the pre-trend test gives p < 0.10. The primary estimate is reported as an association, not as a
  causal effect. This holds whatever its interval.
- **Placebo check:** if the placebo puts the primary estimate inside its central 95%, this is stated next to the estimate.

## Power (from the exploratory inputs)

Simulation in `causal/rq2_power_sim.py`:
- Assumptions: parallel trends, leader propensity drawn from a Gamma distribution with shape 0.1 or 0.3, and case bursts.
- With 5,000 + 1,500 clusters, power is about 0.6 for a 50% reduction.
- 8,000 + 2,000 clusters is the largest sample that fits the compute budget of about 3.5 days.
- A reduction of 40% or less will probably not be detected. In that case the bound rule above applies.

## Known limits, stated now

- BAM adoption is chosen by the validator. The fixed-effect design removes stable differences between leaders, not
  time-varying ones.
- The BAM status comes from today's ValidatorHistory snapshot and the identity stored today. A validator that changed
  identity is missed.
- Network changes in the period, including Alpenglow, are absorbed by the epoch effects only if they hit all leaders alike.

## Freeze sequence

1. This plan and its hash.
2. The sampling plan file and its hash.
3. Fetch.
4. Analysis code tested on exploratory data only, then its hash recorded in `CODE.sha256`.
5. Panel built on confirmatory data.
6. One run of the primary and secondary analyses.
