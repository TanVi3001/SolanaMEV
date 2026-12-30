# Supplementary experiments for RQ1-RQ3 (2026-12-15)

All exploratory. Code hashes in `CODE.sha256`; the RQ2 BAM confirmatory data were not read.

## RQ1: different-wallet sandwiches (`validation/multiwallet_controls.py`, 546 Tier B clusters, 5 draws per control)
Rule of the main class with the exit made by another wallet. Criterion as for the main class (more than 5x both controls).
Adjacent class, amount within 95-100%: dev 316 observed, 355.8 label, 666.0 order; holdout 326, 364.6, 668.6. **Fails.** No other span
passes. Exact amount match: 2 adjacent cases. Same fee payer on both legs: none. Funding links were not available, so this
does not show that multi-wallet attacks are absent; it shows that order and amounts alone cannot find them.
The `opp` direction check is uninformative: the profit condition already removes patterns with only opposite trades.
Jito (`rq1_multiwallet_jito.json`, 644 cases): all three legs in one bundle 53; entry and victim only 400; victim and exit 3; other 37; none 151.
In the 53, every entry wallet occurs once, 51 pay only the base fee on all three legs, and the profit is 0.30 SOL in total. In the 400 the
"victim" was submitted together with the entry. Both fit volume bots trading with themselves better than attacks; not proven.

## RQ1: is the main class such a bot? (`validation/volume_bot_check.py`)
Added after seeing the 53 bundles. Base fee on all three legs: 8 of 323 main cases against 51 of 53. With one bundle and a wallet seen once
as well: 0 of 323 against 29 of 53. The profile above does not explain the main class. It does not test every form of self-trading.

## RQ2: slot-time steps and Alpenglow, fees and launches (`causal/boundary_fee_launch_*.py`, 39 Tier A windows)
Measured slot time: about 414, 367, 318, 268 and 218 ms; unchanged at Alpenglow (215 ms). Jump = first 5,000 slots after minus last 5,000
before, against 14 placebo jumps where nothing was activated (some share a block with a real jump). Design fixed before outcomes were read.
Nothing is significant after Holm. Per 50 ms step: priority-fee share +0.23 pp [-1.87, 2.34]; any outsider buy in the launch slot -0.8 pp
[-4.7, 3.1] (level 34.5%); failed share -2.1 pp [-4.9, 0.7]. Alpenglow: priority-fee share +2.3 pp [-1.9, 6.5]; median fee +648 lamports, p 0.027,
Holm 0.108. `first_ms` is useless (one quiet window). Only four steps and short windows; Jito tips are not in the data; epoch turnover is not separated.
**Old estimates withdrawn** (`rq2_old_regression_check.json`): the old regression has no time trend. On its own panel the cross-slot estimate
goes from -18.0 to +38.5 per step when a linear trend is added, and fake steps before the first real step give -87.0. The paper's
21.64 and 1.94 pp must not be used. (The panel here gives -18.0, not -21.64, so the paper used another panel version.)
Next: `causal/SLOT_TIME_FEE_LAUNCH_PLAN.md`, on the 10,000 clusters after the BAM analysis.

## RQ3: waiting time and failures (`replay/m6_strict_latency_fail.py`, 282 cases, 1,010 ordinary swaps)
Mean wait in a 400 ms slot: R2 25.5 / 51.1 / 98.0 / 181.6 ms for windows of 50 / 100 / 200 / 400 ms; R1 and R4 181.6 ms if the order is known only at the end
of the slot. In a 200 ms slot: 25.5 / 49.0 / 90.8, and 90.8 for R1 and R4.
Swaps more than 1% below their quote at slot start: R0 30.1% without attacker, 51.1% with it. Change against R0 with the static attacker: R1 -18.1 pp,
R2 -17 to -21 pp, R4 -12 to -21 pp; with the adaptive attacker: R1 -18.2, R2 -1 to -4 (interval excludes 0 only for 50 ms), R4 -12 to -21. No rule raises failures at 1%.
The 1% limit is assumed; results for 0.5% and 5% are in the JSON. These slots were chosen because they hold an attack, so levels are not market-wide.

## Smoke test of the early extension
Three units fetched (epochs 742, 850, 919), 3 of 3 passed the quality check. Times 20, 8 and 4 minutes. login01 showed a stale directory for epoch 742;
the check must run on a compute node, as the post job does.

# Added later on 2026-12-15: real slippage limits and Jito tips

## RQ3 with the limits the senders set (`replay/real_limits_decode.py`, `replay/m6_strict_real_limits.py`)
Full transactions of 902 swaps from the public RPC. Limit read for 319 of 322 victim entries and 934 of 1,010 ordinary-swap entries
(AMM or router instruction, Jupiter quote and slippage_bps). The router scan is an inference; against random output sizes it matched 37 of 1,196.
Scenario B (main): unread limits drawn from the read ones. Scenario C: the 279 cases with all victim limits read. Both agree.

| rule (adaptive attacker) | loss reduction against R0 | failed ordinary swaps (R0 1.3%) |
|---|---|---|
| R1 | 83.5% [80.1, 86.5] | 7.9% |
| R2 50 / 100 / 200 / 400 ms | 29.0 / 30.8 / 33.4 / 38.7% | 4.6 / 5.5 / 6.7 / 9.2% |
| R4 k = 2 / 4 / 8 | 59.5 / 79.7 / 89.4% | 5.8 / 6.5 / 6.8% |

**Corrects the section "RQ3: waiting time and failures" above:** with real limits the rules do add failures. The two measures differ: the older one
compared outputs with the quote at slot start under an assumed 1% limit. Here only landed swaps are seen, so failures that a rule
would have avoided are not counted. `*_v1_superseded`: first run, in which unread victims had no limit and 608 SOL could be taken; not valid.

## RQ1: victims sit at their limit (`validation/victim_slack_check.py`)
Cases with a victim within 0.5% of its limit: 90.4% [83.4, 94.8] of 281 (0.1%: 82.6%); mean over attackers 82.2%. Swaps of the same slots and direction that are
not victims: 11.0%; those right behind another swap of that direction: 19.2%. The rule does not use limits. Cases are compared by their best victim, swaps one by one;
single victims: 79.9%. From epoch 920 (`late_case_slack.py`): 4 of 13 cases, with 1 to 7 limits read per case, which is not above what several ordinary swaps would give.

## RQ2: Jito tips (`causal/TIP_SAMPLE_PLAN.md`, frozen before the tips were read; `TIP_FROZEN.sha256`)
The first draw had an indexing error and gave 4 blocks; it was fixed and redrawn before any tip was looked up. 13,600 transactions, 34 blocks, all looked up.
Share in a bundle, per 50 ms step: -0.8 pp [-4.3, 2.7] (level 21.1%); Alpenglow +3.5 pp [-3.6, 10.6] (level 10.0%). Mean log10 tip and tip share of cost: no effect after Holm
(smallest 0.293). The tip share of cost rests on a few large tips and is not informative at this size.
On-chain check, 1,127 of 1,360 fetched (the rest failed at the RPC, more often in later epochs): 176 paid a Jito tip account, 8 of them are not in the API (0.7% of all); no step
differs by more than 5 points. Tips to other services are not covered.

# Trials of the open gaps (2026-12-15, evening)

## RQ3: stronger attacker (`replay/m6_spam_attacker.py`; `rq3_spam_fee{5000,100000,1000000}`)
Attacker sends copies of both legs that check the pool state before trading. Loss reduction against R0, 95% interval by attacker, 5,000 lamports per copy; the
choice of size and copies is evaluated on fresh random orders. R1: one copy 64.2% [56.6, 70.5], copies 32.9% [17.7, 46.9]. R4 k=2/4/8: one proposer 47.5 / 58.1 / 61.4%,
copies to all proposers 30.0 / 31.3 / 30.3%. R2 50-400 ms: 30-39%, unchanged by splitting the exit. At 1,000,000 lamports per copy R1 and R4 still give 32-37%.
**The 80-89% for R1 and R4 in the earlier sections holds only for an attacker whose legs do not check the state.** This attacker is optimistic: it knows
victims and limits before the order is drawn, and no cap on copies, priority fee or tip is modelled.

## RQ3: failed transactions on the attacked pool (`replay/failed_in_case_slots.py`, `replay/failed_tx_study.py`)
1,530 (case, transaction) pairs from 75 of the 282 cases; 1,233 transactions. 269 failed by slippage by their logs, 1,141 gave no readable reason, mostly from
payers with many failures. 265 orders were read; the replay also rejects 262 (98.9%). None of the 262 passes when the attack is removed.
Saved by R1 16.9%, R2 100 ms 2.3%, R4 k=4 12.0%: 44, 6 and 32 orders, against about 98, 37 and 70 extra failures of landed swaps (static attacker). Most saved orders are
from repeat payers; single payers 12, 6 and 10. So the net effect on failures stays negative for every rule. A failed order is put back alone, one at a time.

## RQ1: different wallets, limits and funding (`validation/multiwallet_slack_funding.py`, fixed before the limits were read)
Victims within 0.5% of their limit: 1.3% of 556 patterns, 0.9% of 535 matched swaps, difference [-0.1, 0.9] pp. Positive control, same path: 89% of 282 known one-wallet cases
(`rq1_multiwallet_positive_control.json`). Median slack in patterns about 50%. If two-wallet attackers press victims as one-wallet attackers do, at most about 7 of the 644 patterns are attacks.
Covers only this pattern: one slot, first victim at most 5 positions after the entry, amounts within 5%. Funding could not be tested: 7 pairs, all 14 wallets
had more than 3,000 signatures.

## RQ2: pilots on exploratory clusters
- BAM secondary outcomes (`causal/BAM_SECONDARY_PLAN.md`, frozen in `BAM_SECONDARY_FROZEN.sha256` after this pilot): log10 fee -0.000 [-0.012, 0.012]; failed share +1.0 pp [-1.5, 3.4];
  launch-slot buys -8.0 pp [-18.2, 2.3], inside the placebo range.
- Slot time (`rq2_slot_time_precision.json`): expected detectable change on 121 epochs (80% power, independent epoch errors, so optimistic): launch-slot buys 3.7 pp per step and 10.4 pp at
  Alpenglow; failed share 3.5 and 9.8 pp; log10 fee 0.020 and 0.057.
- RQ1 on the 2,000 early clusters: not run, data not fetched.
