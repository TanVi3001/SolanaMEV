# Early extension sample: 2,000 clusters, epochs 741-919

Written 2026-12-15, before any of these clusters was fetched. Used for RQ1 (counts and rates), RQ3 (replay) and M5
(attacker wallets). It does not enter the RQ2 pre-registered analysis, which covers epochs 940-1084.

## Why this range, and what was already seen
The 546 exploratory Tier B clusters gave 323 main-class cases. The strict rule beat both chance controls in bands 0-779
(244 cases, order-control mean 19.0) and 780-919 (65, 11.2) and in no later band. The range was chosen because of that
result, so the new sample is a test of it and its controls are reported first on the new clusters alone.
In the exploratory clusters the cases were concentrated: most before epoch 780, and one or two wallets per epoch in several
later epochs. Only 23 of the 179 epochs were sampled.

## Sample
- `pipeline/configs/early-20261215/early-source-windows.json`, built by `jobs/build_early_plan.py`, seed 20261215.
- 64-slot blocks, 11 per epoch in all 179 epochs, 12 in 31 epochs drawn at random. Uniform without replacement in epoch.
- Blocks of the three earlier Tier B and RQ2 plans are excluded. Allocation is equal; it is not tuned to the case counts above.
- Expected size, from exploratory rates: about 1,800 main-class cases. This is rough; cases cluster by wallet and epoch.

## Data quality
- Before fetch: `jobs/check_early_archive.py` found the CAR and all five indexes for 179/179 epochs and 127,763 listed blocks in
  128,000 sampled slots, at least 55 of 64 in every cluster.
- After fetch: `jobs/early/check_early_fetch.py` compares every cluster with the archive block list and checks hashes, row counts,
  duplicate signatures and leaders. The post job stops if any cluster fails.
- Units are fetched in a fixed random order. No cluster is replaced by another one. If clusters are still missing after the round
  limit, they are investigated; the analysis starts with at most 10 missing (0.5%), listed in the paper's appendix.
- A smoke test fetches 3 units into a separate directory. Only completeness is read from it, and it is not used in the analysis.

## Analysis, fixed now
1. Rule `m3-09-strict-v1.0.0`, class `same_slot_adjacent`, both chance controls, 5 repetitions. No change to rule or thresholds.
2. Bands and criterion as in `M5_LABEL_BANDS.md`: 0-779 and 780-919; at least 10 cases and more than 5 times the larger control mean.
   Sub-bands 741-759, 760-779, 780-819, 820-859, 860-919 are descriptive only.
3. Reported on the new clusters alone first, then pooled with the exploratory clusters of passing bands. The two parts are always labelled.
4. Rates per 10^4 swaps with intervals from resampling clusters within epoch; also the share of the largest wallet, the number of wallets,
   and the rate without the largest wallet.
5. Jito check on every main-class case. Replay (RQ3) with the current code and settings, intervals by resampling wallets.
6. M5 with the v2.1 builder on passing bands only.
7. A band that fails is reported as failing and its cases are not used for RQ3 or M5.
