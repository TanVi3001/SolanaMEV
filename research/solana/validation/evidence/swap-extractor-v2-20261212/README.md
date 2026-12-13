# Swap extractor v2: validation against raw blocks (2026-12-12)

Task link: M3-01/M3-02 input (detectors) and M5-01 input (graph edges). No task status is changed here.

## What changed

`detection/swap_extractor.py` (v1) keeps a transaction only when the trader has exactly one token
going out and one coming in, and leaves `pool` empty unless the swap was a decoded Raydium one.
`detection/swap_extractor_v2.py` reads pool vaults instead and emits one event per pool leg.
v1, its outputs and all published result files are unchanged. No detector uses v2 yet.

v2 reads only columns kept by `--compact-dex-mode`, so it can run on the Tier-A and Tier-B tables
without fetching blocks again.

## Method

- Answer key: `validation/raw_swap_truth.py`, built from instruction accounts and inner token
  transfers in raw `getBlock` JSON. The compact tables do not contain these fields.
- Development: epochs 835 and 1020. Hold-out: epochs 741, 911, 1000 and 1064 (slots 459652872-459653127).
- The hold-out run of v2.0.0 exposed a defect: J1 writes slots in completion order, which split one
  shared-authority pool into several ids. v2.0.1 sorts before following balances. The hold-out is
  therefore no longer blind for pool ids. Extraction rules did not change between the versions.
- Fresh set, scored after that fix: 300 slots of epoch 1064 (459648000-459648299). Its rows were
  already in order, so it confirms extraction rates but does not test the ordering fix.

## Results (v2.0.1)

| Measure | Dev | Hold-out | Fresh |
|---|---:|---:|---:|
| True pool legs | 29,393 | 77,813 | 19,461 |
| Legs recovered | 98.23% | 98.14% | 99.12% |
| Transactions with a swap found, v1 | 17.56% | 16.75% | 24.30% |
| Transactions with a swap found, v2 | 98.17% | 98.07% | 99.15% |
| Precision, unlisted programs excluded | 99.85% | 99.46% | 97.73% |
| Precision if every unlisted program were wrong | 92.77% | 93.93% | 85.97% |
| Amounts equal to transfer instructions | 99.75% | 99.90% | 99.47% |
| Real pool address available | 93.1% | 55.4% | 93.3% |
| Shared-authority pools: legs under one unmixed id | 100% | 100% | 100% |

Hold-out pool ids in v2.0.0 (before the fix): 7,219 ids for 2,715 pools. In v2.0.1: 2,715 for 2,715.

## Limits

- These are local pilot ranges, not the Tier-A/Tier-B population.
- Raydium AMM v4, Raydium CPMM, Meteora DAMM v2, Meteora DBC and LaunchLab share one vault authority
  per program and the compact tables hold no account keys. Their pools get an id valid only inside
  one slot range (`auth:...#n`) unless a decoded swap supplies the address. Detection inside a range
  is unaffected; linking the same pool across ranges or epochs is not possible from this id.
- Pump.fun bonding-curve trades settled in native SOL are counted, not extracted: compact mode
  dropped lamport balances (10,445 such trades in the hold-out key).
- A pool bought and sold in one transaction is seen through its net change (1.8% of hold-out legs).
- Legs at programs outside `programs/registry.json` have no answer key. They carry `protocol=None`.
- The trader is the fee payer unless another wallet settles the trade; no funding data is used.

## Reproduce

    py -3.12 detection/test_swap_extractor_v2.py
    py -3.12 validation/validate_swap_extractor_v2.py --set dev --out dev.json
    py -3.12 validation/validate_swap_extractor_v2.py --set holdout --out holdout.json
    py -3.12 validation/validate_swap_extractor_v2.py --set fresh --tmp <scratch> --out fresh.json

## Step 3: sandwich detection on local ranges (2026-12-12)

- `swap_extractor_v2.py` is now 2.1.0: a swap made through a program-owned trading account used by at most
  3 fee payers is attributed to that account. `dev_v2.1.0.json` and `holdout_v2.1.0.json` differ from the
  2.0.1 files only in version, hash and the share of traders that signed (about 99% instead of 100%).
- `detection_v1_vs_v2_local.json` (extractor 2.0.1, 14 ranges, W=8): victims rise from 86 to 2,679. Checked
  against raw instructions, all three trades share a pool in 98.9% of new cases and 65.3% of old cases.
- `detection_audit_local_12ranges.json` (2.1.0, 12 ranges): placebo controls, 10 permutations.
  H3 flags fewer victims (1,988 at W=8) than the order placebo (2,407), and its ratio histogram has no
  peak near 1.0. These data give no evidence that H3 candidates are sandwiches.
  H1 exceeds both placebos at every window (W=0: 19 vs 11.0 and 3.5; W=8: 189 vs 165.9 and 50.0).
- Limits: shuffling the order also moves price changes within a pool, which can raise the placebo count, so
  the order placebo is a conservative comparison. No case here has been labelled by a person.
