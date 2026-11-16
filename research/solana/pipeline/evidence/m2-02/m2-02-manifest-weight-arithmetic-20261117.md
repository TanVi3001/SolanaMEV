# M2-02 frozen-manifest weight arithmetic — 2026-11-17

## Result

An offline audit of the unchanged frozen manifest passed all 9 internal arithmetic checks. A separate PowerShell read-back independently recomputed the per-epoch probabilities, buffer totals, full-frame denominator and weighted sample mass; it passed 47/47 checks.

| Quantity | Verified result |
|---|---:|
| Frozen seed / selected epochs | `20261113` / 40 of 349 |
| Sample clusters | 675 of 6,750 per selected epoch (10%) |
| Sample slots, excluding buffers | 1,728,000 |
| Buffer clusters / slots | 46,185 / 2,955,840 (excluded from sample denominator) |
| Eligible full-frame slots | 150,768,000 |
| Sample fraction of full frame | 1.146131805% |
| Inverse-probability expansion weights by stratum | 87, 87, 87, 88 |
| Weighted sample slot total | 150,768,000 |

The weighting follows the manifest's design: each selected epoch has probability `10 / frame_epochs_in_stratum`; each cluster has probability `675 / 6750 = 0.1`. Thus the per-slot probability is `1 / 87` in the first three strata and `1 / 88` in the fourth. Summing the sample slots with those inverse-probability weights reconstructs the 349-epoch frame exactly. Buffers remain outside that estimator denominator.

## Scope and limitation

This verifies the frozen sampling arithmetic only. It does not verify any collected Tier-B dataset: full 40-epoch Parquet, full-sample coverage, DEX/leader distributions, design effects and rare-event sensitivity remain unmeasured. No pilot, unit suite, RPC, CAR, HPC or data pipeline was rerun.

## Reproduction

From the repository root, with Python 3.11+:

```powershell
python research/solana/pipeline/audit_m2_02_sampling_weight_arithmetic.py
```

The script uses only Python's standard library and reads the checked-in manifest. It does not import the production sampler or make network requests. The separate independent check was performed from PowerShell by recomputing each row's slot probability as `1 / frame_epoch_count_in_stratum`, summing sample slots times the stratum frame count, and comparing against the manifest and JSON output.

Evidence: [`m2-02-manifest-weight-arithmetic-20261117.json`](m2-02-manifest-weight-arithmetic-20261117.json) and [audit script](../../audit_m2_02_sampling_weight_arithmetic.py). M2-02 remains `Chờ kiểm chứng`.
