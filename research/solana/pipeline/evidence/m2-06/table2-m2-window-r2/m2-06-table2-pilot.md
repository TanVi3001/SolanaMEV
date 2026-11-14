# Table 2 — QC summary of available ranges (bounded pilots)

This is a pilot-only descriptive table. It does not represent complete Tier-A/Tier-B coverage or the Solana network.

Source quality-by-range manifest SHA-256: `6d9498b70ae158be88d339d1e25064b7fb2d9d4b3377ba39bda8d9910e5d8f8e`.

| Dataset role / scope | Pipeline / decoder | Ranges | Slots req./processed | Blocks present | Skipped / fetch errors | Transactions / instructions | Candidates / decoded swaps | Unsupported / failed / unknown / out-of-scope | QC errors / duplicate signatures | Parquet files verified | Block presence in range (%) | Decoded / candidates (%) | Provenance |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| M1-03 pilot baseline (not M2 Tier A/B) | faithful-cli v0.7.34; manifest schema 1.0.0 | 1 | 2,000/2,000 | 1,988 | 12/0 | 2,369,349/7,864,175 | 524,728/1,319 | 522,931/400/4/74 | 0/0 | 5 | 99.4 | 0.251368 | pass |
| M2-01 Alpenglow bounded pilot (not full-epoch Tier A) | faithful-cli v0.7.34; manifest schema 1.0.0 | 1 | 256/256 | 244 | 12/0 | 173,485/680,831 | 60,986/176 | 60,659/140/0/11 | 0/0 | 5 | 95.3125 | 0.288591 | original_digest_discrepancy_erratum_verified |
| M2-01 SIMD-0525 e1020 boundary pilot (not approved causal window) | faithful-cli v0.7.34; solmev-run-pilot/1.1.0; schema 1.1.0 | 1 | 128/128 | 128 | 0/0 | 187,917/869,898 | 52,715/73 | 52,629/11/0/2 | 0/0 | 5 | 100.0 | 0.138481 | pass |
| M2-02 Tier-B sampled pilot | faithful-cli v0.7.34; solmev-run-pilot/1.1.0; schema 1.1.0 | 4 | 256/256 | 249 | 7/0 | 355,532/1,194,810 | 97,238/414 | 96,443/246/77/58 | 0/0 | 20 | 97.265625 | 0.425759 | pass |
| M2-02 Tier-B boundary buffer pilot | faithful-cli v0.7.34; solmev-run-pilot/1.1.0; schema 1.1.0 | 8 | 512/512 | 512 | 0/0 | 757,046/2,554,040 | 210,559/860 | 209,362/266/4/67 | 0/0 | 40 | 100.0 | 0.408437 | pass |

Missingness is shown as skipped slot-index entries and fetch errors within each requested range; it is not a network-wide downtime estimate. The decoded/candidate percentage is decoder yield on registered candidate instructions, not DEX/pool-universe coverage. Candidate instructions are not swaps unless decoded.

DEX/pool-universe coverage is not assessed because a complete program/pool denominator is unavailable. Dune is view-only and has no query export; no Dune comparison is reported.
