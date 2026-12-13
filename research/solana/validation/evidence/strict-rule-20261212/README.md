# Strict same-wallet sandwich rule (m3-09-strict-v1.0.0)

Date: 2026-12-12. Data: 546 Tier B ranges, extractor v2.1.0, 3,448,667 pool swaps.

**Design.** Ranges were split by a hash of the range name (278 dev, 268 holdout). Thresholds were chosen on dev; the
rule and the pass criterion (observed > 5x each chance control) were then frozen and the holdout was opened once.
Note: the older M3-02 audit, which motivated the stricter rule, had already used all 546 ranges.

**Rule.** One wallet buys and then sells 95-100 % of the amount bought in the same pool, only plain (single-leg) swaps,
profit left after network fees, at least one swap of another wallet in the entry direction in between. Main class
`same_slot_adjacent`: all in one slot and the first victim at most 5 transactions after the entry.

**Result, main class.** dev 160 (label control 11.9, order control 20.7); holdout 163 (11.9, 20.5): passed.
**Outside check.** Jito bundle data, not used by the rule: entry, victim and exit share one bundle in 194 of 323 cases
(98 dev, 96 holdout), against 0 of 108 in `same_slot_distant`. `no_bundle` is not evidence against a case.

**Other classes.** `same_slot_distant` does not exceed the order control. Cross-slot round trips exceed both controls,
but the victim is not concentrated right after the entry, so fast trading explains them as well as sandwiching does.
They must not be reported as sandwiches.

**Limits.** Jito tips are not subtracted from profit. Different-wallet attacks, routed attacks and bonding-curve trades
are outside the rule, so counts are a lower bound. Cases are concentrated in early epochs (see cases.jsonl). No human
adjudication yet. `dev/`, `holdout/`: cases and summary; `jito_check.json`: bundle lookups.

**Tier A (39 ranges, 20,609,742 swaps, later epochs 1019-1064): the criterion is NOT met.** Main class 237 + 158 = 395
cases against an order control of 122 + 65. Victim gaps are nearly flat (115, 82, 88, 59, 51 for gaps 1-5) and only 48
cases are a plain entry-victim-exit triple, so many of these are busy-pool coincidences. Do not use them as training
labels without further verification. The rule was not retuned after seeing this.

**Rate by epoch, Tier B main class:** epochs < 780: 244 cases in 542,051 swaps; 780-919: 65 in 1,426,145; >= 920: 14 in
1,480,471. Ranges are a stratified sample and the rule misses other attack forms, so this is not a market-wide trend.

**Correction to the rates above.** The swap counts above include the cluster margins, while cases are limited to interior
slots. With interior swaps as the denominator (cases per 100,000 swaps, 95% bootstrap over epochs and ranges):
all 323 / 2,580,305 = 12.5 [5.0, 21.1]; epochs 741-777 60.2 [34.3, 85.6]; 790-916 6.1 [1.5, 13.2]; 925-1072 1.3 [0.4, 2.5].

**Recall proxy.** Of 113 cases found by the length-3 bundle rule, 104 victims are also in the strict classes (main class).

**Published baseline** (`heimbach_structure.json`, all 546 ranges, 20 permutations). Structure rule of arXiv:2609.28115v1:
7,403 round trips against 3,469 (order) and 913 (label). With its profit and density filters and a count floor of 3:
1,247 against 13.8 and 7.1. The published floor is 100 over three years and cannot be applied to this sample; 3 was picked
after seeing floors 1, 2, 3 and 5. The project's older M3-02 rule had no persistence filter and must not be presented as
the method of that paper.

**Targeting** (`victim_targeting.json`). For those persistent wallets, another wallet trades in the entry direction
within 5 transactions after the entry in 71.9% of same-slot round trips (reference 8.0%, difference CI 40.7-76.2 pp).
For spans 1, 2-4 and 5-8 the differences are 3.1, 0.5 and 0.8 pp and all intervals include 0. An attacker that places
trades without seeing the victim would also show no targeting, so this does not prove that cross-slot cases are harmless.

**Old human labels.** 92 of 101 flagged candidates were labelled positive from order, direction, ratio and profit.
68 of the 92 are different-wallet (H3) cases. These labels confirm the form of a case, not that it is an attack.

**Power for BAM** (`validation/power_bam_strict.py`). In the 30 sampled epochs from 832 on, the main class has 53 cases; 39 of
them are in slots of leaders whose BAM status is unknown, so 14 are usable (10 under BAM, 4 not). If the planned 4,648
clusters were collected at the same rate, about 120 usable cases are expected. Pooled comparison, 80% power, 5% level:
detectable change is a fall of at least 40% or a rise of at least 67% if counts are Poisson, and a fall of at least 59% or
a rise of at least 143% with an assumed threefold overdispersion. Leader fixed effects would lower power further.

## Leader matching, power and replay (added later the same day)
**BAM status.** The earlier BAM table listed only vote accounts active at its snapshot. `pipeline/bam_status_for_leaders.py`
starts from all ValidatorHistory accounts and matches 727 of 843 sampled leaders (515 before); all 156,313 shared rows agree.
Usable strict cases in the BAM period rise from 14 to 51 of 53. The match uses the node identity stored now.
**This supersedes the power paragraph above** (`validation/power_bam_strict_v2.py`): 38 of the 53 cases fall in three leader
turns, so cases are not independent (sum n^2 / sum n = 11.1). Turns with at least one case: 7 of 1,906 under BAM, 6 of 2,101
not under BAM (raw counts, not an effect estimate). At 4,648 clusters, 80% power and 5% level, the share of turns with a case
could show a fall of at least 41% or a rise of at least 70%; with case counts, a fall of at least 59% or a rise of at least
145%. Within-turn clustering only; repeated attacks by one wallet across turns would lower power further.
**Replay.** `replay/m6_reconstruct_strict.py` rebuilds 291 of 323 cases (AMM v4 196/203, PumpSwap 72/80, DAMM v2 18/29, CPMM
5/5, LaunchLab 0/6); the rest have an implied fee outside 0-10%. Held-out swaps are predicted within 0.1% in all 291.
In the 282 SOL cases (116 attackers) victims lose 75.6 SOL and attackers gain 32.5 SOL; the largest case is 26.8% of the loss.
R1 with unchanged transactions lowers the loss by 89.6% (95% interval over attackers 84.7-94.9%). This has no adaptive
attacker and no slippage limits, so it is not the expected effect of deploying R1. Only 34 of these cases are in the BAM period.

## Human labels, version 1 (sample drawn, not labelled yet)
`validation/sample_label_cases.py` draws 150 real cases from the held-out ranges (strict same-slot 50 of 163; same-slot with a
late victim 25 of 46; same wallet over 1-8 slots 25 of 2,270; same wallet failing another condition 25 of 38,719; different
wallets 25 of 50,057), at most three per first-leg wallet and stratum, plus 10 practice cases from the development ranges.
`validation/build_label_workbooks.py` writes two workbooks in different order without the stratum; the key stays in
`data/derived/label_v1/`. Results must be reported by stratum, since an overall rate reflects the sampling design.
No unflagged swaps are included, so this set cannot measure recall.

## Human labels, version 2 (sample drawn, not labelled yet)
Two returned version 1 files look tool-generated (templated notes; one 150-case file was saved 51 minutes after its pilot).
They are kept as drafts. Their agreement (109 of 150, kappa 0.53) must not be reported as agreement between two people.
`sample_label_cases.py` with the version 1 cases as fourth argument draws 60 new held-out cases (strict same-slot 20; the other
four strata 10 each) and 5 practice cases. No leg or victim appears anywhere in version 1; 4 cases share background rows only.
At most one case per first-leg wallet and stratum, but wallets may also occur in version 1.
`build_label_workbooks_v2.py` fixes reference values for questions 2-4 and the mapping from answers to label. These values were
chosen after reading the version 1 drafts and make the task partly mechanical, so agreement here measures how consistently the
rubric is applied, not whether the rubric is right. With 60 cases the kappa interval will be wide. Report by stratum.
Rubric 2.1 (after the practice round, before any main case was labelled): dust is below 0.1% of the entry's tokens (was 1%),
and trades between two orders are counted as table rows, not as differences in block position.

**Person 1 returned (rubric 2.1).** `data/derived/label_v2/returned/`: first submission (`nguoi_1_GiaBao_lan1.xlsx`) and a
revision made after feedback that named 13 cases where question 4 broke the rubric (`..._lan2_sau_gop_y.xlsx`; hashes in
SHA256SUMS.txt). The project lead confirms the labels were made by hand. Agreement with person 2 uses the first submission;
the revision is used as person 1's final labels. A script applying the written thresholds reproduces questions 2-4 of the
revision exactly, so for these questions agreement mainly measures rubric application; question 1 needs Solscan checks.

**Person 2 returned; agreement** (`validation/label_v2_agreement.py`, 60 main cases). Person 1 first submission vs person 2:
label agreement 50/60, kappa 0.71 (bootstrap 0.57-0.85); Q1 0.85, Q2 1.00, Q3 1.00, Q4 0.72. All 10 label disagreements come
from Q4 on far cases, 9 of which person 1 corrected after feedback (final labels: 59/60 agree; N34 differs on Q1). Person 2's
file was also written by openpyxl and one note says wallet histories were read through RPC. Final labels by stratum: strict
same-slot 20/20 SANDWICH; same-slot late victim 8/10; same wallet 1-8 slots 4/10; same wallet failing a condition 0/10;
different wallets 1-2/10. Because Q2-Q4 follow fixed thresholds that partly mirror the rule, these counts show that the
rule's cases meet the rubric, not independent proof that they are attacks.
The project lead confirms that both annotators labelled by hand; they had the rules from the evening of 12 Dec 2026.

## RQ3: replay under R0-R4 (`replay/m6_strict_r0_r4.py`, tests in `replay/test_strict_r0_r4.py`)
282 rebuilt SOL cases, 116 attackers, observed victim loss 75.6 SOL. Inputs: `replay/m6_strict_timing_leaders.py` (HPC) gives
tx_index per swap and the leader of all 26,164 interior Tier B slots. Reduction of victim loss against R0, 95% interval by
attacker (`replay_r0_r4.json`; victims revert below their modelled R0 output, `replay_r0_r4_tol1pct.json` allows 1% more):

| rule | static | adaptive (tolerance 0) | adaptive (tolerance 1%) |
|---|---|---|---|
| R1 random order | 88.7% [82.6, 94.7] | 81.3% [77.6, 83.9] | 80.0% |
| R2 batch 50 ms | 94.2% [91.7, 96.7] | 27.8% [19.3, 34.0] | 17.2% |
| R2 batch 100 ms | 94.5% | 28.9% [20.1, 35.0] | 18.7% |
| R2 batch 200 ms | 94.8% | 29.8% [20.6, 36.6] | 19.2% |
| R2 batch 400 ms | 95.2% [92.7, 97.9] | 34.8% [21.4, 43.3] | 33.2% |
| R3 leader penalty | 20.3% [8.2, 38.3] | 4.3% [1.2, 9.2] | same |
| R4 k=2 | 49.7% [48.4, 51.2] | 57.6% [54.4, 60.2] | 55.3% |
| R4 k=4 | 74.4% | 78.3% | 77.2% |
| R4 k=8 | 88.0% [86.8, 88.9] | 89.8% [88.1, 91.4] | 89.3% |

Reading. Under R2 the observed legs mostly fall in the victim's window and lose their effect, but an attacker that joins the
victim's window and sells in the next one, with about twice the observed size, keeps most of the loss. Under R4 the adaptive
attacker trades only when a victim was sent to its proposer, so it extracts less than the static one; the true value lies
between the two columns, as planned. R3 flags 17 of 843 leaders, whose slots hold 101 of the 282 cases; leaders that stay
just under the threshold remove almost all of its effect. R0 adaptive differs from R0 by 0.4% because multi-leg cases are
reduced to one exit that sells everything (16 victim reverts).
Limits. Arrival times are tx_index / block length * 400 ms, not observed. R4 proposers have equal weight and transactions are
routed uniformly. The adaptive strategy set is entry size, placement as described in the script, and abstaining; no spam,
split orders, priority fees or moves to other slots or pools. Each case is replayed alone; only 34 cases are in BAM epochs.
Runtime about 70 s per tolerance on one laptop core; the HPC input step takes a few minutes.
