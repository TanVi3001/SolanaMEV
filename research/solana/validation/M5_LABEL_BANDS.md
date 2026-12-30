# Which epoch bands may supply M5 labels (fixed 2026-12-14, before the confirmatory events are read)

Scope: M5 (attacker-wallet recognition) only. This does not touch the RQ2 pre-registration: RQ2 uses the strict rule
as frozen in `rq2-prereg-20261213` regardless of this check, and nothing here reads BAM status.

Reason: the strict rule beat both chance controls on the 12/2026 Tier B sample (cases mostly in early epochs) and
failed on Tier A (epochs 1019-1064), where many matches were busy-pool coincidences. The confirmatory sample covers
epochs 940-1084, so its cases cannot be used as M5 labels without the same check.

Check: `validation/strict_controls_by_epoch.py`, which calls the frozen `evaluate_strict_rule.one()` unchanged
(label control and order control, same seeds) and groups counts by epoch band, dev and holdout together.

Bands: 0-779, 780-919, 920-939, 940-963, 964-999, 1000-1039, 1040-1084.
Repetitions: 5 per control.
Criterion: a band passes if its main-class (`same_slot_adjacent`) count is at least 10 and more than 5 times the
larger of the two control means (the factor of the frozen rule).

Use: M5 v2.1 takes windows and labels only from clusters in passing bands, from every event set checked
(the 546 exploratory clusters and the confirmatory clusters). Clusters in failing bands are left out entirely,
not relabelled. The rule, bands and criterion are not changed after the result is seen; if a band fails, the
paper states it and reports M5 on the passing bands.
