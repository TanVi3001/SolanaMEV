# RQ2, slot time and Alpenglow: fees and launches on the 10,000-cluster sample

Written 2026-12-15. No fee or launch outcome of that sample has been read. Run only after the single BAM analysis is done
(`rq2-prereg-20261213`); this plan does not change that one. The Tier A results in `rq2_boundary_tierA.json` were already seen.

- Data: confirmatory clusters, epochs 964-1084, extracted with `boundary_fee_launch_extract.py`.
- Outcomes, fees: mean log10 fee, priority share, failed share of DEX transactions. Launches: any outsider buy in the launch slot,
  any outsider buy within 1 s. Launches need 1 s of slots left in the cluster. Jito tips are not in the tables.
- Model: cluster means weighted by transactions (fees) or launches; number of completed 50 ms steps (epochs 1020, 1024, 1037, 1053),
  Alpenglow indicator (1064), linear and quadratic epoch trend, hour-of-day and weekday effects. Errors clustered by epoch.
- Reported: change per 50 ms step and change at Alpenglow, 95% intervals, Holm adjustment over the five outcomes.
- Placebo: the same step pattern shifted to every start that keeps it before epoch 1020. If the real estimate lies inside the
  central 95% of the placebo estimates it is reported as not distinguishable from drift, whatever its interval.
- Sandwich counts are not an outcome here: the strict rule does not separate attacks from chance in these epochs.
