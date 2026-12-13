# Alpenglow handoff: vote vs non-vote transaction decomposition

## Result

Across the supplied 128-slot windows, raw transactions per produced block fell from **975.56** to **437.63** (change **−537.92/block; 55.14%). Legacy on-chain vote transactions fell from **649.88** to **0.00** per block. The non-vote remainder **increased** from **325.68** to **437.63** per block (**+111.96; +34.38%**).

Under this explicit classification, the vote component is **120.81%** of the net raw decline. It exceeds 100% because the non-vote component moved in the opposite direction and offset about **111.96 transactions/block** of that decline. This is an arithmetic decomposition of the observed pilot, not a causal explanation.

| Measure | PRE | POST | POST − PRE |
|---|---:|---:|---:|
| Requested slots | 128 | 128 | 0 |
| Produced blocks | 124 | 120 | -4 |
| Raw transactions | 120,969 | 52,516 | -68,453 |
| Raw transactions / produced block (mean) | 975.56 | 437.63 | -537.92 |
| Raw transactions / produced block (median) | 941.5 | 420.0 | -521.5 |
| Legacy on-chain vote transactions | 80,585 | 0 | -80,585 |
| Legacy vote transactions / produced block (mean) | 649.88 | 0.00 | -649.88 |
| Non-vote transactions | 40,384 | 52,516 | 12,132 |
| Non-vote transactions / produced block (mean) | 325.68 | 437.63 | 111.96 |
| Successful non-vote transactions | 31,064 | 31,961 | 897 |
| Failed non-vote transactions | 9,320 | 20,555 | 11,235 |

The result does **not** show a drop in non-vote transaction counts. Successful non-vote transactions per produced block were 250.52 PRE and 266.34 POST; failed non-vote transactions per produced block were 75.16 and 171.29. Thus the observed increase in the non-vote total includes a particularly large rise in failed attempts.

## Classification

The current `transactions` schema has no vote boolean. The analysis uses the saved `instructions` Parquet and identifies legacy Tower-vote transactions by Vote Program instructions with historical enum discriminants **2, 6, 8, 9, 12, 13, 14, 15** decoded as four-byte little-endian values. A mere Vote Program ID is insufficient; management variants are counted separately. All failed transactions remain in raw counts. The official Solana RPC structures document transaction instructions, and the Anza SDK retains removed post-Alpenglow vote instruction indexes in its interface source ([RPC JSON structures](https://solana.com/docs/rpc/json-structures), [VoteInstruction source](https://github.com/anza-xyz/solana-sdk/blob/master/vote-interface/src/instruction.rs)).

Observed legacy vote variant counts: PRE `80,585` at discriminant 14; POST `0`. Unknown Vote Program variants: **0**. No management-only vote-program transactions were detected in either side.

## QC and provenance

- Source QC: **complete**; 256 requested slots, 244 produced blocks, 173,485 transactions, 680,831 instructions.
- All five Parquet SHA-256 values and row counts match `manifest.json`.
- Transactions reconcile per block to slot counts; success/failure status counts reconcile; transaction indexes are contiguous; signatures are unique; instruction counts and Vote Program presence reconcile between the two Parquets.
- Fresh raw counts/means/medians match the existing `alpenglow_pre_post.json`: **True**.
- Current `schemas.py` version is **1.1.0**, while saved Parquet metadata is **1.0.0**. The fields required for this split are present, but this is a provenance-version mismatch.
- No RPC/CAR calls, data collection, HPC, or pipeline rerun was performed. Exact local input hashes and output hashes are in `SHA256SUMS.txt`; machine-readable details are in `alpenglow_vote_nonvote.json`.

## Reproduce

Run inside the existing `SolMEVBuilder` WSL distro with the existing SIF (no rebuild):

```bash
apptainer exec --bind /mnt/e/BlockChain/NCKH_BlockChain:/repo --pwd /repo --env PYTHONDONTWRITEBYTECODE=1 --env TMPDIR=/repo/research/solana/data/tmp /mnt/e/BlockChain/NCKH_BlockChain/research/solana/environment/build/solmev.sif python /repo/research/solana/pipeline/alpenglow_vote_decomposition.py --run-dir /repo/research/solana/data/derived/epoch=1064/slot_range=459652872-459653127/run=20261113T163855900320Z --out-dir /repo/research/solana/data/analysis/alpenglow_check_v2/vote_nonvote_v1 --reference-json /repo/research/solana/data/analysis/alpenglow_check_v2/alpenglow_pre_post.json
```

## Interpretation limits

This is a descriptive split of one small, supplied pilot window. It measures legacy on-chain Tower-vote instructions, not off-chain Alpenglow consensus messages. It does not independently establish protocol activation at the supplied boundary, identify a causal effect, estimate the approved study estimand, or verify the research window. Non-vote counts include failed non-vote attempts and are not synonymous with successful economic activity. **M2-01 and S-01 remain `Chờ kiểm chứng`; no research design or window is approved here.**
