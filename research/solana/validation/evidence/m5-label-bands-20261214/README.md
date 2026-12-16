# Strict-rule chance controls by epoch band (2026-12-14)

Spec fixed before the confirmatory events are read: `validation/M5_LABEL_BANDS.md` (hash in `M5_LABEL_BANDS.sha256`).
Code: `validation/strict_controls_by_epoch.py` (calls the frozen `evaluate_strict_rule.one()`), 5 repetitions per control.

## Exploratory 546 Tier B clusters (`exploratory_546/bands.json`)

| band | clusters | swaps | main-class cases | label control | order control | pass |
|---|---|---|---|---|---|---|
| 0-779 | 83 | 542,051 | 244 | 15.4 | 19.0 | yes (12.8x) |
| 780-919 | 231 | 1,426,145 | 65 | 4.8 | 11.2 | yes (5.8x) |
| 920-939 | 28 | 166,955 | 1 | 0.0 | 0.4 | no |
| 940-963 | 27 | 182,984 | 3 | 0.0 | 2.0 | no |
| 964-999 | 41 | 291,778 | 2 | 0.8 | 1.6 | no |
| 1000-1039 | 68 | 520,789 | 6 | 1.0 | 4.4 | no |
| 1040-1084 | 68 | 317,965 | 2 | 0.0 | 2.8 | no |

Reading. The rule's pass on Tier B comes from epochs before 920 (309 of 323 cases). From epoch 920 on, the count is
close to what the order control produces: over 940-1084, 13 cases against an order-control mean of 10.8. On this
sample, late-epoch cases cannot be told apart from busy-pool coincidences, which agrees with the Tier A failure.

Consequences.
- M5: the existing results (m5-v2-20261214) rest almost entirely on passing bands. The confirmatory clusters will be
  checked the same way by `jobs/m5v21_after_rq2c.sbatch`; if no band passes, M5 stays on the 546 clusters.
- RQ2 (not changed, pre-registered): its outcome is the main-class count in epochs 940-1084. If the confirmatory
  bands also fail, most counted cases may be coincidences, and the RQ2 estimate must be reported with this check
  next to it. This is a validity statement about the outcome, not a change of the analysis.

## M5 v2.1 pipeline (prepared, not run on confirmatory data)
- `fingerprint/m5v2_build_windows_v21.py`: several event sources, per-source pass bands, one worker per cluster.
  Checked against v1 on 20 clusters: all 68 feature columns and activity bins identical; labels identical except
  "amb" for attackers outside the tested subset (expected with --limit).
- `jobs/m5v21_after_rq2c.sbatch` + `jobs/deploy_m5v21.sh`: deployed to HPC `/datastore/dungtrt/m5v21` (code copy with
  `CODE_COPY.sha256`); smoke-tested on HPC on 6 clusters. Submit by hand after `$B/post_outputs.sha256` exists.
