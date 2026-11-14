# Alpenglow vote/non-vote feasibility audit

## Result

Raw transactions per produced block declined from **975.56** to **437.63** (PRE − POST **537.92**, or −55.14%). Legacy vote-bearing transactions declined from **649.88** to **0.00** per produced block. Non-vote transactions **increased** from **325.68** to **437.63** (**+111.96/block; +34.38%).

The arithmetic attributes **120.81%** of the net raw-count decline to the vote-bearing component. This exceeds 100% because non-vote counts rose and offset part of the decrease. The result is descriptive; it does not establish that Alpenglow caused the change.

| Metric | PRE | POST |
|---|---:|---:|
| Requested slots | 128 | 128 |
| Produced blocks | 124 | 120 |
| Raw transactions | 120,969 | 52,516 |
| Vote-bearing transactions | 80,585 | 0 |
| Non-vote transactions | 40,384 | 52,516 |
| Unclassified transactions | 0 | 0 |
| Vote / produced block (mean) | 649.88 | 0.00 |
| Non-vote / produced block (mean, median) | 325.68 (302.0) | 437.63 (420.0) |
| Non-vote / requested slot | 315.50 | 410.28 |
| Non-vote failure rate | 23.08% | 39.14% |

## Classification audit

`schemas.py` has no `is_vote` field. `run_pilot.py` writes outer/inner instruction rows (`instruction_level`, `program_id`, `data_base58`) and assembles `program_ids_json` from instruction program IDs. This audit decodes the first four bytes of Vote Program instruction data as a little-endian enum discriminant, and uses top-level legacy Tower-vote variants `2, 6, 8, 9, 12, 13, 14, 15`. The official SDK records these old vote variants as removed after Alpenglow and retains their enum wire indexes; RPC transaction structures expose message instructions and execution metadata ([RPC JSON](https://solana.com/docs/rpc/json-structures), [SDK VoteInstruction](https://github.com/anza-xyz/solana-sdk/blob/master/vote-interface/src/instruction.rs)).

| Vote Program instruction (side:level:discriminant) | Rows |
|---|---:|
| `pre:outer:14` | 80,585 |

- Unknown/short-data Vote Program instruction rows: **0**.
- Other recognized Vote Program variants/administrative-only transactions: {"post": 0, "pre": 0}.
- Legacy vote instruction present only as an inner instruction: 0 PRE; 0 POST.
- Transactions with a legacy top-level vote instruction plus another top-level program: 0 PRE; 0 POST. Multi-outer and inner-instruction vote transaction counts are in the JSON and summary CSV.
- Primary partition is **vote-bearing instruction / non-vote / unclassified**. A mixed transaction remains vote-bearing for this primary split and is separately visible; therefore the metric is not equivalent to Agave's internal “simple vote transaction” flag.

## Failure categories and block influence

Failure categories come from `transaction_error_json`; categories are grouped by outer runtime error, with `InstructionError` refined by its inner error/custom code. Failed transactions remain included in raw totals.

| Side | Group | Error category | Failed count | Share of failed group |
|---|---|---|---:|---:|
| PRE | vote | `InstructionError/Custom(7)` | 91 | 98.91% |
| PRE | vote | `InstructionError/Custom(0)` | 1 | 1.09% |
| PRE | non_vote | `InstructionError/Custom(6001)` | 1,988 | 21.33% |
| PRE | non_vote | `InstructionError/Custom(7)` | 1,363 | 14.62% |
| PRE | non_vote | `InstructionError/Custom(6042)` | 636 | 6.82% |
| PRE | non_vote | `InstructionError/Custom(12)` | 505 | 5.42% |
| PRE | non_vote | `InstructionError/Custom(56)` | 465 | 4.99% |
| PRE | non_vote | `InstructionError/InvalidInstructionData` | 426 | 4.57% |
| PRE | non_vote | `InstructionError/Custom(6006)` | 341 | 3.66% |
| PRE | non_vote | `InstructionError/Custom(1)` | 326 | 3.50% |
| PRE | non_vote | `InstructionError/Custom(5457)` | 303 | 3.25% |
| PRE | non_vote | `InstructionError/Custom(0)` | 273 | 2.93% |
| PRE | non_vote | `InstructionError/Custom(102)` | 265 | 2.84% |
| PRE | non_vote | `InstructionError/Custom(15001)` | 218 | 2.34% |
| PRE | non_vote | `InstructionError/Custom(3)` | 206 | 2.21% |
| PRE | non_vote | `InstructionError/Custom(6017)` | 200 | 2.15% |
| PRE | non_vote | `InstructionError/Custom(524)` | 158 | 1.70% |
| PRE | non_vote | `InstructionError/Custom(13)` | 150 | 1.61% |
| PRE | non_vote | `InstructionError/Custom(6004)` | 141 | 1.51% |
| PRE | non_vote | `InstructionError/Custom(3271557125)` | 133 | 1.43% |
| PRE | non_vote | `InstructionError/Custom(6000)` | 113 | 1.21% |
| PRE | non_vote | `InstructionError/Custom(6003)` | 88 | 0.94% |
| PRE | non_vote | `InstructionError/Custom(1004)` | 71 | 0.76% |
| PRE | non_vote | `InstructionError/Custom(2)` | 69 | 0.74% |
| PRE | non_vote | `InstructionError/Custom(6002)` | 63 | 0.68% |
| PRE | non_vote | `InstructionError/Custom(3012)` | 56 | 0.60% |
| PRE | non_vote | `InstructionError/Custom(6013)` | 56 | 0.60% |
| PRE | non_vote | `InstructionError/Custom(5)` | 44 | 0.47% |
| PRE | non_vote | `InstructionError/ProgramFailedToComplete` | 43 | 0.46% |
| PRE | non_vote | `InstructionError/Custom(21)` | 41 | 0.44% |
| PRE | non_vote | `InstructionError/InvalidAccountData` | 39 | 0.42% |
| PRE | non_vote | `InstructionError/Custom(43008)` | 37 | 0.40% |
| PRE | non_vote | `InstructionError/Custom(11)` | 33 | 0.35% |
| PRE | non_vote | `InstructionError/Custom(15)` | 29 | 0.31% |
| PRE | non_vote | `InstructionError/Custom(26)` | 28 | 0.30% |
| PRE | non_vote | `InstructionError/Custom(57005)` | 25 | 0.27% |
| PRE | non_vote | `InstructionError/Custom(6010)` | 22 | 0.24% |
| PRE | non_vote | `InstructionError/Custom(525)` | 20 | 0.21% |
| PRE | non_vote | `InstructionError/Custom(8)` | 17 | 0.18% |
| PRE | non_vote | `InstructionError/Custom(6)` | 16 | 0.17% |
| PRE | non_vote | `InstructionError/Custom(6036)` | 15 | 0.16% |
| PRE | non_vote | `InstructionError/Custom(509)` | 14 | 0.15% |
| PRE | non_vote | `InstructionError/Custom(6022)` | 14 | 0.15% |
| PRE | non_vote | `InstructionError/Custom(3005)` | 12 | 0.13% |
| PRE | non_vote | `InstructionError/Custom(33)` | 12 | 0.13% |
| PRE | non_vote | `InstructionError/InsufficientFunds` | 12 | 0.13% |
| PRE | non_vote | `InstructionError/Custom(38)` | 11 | 0.12% |
| PRE | non_vote | `InstructionError/Custom(5459)` | 11 | 0.12% |
| PRE | non_vote | `InstructionError/Custom(6011)` | 11 | 0.12% |
| PRE | non_vote | `InstructionError/Custom(4)` | 10 | 0.11% |
| PRE | non_vote | `InstructionError/Custom(6008)` | 10 | 0.11% |
| PRE | non_vote | `InstructionError/Custom(6012)` | 10 | 0.11% |
| PRE | non_vote | `InstructionError/Custom(6014)` | 9 | 0.10% |
| PRE | non_vote | `InstructionError/Custom(100)` | 8 | 0.09% |
| PRE | non_vote | `InstructionError/Custom(175)` | 8 | 0.09% |
| PRE | non_vote | `InstructionError/Custom(30)` | 8 | 0.09% |
| PRE | non_vote | `InstructionError/Custom(6040)` | 8 | 0.09% |
| PRE | non_vote | `InstructionError/Custom(7405)` | 8 | 0.09% |
| PRE | non_vote | `InstructionError/ComputationalBudgetExceeded` | 7 | 0.08% |
| PRE | non_vote | `InstructionError/Custom(24)` | 7 | 0.08% |
| PRE | non_vote | `InstructionError/Custom(6018)` | 7 | 0.08% |
| PRE | non_vote | `InstructionError/PrivilegeEscalation` | 7 | 0.08% |
| PRE | non_vote | `InstructionError/Custom(5000)` | 6 | 0.06% |
| PRE | non_vote | `InstructionError/Custom(6005)` | 6 | 0.06% |
| PRE | non_vote | `InstructionError/Custom(6023)` | 6 | 0.06% |
| PRE | non_vote | `InstructionError/Custom(103)` | 5 | 0.05% |
| PRE | non_vote | `InstructionError/Custom(2003)` | 5 | 0.05% |
| PRE | non_vote | `InstructionError/Custom(2290614273)` | 5 | 0.05% |
| PRE | non_vote | `InstructionError/Custom(36865)` | 5 | 0.05% |
| PRE | non_vote | `InstructionError/Custom(40967)` | 5 | 0.05% |
| PRE | non_vote | `InstructionError/Custom(6019)` | 5 | 0.05% |
| PRE | non_vote | `InstructionError/Custom(6034)` | 5 | 0.05% |
| PRE | non_vote | `InstructionError/Custom(4919)` | 4 | 0.04% |
| PRE | non_vote | `InstructionError/Custom(1006)` | 3 | 0.03% |
| PRE | non_vote | `InstructionError/Custom(2006)` | 3 | 0.03% |
| PRE | non_vote | `InstructionError/Custom(431136)` | 3 | 0.03% |
| PRE | non_vote | `InstructionError/Custom(6009)` | 3 | 0.03% |
| PRE | non_vote | `InstructionError/Custom(35)` | 2 | 0.02% |
| PRE | non_vote | `InstructionError/Custom(42334)` | 2 | 0.02% |
| PRE | non_vote | `InstructionError/Custom(6024)` | 2 | 0.02% |
| PRE | non_vote | `InstructionError/Custom(6204)` | 2 | 0.02% |
| PRE | non_vote | `InstructionError/Custom(9)` | 2 | 0.02% |
| PRE | non_vote | `InstructionError/Custom(16)` | 1 | 0.01% |
| PRE | non_vote | `InstructionError/Custom(259)` | 1 | 0.01% |
| PRE | non_vote | `InstructionError/Custom(3008)` | 1 | 0.01% |
| PRE | non_vote | `InstructionError/Custom(3131746989)` | 1 | 0.01% |
| PRE | non_vote | `InstructionError/Custom(3735929054)` | 1 | 0.01% |
| PRE | non_vote | `InstructionError/Custom(4096)` | 1 | 0.01% |
| PRE | non_vote | `InstructionError/Custom(4097)` | 1 | 0.01% |
| PRE | non_vote | `InstructionError/Custom(528)` | 1 | 0.01% |
| PRE | non_vote | `InstructionError/Custom(6037)` | 1 | 0.01% |
| PRE | non_vote | `InstructionError/Custom(6052)` | 1 | 0.01% |
| PRE | non_vote | `InstructionError/Custom(6063)` | 1 | 0.01% |
| PRE | non_vote | `InstructionError/Custom(7020)` | 1 | 0.01% |
| PRE | non_vote | `InstructionError/IncorrectProgramId` | 1 | 0.01% |
| PRE | non_vote | `InstructionError/InvalidArgument` | 1 | 0.01% |
| PRE | non_vote | `InsufficientFundsForRent` | 1 | 0.01% |
| POST | non_vote | `InstructionError/Custom(7)` | 2,092 | 10.18% |
| POST | non_vote | `InstructionError/Custom(6001)` | 1,636 | 7.96% |
| POST | non_vote | `InstructionError/Custom(3)` | 1,424 | 6.93% |
| POST | non_vote | `InstructionError/Custom(13)` | 1,260 | 6.13% |
| POST | non_vote | `InstructionError/Custom(7002)` | 1,251 | 6.09% |
| POST | non_vote | `InstructionError/Custom(102)` | 1,020 | 4.96% |
| POST | non_vote | `InstructionError/Custom(1)` | 961 | 4.68% |
| POST | non_vote | `InstructionError/Custom(9020)` | 734 | 3.57% |
| POST | non_vote | `InstructionError/Custom(26)` | 728 | 3.54% |
| POST | non_vote | `InstructionError/Custom(7004)` | 712 | 3.46% |
| POST | non_vote | `InstructionError/Custom(6042)` | 628 | 3.06% |
| POST | non_vote | `InstructionError/InvalidInstructionData` | 620 | 3.02% |
| POST | non_vote | `InstructionError/Custom(6004)` | 576 | 2.80% |
| POST | non_vote | `InstructionError/Custom(56)` | 475 | 2.31% |
| POST | non_vote | `InstructionError/Custom(6006)` | 438 | 2.13% |
| POST | non_vote | `InstructionError/Custom(121)` | 432 | 2.10% |
| POST | non_vote | `InstructionError/Custom(9)` | 408 | 1.98% |
| POST | non_vote | `InstructionError/Custom(7012)` | 385 | 1.87% |
| POST | non_vote | `InstructionError/Custom(12)` | 299 | 1.45% |
| POST | non_vote | `InstructionError/Custom(15001)` | 276 | 1.34% |
| POST | non_vote | `InstructionError/Custom(6040)` | 240 | 1.17% |
| POST | non_vote | `InstructionError/Custom(2)` | 233 | 1.13% |
| POST | non_vote | `InstructionError/Custom(5000)` | 232 | 1.13% |
| POST | non_vote | `InstructionError/Custom(524)` | 216 | 1.05% |
| POST | non_vote | `InstructionError/Custom(0)` | 189 | 0.92% |
| POST | non_vote | `InstructionError/Custom(100)` | 187 | 0.91% |
| POST | non_vote | `InstructionError/Custom(525)` | 183 | 0.89% |
| POST | non_vote | `InstructionError/Custom(5457)` | 167 | 0.81% |
| POST | non_vote | `InstructionError/Custom(6000)` | 160 | 0.78% |
| POST | non_vote | `InstructionError/Custom(6017)` | 152 | 0.74% |
| POST | non_vote | `InstructionError/Custom(5)` | 142 | 0.69% |
| POST | non_vote | `InstructionError/InvalidAccountData` | 138 | 0.67% |
| POST | non_vote | `InstructionError/Custom(3271557125)` | 131 | 0.64% |
| POST | non_vote | `InstructionError/Custom(11)` | 125 | 0.61% |
| POST | non_vote | `InstructionError/Custom(81)` | 118 | 0.57% |
| POST | non_vote | `InstructionError/Custom(6013)` | 91 | 0.44% |
| POST | non_vote | `InstructionError/Custom(6003)` | 85 | 0.41% |
| POST | non_vote | `InstructionError/Custom(6036)` | 84 | 0.41% |
| POST | non_vote | `InstructionError/Custom(43008)` | 65 | 0.32% |
| POST | non_vote | `InstructionError/Custom(40967)` | 63 | 0.31% |
| POST | non_vote | `InstructionError/Custom(6034)` | 62 | 0.30% |
| POST | non_vote | `InstructionError/Custom(6010)` | 61 | 0.30% |
| POST | non_vote | `InstructionError/Custom(57005)` | 56 | 0.27% |
| POST | non_vote | `InstructionError/Custom(1442840588)` | 55 | 0.27% |
| POST | non_vote | `InstructionError/Custom(6002)` | 53 | 0.26% |
| POST | non_vote | `InstructionError/Custom(6018)` | 50 | 0.24% |
| POST | non_vote | `InstructionError/Custom(15)` | 49 | 0.24% |
| POST | non_vote | `InstructionError/Custom(1004)` | 47 | 0.23% |
| POST | non_vote | `InstructionError/Custom(8)` | 47 | 0.23% |
| POST | non_vote | `InstructionError/ProgramFailedToComplete` | 44 | 0.21% |
| POST | non_vote | `InstructionError/Custom(3012)` | 39 | 0.19% |
| POST | non_vote | `InstructionError/Custom(33)` | 39 | 0.19% |
| POST | non_vote | `InstructionError/InsufficientFunds` | 39 | 0.19% |
| POST | non_vote | `InstructionError/Custom(10)` | 37 | 0.18% |
| POST | non_vote | `InstructionError/Custom(1001)` | 36 | 0.18% |
| POST | non_vote | `InstructionError/Custom(6011)` | 34 | 0.17% |
| POST | non_vote | `InstructionError/Custom(6)` | 33 | 0.16% |
| POST | non_vote | `InstructionError/Custom(115)` | 30 | 0.15% |
| POST | non_vote | `InstructionError/Custom(16)` | 24 | 0.12% |
| POST | non_vote | `InstructionError/Custom(6022)` | 24 | 0.12% |
| POST | non_vote | `InstructionError/Custom(1279524879)` | 23 | 0.11% |
| POST | non_vote | `InstructionError/Custom(2290614273)` | 20 | 0.10% |
| POST | non_vote | `InstructionError/Custom(6008)` | 19 | 0.09% |
| POST | non_vote | `InstructionError/Custom(5459)` | 16 | 0.08% |
| POST | non_vote | `InstructionError/Custom(6012)` | 15 | 0.07% |
| POST | non_vote | `InstructionError/Custom(17)` | 14 | 0.07% |
| POST | non_vote | `InstructionError/Custom(3735929054)` | 14 | 0.07% |
| POST | non_vote | `InstructionError/ComputationalBudgetExceeded` | 13 | 0.06% |
| POST | non_vote | `InstructionError/Custom(3005)` | 13 | 0.06% |
| POST | non_vote | `InstructionError/IncorrectProgramId` | 13 | 0.06% |
| POST | non_vote | `InstructionError/PrivilegeEscalation` | 13 | 0.06% |
| POST | non_vote | `InstructionError/Custom(4)` | 12 | 0.06% |
| POST | non_vote | `InstructionError/Custom(38)` | 10 | 0.05% |
| POST | non_vote | `InstructionError/Custom(509)` | 10 | 0.05% |
| POST | non_vote | `InstructionError/Custom(6023)` | 10 | 0.05% |
| POST | non_vote | `InstructionError/Custom(30)` | 9 | 0.04% |
| POST | non_vote | `InstructionError/Custom(4919)` | 8 | 0.04% |
| POST | non_vote | `InstructionError/Custom(7015)` | 8 | 0.04% |
| POST | non_vote | `InstructionError/Custom(103)` | 7 | 0.03% |
| POST | non_vote | `InstructionError/Custom(4097)` | 7 | 0.03% |
| POST | non_vote | `InstructionError/Custom(175)` | 6 | 0.03% |
| POST | non_vote | `InstructionError/Custom(36865)` | 5 | 0.02% |
| POST | non_vote | `InstructionError/Custom(6015)` | 5 | 0.02% |
| POST | non_vote | `InstructionError/InvalidArgument` | 5 | 0.02% |
| POST | non_vote | `InstructionError/Custom(431136)` | 4 | 0.02% |
| POST | non_vote | `InstructionError/Custom(1006)` | 3 | 0.01% |
| POST | non_vote | `InstructionError/Custom(259)` | 3 | 0.01% |
| POST | non_vote | `InstructionError/Custom(42334)` | 3 | 0.01% |
| POST | non_vote | `InstructionError/Custom(6016)` | 3 | 0.01% |
| POST | non_vote | `InstructionError/Custom(6024)` | 3 | 0.01% |
| POST | non_vote | `InstructionError/Custom(6025)` | 3 | 0.01% |
| POST | non_vote | `InstructionError/Custom(6200)` | 3 | 0.01% |
| POST | non_vote | `InsufficientFundsForRent` | 3 | 0.01% |
| POST | non_vote | `InstructionError/Custom(12304)` | 2 | 0.01% |
| POST | non_vote | `InstructionError/Custom(1795162112)` | 2 | 0.01% |
| POST | non_vote | `InstructionError/Custom(1795162125)` | 2 | 0.01% |
| POST | non_vote | `InstructionError/Custom(2006)` | 2 | 0.01% |
| POST | non_vote | `InstructionError/Custom(44)` | 2 | 0.01% |
| POST | non_vote | `InstructionError/Custom(529)` | 2 | 0.01% |
| POST | non_vote | `InstructionError/Custom(6005)` | 2 | 0.01% |
| POST | non_vote | `InstructionError/Custom(6033)` | 2 | 0.01% |
| POST | non_vote | `InstructionError/Custom(6037)` | 2 | 0.01% |
| POST | non_vote | `InstructionError/Custom(6039)` | 2 | 0.01% |
| POST | non_vote | `InstructionError/Custom(6063)` | 2 | 0.01% |
| POST | non_vote | `InstructionError/Custom(7104)` | 2 | 0.01% |
| POST | non_vote | `InstructionError/Custom(7405)` | 2 | 0.01% |
| POST | non_vote | `InstructionError/IllegalOwner` | 2 | 0.01% |
| POST | non_vote | `InstructionError/AccountAlreadyInitialized` | 1 | 0.00% |
| POST | non_vote | `InstructionError/Custom(10012)` | 1 | 0.00% |
| POST | non_vote | `InstructionError/Custom(15999)` | 1 | 0.00% |
| POST | non_vote | `InstructionError/Custom(16648)` | 1 | 0.00% |
| POST | non_vote | `InstructionError/Custom(3735879681)` | 1 | 0.00% |
| POST | non_vote | `InstructionError/Custom(4098)` | 1 | 0.00% |
| POST | non_vote | `InstructionError/Custom(527)` | 1 | 0.00% |
| POST | non_vote | `InstructionError/Custom(8784)` | 1 | 0.00% |
| POST | non_vote | `InstructionError/Custom(9000)` | 1 | 0.00% |

Non-vote failure rate is `failed_non_vote / (successful_non_vote + failed_non_vote)`. The by-slot CSV also carries failed non-vote error categories per produced block. The JSON includes the five blocks with the most raw transactions and the five with the most failed non-vote transactions per side.

Custom error numbers are preserved as raw program error codes; this audit does not map them to DEX/program-specific meanings. The five blocks with the largest non-vote failure counts contain **11.90%** of PRE non-vote failures (slots 459652908, 459652882, 459652988, 459652883, 459652954) and **13.67%** of POST non-vote failures (slots 459653008, 459653044, 459653036, 459653046, 459653078).

| Raw-mean sensitivity | PRE mean | POST mean | PRE − POST | Direction |
|---|---:|---:|---:|---|
| all blocks | 975.56 | 437.63 | 537.92 | PASS |
| remove top 1 raw blocks per side | 969.88 | 427.02 | 542.86 | PASS |
| remove top 5 raw blocks per side | 950.49 | 408.30 | 542.19 | PASS |

The raw mean remains higher PRE than POST after excluding the largest one and largest five raw-count blocks per side: **True**. Medians, percentiles, trimmed means and per-block detail are in the JSON/CSV.

## QC and schema compatibility

- Source QC: **complete**; 256/256 requested slots, 244 produced blocks, 12 index-absent slots, 0 fetch errors; 173,485 transactions and 680,831 instructions.
- Manifest row counts and SHA-256 match all five Parquets. Per-slot transaction/status totals, contiguous indices, unique signatures, per-transaction instruction counts, and `program_ids_json`/instruction-table Vote Program presence all reconcile.
- **Partition check:** vote + non-vote + unclassified equals raw transactions in every produced block and each side.
- Parquet metadata is **1.0.0**; current `schemas.py` is **1.1.0**. The fields used are present. Original metadata was not edited; this version mismatch remains a provenance limitation.
- The fresh raw aggregate matched the existing pilot report: **True**.

## Reproduction and checksums

The raw/derived dataset is intentionally excluded from Git. After clone, place the same saved run at `research/solana/data/derived/epoch=1064/slot_range=459652872-459653127/run=20261113T163855900320Z`; verify its files with `research/solana/pipeline/evidence/m2-01/alpenglow-vote-decomposition/INPUT_SHA256SUMS.txt`. Then run from the existing E-backed `SolMEVBuilder` WSL distro:

```bash
apptainer exec --bind "$PWD:/repo" --pwd /repo --env PYTHONDONTWRITEBYTECODE=1 --env TMPDIR=/repo/research/solana/data/tmp "$PWD/research/solana/environment/build/solmev.sif" python /repo/research/solana/pipeline/evidence/m2-01/alpenglow-vote-decomposition/alpenglow_vote_decomposition.py
```

The tracked evidence package checksums are repository-relative and can be checked immediately after clone, from the repository root: `sha256sum -c research/solana/pipeline/evidence/m2-01/alpenglow-vote-decomposition/SHA256SUMS.txt`. `INPUT_SHA256SUMS.txt` works after the ignored source run is restored. No CAR/block/Parquet data is included in the tracked evidence folder.

## Research status and limitations

This measures legacy on-chain vote instructions, not off-chain Alpenglow consensus messages. The pilot uses the supplied handoff slot and 128-slot widths; it does not independently verify the protocol transition, approve the outcome/estimand/window, establish causality, or establish full Tier A. The non-vote group includes failed transactions and any known Vote Program management instructions. M2-01 and S-01 remain **Chờ kiểm chứng**; both M2-01 DoDs remain unchanged.
