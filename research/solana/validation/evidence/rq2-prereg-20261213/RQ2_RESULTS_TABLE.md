# RQ2 locked numbers (10,000-cluster confirmatory sample)

Generated 2026-12-17 from the result files below; numbers copied by script, not by hand. No paper text.

| Source | Job | sha256 (first 12) |
|---|---|---|
| confirm_run_450151/rq2_confirm_result.json | 450151 | 2bb10c8ebb87 |
| bam_secondary_run_452502/rq2_bam_secondary_rq2c.json | 452502 | 6d98bd2ddcc8 |
| slot_time_run_451469/rq2_slot_time_rq2c.json | 451469 | c3c3477bcdd5 |

## Table 1. BAM and strict-rule sandwich rate (pre-registered primary, run once)

Sample: 103,066 leader turns, 851 leaders, 645 cases, 43,969,894 swaps; first BAM epoch 964. BAM 29,748 turns / 203 cases; not BAM 73,318 turns / 442 cases. Dropped: BAM status unknown 16,726, no or conflicting leader 179, no swaps 29.

| Analysis | Rate ratio - 1 | 95% interval | p | Rows / leaders / cases |
|---|---|---|---|---|
| Primary | -8.5% | [-36.1%, +31.0%] | 0.626 | 75,608 / 216 / 645 |
| Primary, leader bootstrap (999) | | [-39.0%, +27.2%] | | |
| Sensitivity: unknown status as not BAM | -8.8% | [-35.0%, +28.1%] | 0.596 | 90,949 / 239 / 756 |
| Sensitivity: all strict tiers | +5.3% | [+1.3%, +9.4%] | 0.009 | 103,031 / 833 / 135,594 |
| Sensitivity: pooled with exploratory | -12.4% | [-35.1%, +18.1%] | 0.385 | 82,010 / 295 / 1,001 |

Pre-trend: Wald 2.03, df 4, p 0.730. Placebo (999 draws): central 95% [-42.7%, +1.7%], share as extreme 0.882.
Verdict by plan: bound: BAM did not reduce the rate by more than 36%.

## Table 2. BAM, secondary outcomes (BAM_SECONDARY_PLAN, run once)

p from estimate/se (normal), Holm over the three outcomes, lead p from the Wald statistic (chi-square, 2 df); computed from the job output.

| Outcome | Level | Estimate | 95% interval | Holm p | Placebo central 95% | Outside placebo | Lead p | Turns / leaders | Meets rule |
|---|---|---|---|---|---|---|---|---|---|
| log10_fee | 3.9761 | +0.0051 | [-0.0007, +0.0109] | 0.174 | [-0.0003, +0.0049] | yes | 0.021 | 103,082 / 851 | no |
| failed_share | 0.3900 | -0.0112 | [-0.0192, -0.0033] | 0.017 | [-0.0120, -0.0051] | no | 0.701 | 103,083 / 851 | no |
| launch_s0 | 0.3072 | -0.0025 | [-0.0236, +0.0186] | 0.818 | [-0.0241, -0.0007] | no | 0.248 | 36,972 / 813 | no |

No outcome meets the rule; reported as bounds. Tip outcome: no code, not run.

## Table 3. Slot time and Alpenglow (SLOT_TIME_FEE_LAUNCH_PLAN, script written 2026-12-17 before reading outcomes, run once)

Epochs 964-1084, cluster means, epoch-clustered errors. Step = per completed 50 ms step. Alpenglow placebo is descriptive (not in the plan).

| Outcome | Clusters | Level before 1020 | Step estimate | 95% interval | Holm p | Step placebo 95% | Outside | Alpenglow estimate | 95% interval | Holm p | Alpenglow placebo 95% (descr.) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| log10_fee | 8,000 | 3.9674 | -0.0082 | [-0.0191, +0.0027] | 0.282 | [-0.0094, +0.0153] | no | +0.0138 | [-0.0143, +0.0419] | 0.344 | [-0.0490, +0.0505] |
| priority_share | 8,000 | 0.9024 | -0.0092 | [-0.0144, -0.0040] | 0.003 | [-0.0069, +0.0099] | yes | -0.0081 | [-0.0198, +0.0036] | 0.344 | [-0.0221, +0.0182] |
| failed_share | 8,000 | 0.4125 | -0.0701 | [-0.0893, -0.0509] | <0.001 | [-0.0195, +0.0358] | yes | +0.0493 | [+0.0019, +0.0967] | 0.125 | [-0.0574, +0.0643] |
| launch_s0 | 7,960 | 0.3074 | -0.0181 | [-0.0342, -0.0019] | 0.087 | [-0.0253, +0.0201] | no | -0.0691 | [-0.1054, -0.0329] | 0.001 | [-0.0365, +0.0625] |
| launch_1s | 7,960 | 0.4311 | +0.0117 | [-0.0048, +0.0282] | 0.282 | [-0.0234, +0.0336] | no | -0.0580 | [-0.1017, -0.0144] | 0.039 | [-0.0529, +0.0858] |

Step: priority share and failed share have Holm p < 0.05 and lie outside the placebo range; the other three are not distinguishable from drift.
Alpenglow: launch_s0 and launch_1s have Holm p < 0.05; single date, so descriptive. Coincidence in time, not a causal claim.
