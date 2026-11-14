# M2-06 DEX decoder coverage by observed pilot range

Pilot-only scan of registered DEX/curve instruction rows in 14 M2 ranges. Source range manifest SHA-256: `6d9498b70ae158be88d339d1e25064b7fb2d9d4b3377ba39bda8d9910e5d8f8e`.

## Decoder outcome summary by dataset role, protocol, and product

| Dataset role | Protocol | Product | Program role | Ranges | Candidate instructions | Decoded | Unsupported | Failed | Unknown | Out of scope | Decoded / candidates (%) |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| M2-01 Alpenglow bounded pilot (not full-epoch Tier A) | Meteora | DAMM v1 / Dynamic AMM | pool_venue | 1 | 54 | 0 | 54 | 0 | 0 | 0 | 0.000000 |
| M2-01 Alpenglow bounded pilot (not full-epoch Tier A) | Meteora | DAMM v2 / cp_amm | pool_venue | 1 | 2,496 | 0 | 2,496 | 0 | 0 | 0 | 0.000000 |
| M2-01 Alpenglow bounded pilot (not full-epoch Tier A) | Meteora | DLMM / lb_clmm | pool_venue | 1 | 6,679 | 0 | 6,679 | 0 | 0 | 0 | 0.000000 |
| M2-01 Alpenglow bounded pilot (not full-epoch Tier A) | Meteora | Dynamic Bonding Curve (DBC) | launchpad_curve | 1 | 52 | 0 | 52 | 0 | 0 | 0 | 0.000000 |
| M2-01 Alpenglow bounded pilot (not full-epoch Tier A) | Orca | Whirlpools | pool_venue | 1 | 2,723 | 0 | 2,723 | 0 | 0 | 0 | 0.000000 |
| M2-01 Alpenglow bounded pilot (not full-epoch Tier A) | Pump.fun | Bonding curve program | launchpad_curve | 1 | 17,692 | 0 | 17,692 | 0 | 0 | 0 | 0.000000 |
| M2-01 Alpenglow bounded pilot (not full-epoch Tier A) | Pump.fun | PumpSwap AMM | pool_venue | 1 | 28,981 | 0 | 28,981 | 0 | 0 | 0 | 0.000000 |
| M2-01 Alpenglow bounded pilot (not full-epoch Tier A) | Raydium | AMM v4 | pool_venue | 1 | 215 | 0 | 215 | 0 | 0 | 0 | 0.000000 |
| M2-01 Alpenglow bounded pilot (not full-epoch Tier A) | Raydium | CLMM | pool_venue | 1 | 1,761 | 0 | 1,761 | 0 | 0 | 0 | 0.000000 |
| M2-01 Alpenglow bounded pilot (not full-epoch Tier A) | Raydium | CPMM | pool_venue | 1 | 327 | 176 | 0 | 140 | 0 | 11 | 53.822630 |
| M2-01 Alpenglow bounded pilot (not full-epoch Tier A) | Raydium | LaunchLab | launchpad_curve | 1 | 6 | 0 | 6 | 0 | 0 | 0 | 0.000000 |
| M2-01 SIMD-0525 e1020 boundary pilot (not approved causal window) | Meteora | DAMM v1 / Dynamic AMM | pool_venue | 1 | 233 | 0 | 233 | 0 | 0 | 0 | 0.000000 |
| M2-01 SIMD-0525 e1020 boundary pilot (not approved causal window) | Meteora | DAMM v2 / cp_amm | pool_venue | 1 | 1,884 | 0 | 1,884 | 0 | 0 | 0 | 0.000000 |
| M2-01 SIMD-0525 e1020 boundary pilot (not approved causal window) | Meteora | DLMM / lb_clmm | pool_venue | 1 | 13,977 | 0 | 13,977 | 0 | 0 | 0 | 0.000000 |
| M2-01 SIMD-0525 e1020 boundary pilot (not approved causal window) | Meteora | Dynamic Bonding Curve (DBC) | launchpad_curve | 1 | 621 | 0 | 621 | 0 | 0 | 0 | 0.000000 |
| M2-01 SIMD-0525 e1020 boundary pilot (not approved causal window) | Orca | Whirlpools | pool_venue | 1 | 4,057 | 0 | 4,057 | 0 | 0 | 0 | 0.000000 |
| M2-01 SIMD-0525 e1020 boundary pilot (not approved causal window) | Pump.fun | Bonding curve program | launchpad_curve | 1 | 3,620 | 0 | 3,620 | 0 | 0 | 0 | 0.000000 |
| M2-01 SIMD-0525 e1020 boundary pilot (not approved causal window) | Pump.fun | PumpSwap AMM | pool_venue | 1 | 25,746 | 0 | 25,746 | 0 | 0 | 0 | 0.000000 |
| M2-01 SIMD-0525 e1020 boundary pilot (not approved causal window) | Raydium | AMM v4 | pool_venue | 1 | 563 | 0 | 563 | 0 | 0 | 0 | 0.000000 |
| M2-01 SIMD-0525 e1020 boundary pilot (not approved causal window) | Raydium | CLMM | pool_venue | 1 | 1,928 | 0 | 1,928 | 0 | 0 | 0 | 0.000000 |
| M2-01 SIMD-0525 e1020 boundary pilot (not approved causal window) | Raydium | CPMM | pool_venue | 1 | 86 | 73 | 0 | 11 | 0 | 2 | 84.883721 |
| M2-02 Tier-B boundary buffer pilot | Meteora | DAMM v1 / Dynamic AMM | pool_venue | 8 | 1,613 | 0 | 1,613 | 0 | 0 | 0 | 0.000000 |
| M2-02 Tier-B boundary buffer pilot | Meteora | DAMM v2 / cp_amm | pool_venue | 6 | 22,791 | 0 | 22,791 | 0 | 0 | 0 | 0.000000 |
| M2-02 Tier-B boundary buffer pilot | Meteora | DLMM / lb_clmm | pool_venue | 8 | 44,095 | 0 | 44,095 | 0 | 0 | 0 | 0.000000 |
| M2-02 Tier-B boundary buffer pilot | Meteora | Dynamic Bonding Curve (DBC) | launchpad_curve | 6 | 2,911 | 0 | 2,911 | 0 | 0 | 0 | 0.000000 |
| M2-02 Tier-B boundary buffer pilot | Orca | Whirlpools | pool_venue | 8 | 5,465 | 0 | 5,465 | 0 | 0 | 0 | 0.000000 |
| M2-02 Tier-B boundary buffer pilot | Pump.fun | Bonding curve program | launchpad_curve | 8 | 32,930 | 0 | 32,930 | 0 | 0 | 0 | 0.000000 |
| M2-02 Tier-B boundary buffer pilot | Pump.fun | PumpSwap AMM | pool_venue | 6 | 58,888 | 0 | 58,888 | 0 | 0 | 0 | 0.000000 |
| M2-02 Tier-B boundary buffer pilot | Raydium | AMM v4 | pool_venue | 8 | 30,898 | 0 | 30,898 | 0 | 0 | 0 | 0.000000 |
| M2-02 Tier-B boundary buffer pilot | Raydium | CLMM | pool_venue | 8 | 9,538 | 0 | 9,538 | 0 | 0 | 0 | 0.000000 |
| M2-02 Tier-B boundary buffer pilot | Raydium | CPMM | pool_venue | 8 | 1,197 | 860 | 0 | 266 | 4 | 67 | 71.846282 |
| M2-02 Tier-B boundary buffer pilot | Raydium | LaunchLab | launchpad_curve | 3 | 197 | 0 | 197 | 0 | 0 | 0 | 0.000000 |
| M2-02 Tier-B boundary buffer pilot | Raydium | Stable AMM | pool_venue | 4 | 36 | 0 | 36 | 0 | 0 | 0 | 0.000000 |
| M2-02 Tier-B sampled pilot | Meteora | DAMM v1 / Dynamic AMM | pool_venue | 4 | 820 | 0 | 820 | 0 | 0 | 0 | 0.000000 |
| M2-02 Tier-B sampled pilot | Meteora | DAMM v2 / cp_amm | pool_venue | 3 | 11,714 | 0 | 11,714 | 0 | 0 | 0 | 0.000000 |
| M2-02 Tier-B sampled pilot | Meteora | DLMM / lb_clmm | pool_venue | 4 | 19,186 | 0 | 19,186 | 0 | 0 | 0 | 0.000000 |
| M2-02 Tier-B sampled pilot | Meteora | Dynamic Bonding Curve (DBC) | launchpad_curve | 3 | 1,820 | 0 | 1,820 | 0 | 0 | 0 | 0.000000 |
| M2-02 Tier-B sampled pilot | Orca | Whirlpools | pool_venue | 4 | 2,672 | 0 | 2,672 | 0 | 0 | 0 | 0.000000 |
| M2-02 Tier-B sampled pilot | Pump.fun | Bonding curve program | launchpad_curve | 4 | 12,471 | 0 | 12,471 | 0 | 0 | 0 | 0.000000 |
| M2-02 Tier-B sampled pilot | Pump.fun | PumpSwap AMM | pool_venue | 3 | 29,091 | 0 | 29,091 | 0 | 0 | 0 | 0.000000 |
| M2-02 Tier-B sampled pilot | Raydium | AMM v4 | pool_venue | 4 | 13,801 | 0 | 13,801 | 0 | 0 | 0 | 0.000000 |
| M2-02 Tier-B sampled pilot | Raydium | CLMM | pool_venue | 4 | 4,707 | 0 | 4,707 | 0 | 0 | 0 | 0.000000 |
| M2-02 Tier-B sampled pilot | Raydium | CPMM | pool_venue | 4 | 795 | 414 | 0 | 246 | 77 | 58 | 52.075472 |
| M2-02 Tier-B sampled pilot | Raydium | LaunchLab | launchpad_curve | 2 | 140 | 0 | 140 | 0 | 0 | 0 | 0.000000 |
| M2-02 Tier-B sampled pilot | Raydium | Stable AMM | pool_venue | 2 | 21 | 0 | 21 | 0 | 0 | 0 | 0.000000 |

## Detail by epoch and slot range

| Dataset role | Epoch / range | DEX / product | Program role | Candidate instructions | Decoded | Unsupported / failed / unknown / out-of-scope | Decoded / candidates (%) | Decoded rows missing pool / input mint / output mint | Programs / decoded pools observed |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| M2-01 Alpenglow bounded pilot (not full-epoch Tier A) | 1064 / 459652872-459653127 | DAMM v1 / Dynamic AMM | pool_venue | 54 | 0 | 54 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-01 Alpenglow bounded pilot (not full-epoch Tier A) | 1064 / 459652872-459653127 | DAMM v2 / cp_amm | pool_venue | 2,496 | 0 | 2,496 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-01 Alpenglow bounded pilot (not full-epoch Tier A) | 1064 / 459652872-459653127 | DLMM / lb_clmm | pool_venue | 6,679 | 0 | 6,679 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-01 Alpenglow bounded pilot (not full-epoch Tier A) | 1064 / 459652872-459653127 | Dynamic Bonding Curve (DBC) | launchpad_curve | 52 | 0 | 52 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-01 Alpenglow bounded pilot (not full-epoch Tier A) | 1064 / 459652872-459653127 | Whirlpools | pool_venue | 2,723 | 0 | 2,723 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-01 Alpenglow bounded pilot (not full-epoch Tier A) | 1064 / 459652872-459653127 | Bonding curve program | launchpad_curve | 17,692 | 0 | 17,692 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-01 Alpenglow bounded pilot (not full-epoch Tier A) | 1064 / 459652872-459653127 | PumpSwap AMM | pool_venue | 28,981 | 0 | 28,981 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-01 Alpenglow bounded pilot (not full-epoch Tier A) | 1064 / 459652872-459653127 | AMM v4 | pool_venue | 215 | 0 | 215 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-01 Alpenglow bounded pilot (not full-epoch Tier A) | 1064 / 459652872-459653127 | CLMM | pool_venue | 1,761 | 0 | 1,761 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-01 Alpenglow bounded pilot (not full-epoch Tier A) | 1064 / 459652872-459653127 | CPMM | pool_venue | 327 | 176 | 0 / 140 / 0 / 11 | 53.82263 | 0 / 0 / 0 | 1 / 50 |
| M2-01 Alpenglow bounded pilot (not full-epoch Tier A) | 1064 / 459652872-459653127 | LaunchLab | launchpad_curve | 6 | 0 | 6 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-01 SIMD-0525 e1020 boundary pilot (not approved causal window) | 1020 / 440640000-440640127 | DAMM v1 / Dynamic AMM | pool_venue | 233 | 0 | 233 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-01 SIMD-0525 e1020 boundary pilot (not approved causal window) | 1020 / 440640000-440640127 | DAMM v2 / cp_amm | pool_venue | 1,884 | 0 | 1,884 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-01 SIMD-0525 e1020 boundary pilot (not approved causal window) | 1020 / 440640000-440640127 | DLMM / lb_clmm | pool_venue | 13,977 | 0 | 13,977 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-01 SIMD-0525 e1020 boundary pilot (not approved causal window) | 1020 / 440640000-440640127 | Dynamic Bonding Curve (DBC) | launchpad_curve | 621 | 0 | 621 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-01 SIMD-0525 e1020 boundary pilot (not approved causal window) | 1020 / 440640000-440640127 | Whirlpools | pool_venue | 4,057 | 0 | 4,057 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-01 SIMD-0525 e1020 boundary pilot (not approved causal window) | 1020 / 440640000-440640127 | Bonding curve program | launchpad_curve | 3,620 | 0 | 3,620 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-01 SIMD-0525 e1020 boundary pilot (not approved causal window) | 1020 / 440640000-440640127 | PumpSwap AMM | pool_venue | 25,746 | 0 | 25,746 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-01 SIMD-0525 e1020 boundary pilot (not approved causal window) | 1020 / 440640000-440640127 | AMM v4 | pool_venue | 563 | 0 | 563 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-01 SIMD-0525 e1020 boundary pilot (not approved causal window) | 1020 / 440640000-440640127 | CLMM | pool_venue | 1,928 | 0 | 1,928 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-01 SIMD-0525 e1020 boundary pilot (not approved causal window) | 1020 / 440640000-440640127 | CPMM | pool_venue | 86 | 73 | 0 / 11 / 0 / 2 | 84.883721 | 0 / 0 / 0 | 1 / 49 |
| M2-02 Tier-B boundary buffer pilot | 1000 / r-314790c42c186fda | DAMM v1 / Dynamic AMM | pool_venue | 9 | 0 | 9 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 1000 / r-314790c42c186fda | DAMM v2 / cp_amm | pool_venue | 6,343 | 0 | 6,343 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 1000 / r-314790c42c186fda | DLMM / lb_clmm | pool_venue | 1,644 | 0 | 1,644 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 1000 / r-314790c42c186fda | Dynamic Bonding Curve (DBC) | launchpad_curve | 693 | 0 | 693 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 1000 / r-314790c42c186fda | Whirlpools | pool_venue | 192 | 0 | 192 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 1000 / r-314790c42c186fda | Bonding curve program | launchpad_curve | 14,988 | 0 | 14,988 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 1000 / r-314790c42c186fda | PumpSwap AMM | pool_venue | 8,008 | 0 | 8,008 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 1000 / r-314790c42c186fda | AMM v4 | pool_venue | 97 | 0 | 97 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 1000 / r-314790c42c186fda | CLMM | pool_venue | 254 | 0 | 254 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 1000 / r-314790c42c186fda | CPMM | pool_venue | 88 | 31 | 0 / 48 / 0 / 9 | 35.227273 | 0 / 0 / 0 | 1 / 18 |
| M2-02 Tier-B boundary buffer pilot | 1000 / r-d310518406025826 | DAMM v1 / Dynamic AMM | pool_venue | 18 | 0 | 18 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 1000 / r-d310518406025826 | DAMM v2 / cp_amm | pool_venue | 6,224 | 0 | 6,224 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 1000 / r-d310518406025826 | DLMM / lb_clmm | pool_venue | 1,790 | 0 | 1,790 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 1000 / r-d310518406025826 | Dynamic Bonding Curve (DBC) | launchpad_curve | 1,052 | 0 | 1,052 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 1000 / r-d310518406025826 | Whirlpools | pool_venue | 366 | 0 | 366 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 1000 / r-d310518406025826 | Bonding curve program | launchpad_curve | 6,558 | 0 | 6,558 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 1000 / r-d310518406025826 | PumpSwap AMM | pool_venue | 9,450 | 0 | 9,450 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 1000 / r-d310518406025826 | AMM v4 | pool_venue | 73 | 0 | 73 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 1000 / r-d310518406025826 | CLMM | pool_venue | 392 | 0 | 392 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 1000 / r-d310518406025826 | CPMM | pool_venue | 77 | 27 | 0 / 42 / 0 / 8 | 35.064935 | 0 / 0 / 0 | 1 / 20 |
| M2-02 Tier-B boundary buffer pilot | 741 / r-0532870b9e4dc290 | DAMM v1 / Dynamic AMM | pool_venue | 338 | 0 | 338 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 741 / r-0532870b9e4dc290 | DLMM / lb_clmm | pool_venue | 17,563 | 0 | 17,563 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 741 / r-0532870b9e4dc290 | Whirlpools | pool_venue | 1,167 | 0 | 1,167 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 741 / r-0532870b9e4dc290 | Bonding curve program | launchpad_curve | 2,063 | 0 | 2,063 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 741 / r-0532870b9e4dc290 | AMM v4 | pool_venue | 15,208 | 0 | 15,208 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 741 / r-0532870b9e4dc290 | CLMM | pool_venue | 1,874 | 0 | 1,874 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 741 / r-0532870b9e4dc290 | CPMM | pool_venue | 237 | 159 | 0 / 78 / 0 / 0 | 67.088608 | 0 / 0 / 0 | 1 / 54 |
| M2-02 Tier-B boundary buffer pilot | 741 / r-0532870b9e4dc290 | Stable AMM | pool_venue | 9 | 0 | 9 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 741 / r-6eb63b1ce0c92e9a | DAMM v1 / Dynamic AMM | pool_venue | 1,082 | 0 | 1,082 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 741 / r-6eb63b1ce0c92e9a | DLMM / lb_clmm | pool_venue | 16,333 | 0 | 16,333 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 741 / r-6eb63b1ce0c92e9a | Whirlpools | pool_venue | 1,457 | 0 | 1,457 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 741 / r-6eb63b1ce0c92e9a | Bonding curve program | launchpad_curve | 2,834 | 0 | 2,834 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 741 / r-6eb63b1ce0c92e9a | AMM v4 | pool_venue | 14,498 | 0 | 14,498 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 741 / r-6eb63b1ce0c92e9a | CLMM | pool_venue | 1,688 | 0 | 1,688 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 741 / r-6eb63b1ce0c92e9a | CPMM | pool_venue | 223 | 218 | 0 / 3 / 1 / 1 | 97.757848 | 0 / 0 / 0 | 1 / 51 |
| M2-02 Tier-B boundary buffer pilot | 741 / r-6eb63b1ce0c92e9a | Stable AMM | pool_venue | 4 | 0 | 4 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 835 / r-4449455a751181e9 | DAMM v1 / Dynamic AMM | pool_venue | 53 | 0 | 53 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 835 / r-4449455a751181e9 | DAMM v2 / cp_amm | pool_venue | 212 | 0 | 212 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 835 / r-4449455a751181e9 | DLMM / lb_clmm | pool_venue | 2,263 | 0 | 2,263 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 835 / r-4449455a751181e9 | Dynamic Bonding Curve (DBC) | launchpad_curve | 30 | 0 | 30 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 835 / r-4449455a751181e9 | Whirlpools | pool_venue | 1,207 | 0 | 1,207 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 835 / r-4449455a751181e9 | Bonding curve program | launchpad_curve | 1,145 | 0 | 1,145 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 835 / r-4449455a751181e9 | PumpSwap AMM | pool_venue | 11,412 | 0 | 11,412 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 835 / r-4449455a751181e9 | AMM v4 | pool_venue | 319 | 0 | 319 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 835 / r-4449455a751181e9 | CLMM | pool_venue | 2,015 | 0 | 2,015 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 835 / r-4449455a751181e9 | CPMM | pool_venue | 221 | 135 | 0 / 64 / 3 / 19 | 61.085973 | 0 / 0 / 0 | 1 / 71 |
| M2-02 Tier-B boundary buffer pilot | 835 / r-4449455a751181e9 | LaunchLab | launchpad_curve | 76 | 0 | 76 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 835 / r-4449455a751181e9 | Stable AMM | pool_venue | 10 | 0 | 10 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 835 / r-b8350721271e73ba | DAMM v1 / Dynamic AMM | pool_venue | 33 | 0 | 33 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 835 / r-b8350721271e73ba | DAMM v2 / cp_amm | pool_venue | 160 | 0 | 160 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 835 / r-b8350721271e73ba | DLMM / lb_clmm | pool_venue | 1,424 | 0 | 1,424 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 835 / r-b8350721271e73ba | Dynamic Bonding Curve (DBC) | launchpad_curve | 50 | 0 | 50 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 835 / r-b8350721271e73ba | Whirlpools | pool_venue | 366 | 0 | 366 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 835 / r-b8350721271e73ba | Bonding curve program | launchpad_curve | 1,618 | 0 | 1,618 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 835 / r-b8350721271e73ba | PumpSwap AMM | pool_venue | 11,043 | 0 | 11,043 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 835 / r-b8350721271e73ba | AMM v4 | pool_venue | 256 | 0 | 256 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 835 / r-b8350721271e73ba | CLMM | pool_venue | 1,829 | 0 | 1,829 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 835 / r-b8350721271e73ba | CPMM | pool_venue | 188 | 148 | 0 / 21 / 0 / 19 | 78.723404 | 0 / 0 / 0 | 1 / 90 |
| M2-02 Tier-B boundary buffer pilot | 835 / r-b8350721271e73ba | LaunchLab | launchpad_curve | 76 | 0 | 76 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 835 / r-b8350721271e73ba | Stable AMM | pool_venue | 13 | 0 | 13 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 911 / r-529782743282a759 | DAMM v1 / Dynamic AMM | pool_venue | 29 | 0 | 29 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 911 / r-529782743282a759 | DAMM v2 / cp_amm | pool_venue | 5,055 | 0 | 5,055 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 911 / r-529782743282a759 | DLMM / lb_clmm | pool_venue | 1,833 | 0 | 1,833 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 911 / r-529782743282a759 | Dynamic Bonding Curve (DBC) | launchpad_curve | 505 | 0 | 505 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 911 / r-529782743282a759 | Whirlpools | pool_venue | 309 | 0 | 309 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 911 / r-529782743282a759 | Bonding curve program | launchpad_curve | 1,384 | 0 | 1,384 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 911 / r-529782743282a759 | PumpSwap AMM | pool_venue | 8,976 | 0 | 8,976 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 911 / r-529782743282a759 | AMM v4 | pool_venue | 201 | 0 | 201 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 911 / r-529782743282a759 | CLMM | pool_venue | 752 | 0 | 752 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 911 / r-529782743282a759 | CPMM | pool_venue | 71 | 60 | 0 / 3 / 0 / 8 | 84.507042 | 0 / 0 / 0 | 1 / 34 |
| M2-02 Tier-B boundary buffer pilot | 911 / r-e6efa54ba455af48 | DAMM v1 / Dynamic AMM | pool_venue | 51 | 0 | 51 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 911 / r-e6efa54ba455af48 | DAMM v2 / cp_amm | pool_venue | 4,797 | 0 | 4,797 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 911 / r-e6efa54ba455af48 | DLMM / lb_clmm | pool_venue | 1,245 | 0 | 1,245 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 911 / r-e6efa54ba455af48 | Dynamic Bonding Curve (DBC) | launchpad_curve | 581 | 0 | 581 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 911 / r-e6efa54ba455af48 | Whirlpools | pool_venue | 401 | 0 | 401 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 911 / r-e6efa54ba455af48 | Bonding curve program | launchpad_curve | 2,340 | 0 | 2,340 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 911 / r-e6efa54ba455af48 | PumpSwap AMM | pool_venue | 9,999 | 0 | 9,999 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 911 / r-e6efa54ba455af48 | AMM v4 | pool_venue | 246 | 0 | 246 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 911 / r-e6efa54ba455af48 | CLMM | pool_venue | 734 | 0 | 734 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B boundary buffer pilot | 911 / r-e6efa54ba455af48 | CPMM | pool_venue | 92 | 82 | 0 / 7 / 0 / 3 | 89.130435 | 0 / 0 / 0 | 1 / 42 |
| M2-02 Tier-B boundary buffer pilot | 911 / r-e6efa54ba455af48 | LaunchLab | launchpad_curve | 45 | 0 | 45 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B sampled pilot | 1000 / r-3fa8be6ac445af7d | DAMM v1 / Dynamic AMM | pool_venue | 14 | 0 | 14 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B sampled pilot | 1000 / r-3fa8be6ac445af7d | DAMM v2 / cp_amm | pool_venue | 6,548 | 0 | 6,548 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B sampled pilot | 1000 / r-3fa8be6ac445af7d | DLMM / lb_clmm | pool_venue | 2,352 | 0 | 2,352 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B sampled pilot | 1000 / r-3fa8be6ac445af7d | Dynamic Bonding Curve (DBC) | launchpad_curve | 1,157 | 0 | 1,157 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B sampled pilot | 1000 / r-3fa8be6ac445af7d | Whirlpools | pool_venue | 517 | 0 | 517 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B sampled pilot | 1000 / r-3fa8be6ac445af7d | Bonding curve program | launchpad_curve | 6,782 | 0 | 6,782 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B sampled pilot | 1000 / r-3fa8be6ac445af7d | PumpSwap AMM | pool_venue | 8,723 | 0 | 8,723 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B sampled pilot | 1000 / r-3fa8be6ac445af7d | AMM v4 | pool_venue | 82 | 0 | 82 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B sampled pilot | 1000 / r-3fa8be6ac445af7d | CLMM | pool_venue | 814 | 0 | 814 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B sampled pilot | 1000 / r-3fa8be6ac445af7d | CPMM | pool_venue | 70 | 29 | 0 / 26 / 0 / 15 | 41.428571 | 0 / 0 / 0 | 1 / 18 |
| M2-02 Tier-B sampled pilot | 741 / r-26ceeeb3a9ce2bd2 | DAMM v1 / Dynamic AMM | pool_venue | 729 | 0 | 729 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B sampled pilot | 741 / r-26ceeeb3a9ce2bd2 | DLMM / lb_clmm | pool_venue | 14,579 | 0 | 14,579 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B sampled pilot | 741 / r-26ceeeb3a9ce2bd2 | Whirlpools | pool_venue | 1,622 | 0 | 1,622 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B sampled pilot | 741 / r-26ceeeb3a9ce2bd2 | Bonding curve program | launchpad_curve | 2,865 | 0 | 2,865 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B sampled pilot | 741 / r-26ceeeb3a9ce2bd2 | AMM v4 | pool_venue | 13,185 | 0 | 13,185 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B sampled pilot | 741 / r-26ceeeb3a9ce2bd2 | CLMM | pool_venue | 1,498 | 0 | 1,498 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B sampled pilot | 741 / r-26ceeeb3a9ce2bd2 | CPMM | pool_venue | 201 | 178 | 0 / 19 / 0 / 4 | 88.557214 | 0 / 0 / 0 | 1 / 53 |
| M2-02 Tier-B sampled pilot | 741 / r-26ceeeb3a9ce2bd2 | Stable AMM | pool_venue | 7 | 0 | 7 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B sampled pilot | 835 / r-3c1d3c9450a33629 | DAMM v1 / Dynamic AMM | pool_venue | 42 | 0 | 42 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B sampled pilot | 835 / r-3c1d3c9450a33629 | DAMM v2 / cp_amm | pool_venue | 224 | 0 | 224 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B sampled pilot | 835 / r-3c1d3c9450a33629 | DLMM / lb_clmm | pool_venue | 1,323 | 0 | 1,323 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B sampled pilot | 835 / r-3c1d3c9450a33629 | Dynamic Bonding Curve (DBC) | launchpad_curve | 57 | 0 | 57 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B sampled pilot | 835 / r-3c1d3c9450a33629 | Whirlpools | pool_venue | 263 | 0 | 263 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B sampled pilot | 835 / r-3c1d3c9450a33629 | Bonding curve program | launchpad_curve | 1,122 | 0 | 1,122 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B sampled pilot | 835 / r-3c1d3c9450a33629 | PumpSwap AMM | pool_venue | 11,040 | 0 | 11,040 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B sampled pilot | 835 / r-3c1d3c9450a33629 | AMM v4 | pool_venue | 310 | 0 | 310 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B sampled pilot | 835 / r-3c1d3c9450a33629 | CLMM | pool_venue | 1,662 | 0 | 1,662 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B sampled pilot | 835 / r-3c1d3c9450a33629 | CPMM | pool_venue | 446 | 158 | 0 / 182 / 77 / 29 | 35.426009 | 0 / 0 / 0 | 1 / 72 |
| M2-02 Tier-B sampled pilot | 835 / r-3c1d3c9450a33629 | LaunchLab | launchpad_curve | 80 | 0 | 80 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B sampled pilot | 835 / r-3c1d3c9450a33629 | Stable AMM | pool_venue | 14 | 0 | 14 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B sampled pilot | 911 / r-91445573e488786a | DAMM v1 / Dynamic AMM | pool_venue | 35 | 0 | 35 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B sampled pilot | 911 / r-91445573e488786a | DAMM v2 / cp_amm | pool_venue | 4,942 | 0 | 4,942 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B sampled pilot | 911 / r-91445573e488786a | DLMM / lb_clmm | pool_venue | 932 | 0 | 932 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B sampled pilot | 911 / r-91445573e488786a | Dynamic Bonding Curve (DBC) | launchpad_curve | 606 | 0 | 606 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B sampled pilot | 911 / r-91445573e488786a | Whirlpools | pool_venue | 270 | 0 | 270 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B sampled pilot | 911 / r-91445573e488786a | Bonding curve program | launchpad_curve | 1,702 | 0 | 1,702 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B sampled pilot | 911 / r-91445573e488786a | PumpSwap AMM | pool_venue | 9,328 | 0 | 9,328 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B sampled pilot | 911 / r-91445573e488786a | AMM v4 | pool_venue | 224 | 0 | 224 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B sampled pilot | 911 / r-91445573e488786a | CLMM | pool_venue | 733 | 0 | 733 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |
| M2-02 Tier-B sampled pilot | 911 / r-91445573e488786a | CPMM | pool_venue | 78 | 49 | 0 / 19 / 0 / 10 | 62.820513 | 0 / 0 / 0 | 1 / 33 |
| M2-02 Tier-B sampled pilot | 911 / r-91445573e488786a | LaunchLab | launchpad_curve | 60 | 0 | 60 / 0 / 0 / 0 | 0.0 | 0 / 0 / 0 | 1 / 0 |

Decode yield is decoded registered instruction candidates divided by all registered candidate instructions in these saved ranges. It is not a share of all Solana swaps or the DEX/pool universe. The boundary buffers are displayed separately and must not be included in the Tier-B sample denominator.

The pool denominator is incomplete, so these rows do not establish protocol-wide or network-wide DEX coverage. Unsupported, failed, unknown, and out-of-scope rows remain distinct. Public RPC spot checks are not a Dune comparison; the account has no Dune query export.
