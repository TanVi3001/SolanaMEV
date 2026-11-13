# M2-04 BAM status source audit — 2026-11-13

## Question

Can a public, reproducible source establish per-validator BAM connection histories around the e854 early-mainnet announcement, and what exactly does Jito's `is_bam_connected` history field measure?

## Primary-source semantics

Jito's [Validator History data-field documentation](https://www.jito.network/docs/stakenet/validator-history/data-fields/) says `client_type` is derived from gossip version information, while `is_bam_connected` is derived from the per-validator BAM connection rate reported by the Kobe API. The latter is a thresholded epoch measure: the current documented threshold is 0.90, but the threshold is configurable. The keeper reads the previous epoch's statistics and writes the flag to that epoch's history entry at about 10% progress in the following epoch.

This makes the two columns different signals and gives the BAM flag delayed/epoch-level timing. It is not an instantaneous connection event. A `1` records that the source rate met the configured threshold; a `0` records that it did not; missing/unset remains unknown. The docs do not provide a history of threshold configuration values.

The [StakeNet pull request #298](https://github.com/jito-foundation/stakenet/pull/298) added keeper metrics for known BAM statuses on 2026-05-27. [PR #308](https://github.com/jito-foundation/stakenet/pull/308), merged 2026-06-25, changed the keeper/CLI determination to use the BAM connection rate; its description gives 95% as an example threshold. [PR #314](https://github.com/jito-foundation/stakenet/pull/314), merged 2026-06-29, aligned the keeper's status-coverage metric with the previous epoch's field. These changes document measurement logic evolving in 2026; they do not prove the first on-chain write date, backfill missing epochs, or establish what threshold was used historically. The 95% example in PR #308 and the current 90% in the later docs reinforce the need to recover historical configuration before treating the bit as a stable rate threshold.

## Alternative public sources checked

| Source | Reproducibility and time range | What it can verify | Why it does not resolve e854 treatment |
| --- | --- | --- | --- |
| [StakeMap open archive](https://github.com/stakemap-sol/Solana-Stake-Pools-Research) | Public GitHub dataset; per-validator/per-epoch on-chain stake snapshots from e820 (July 2025) | Validator/stake-pool population and stake distribution | It is a stake archive, not a history of BAM connection rate or the Jito BAM status field. Jito pool membership is not a substitute for the connection measure. |
| [BAMservatory](https://rythagod.github.io/bamservatory/) and its [collector/archive project](https://github.com/RYthaGOD/bam-net) | Public snapshots of `/nodes`, `/validators`, and `/bam_stake` at about 60-second cadence from 2026-06-20 through 2026-11-12 | A recent BAM network/API series that can be recomputed from the published captures | It starts after e854 and is derived from the public BAM explorer API. Its own page says membership is cross-checked against Jito's Kobe API and is not independently derived. It is a recent corroboration source, not an independent 2025 treatment history. |

## Conclusion for M2-04 and S-01

The saved 3,711-account panel still has 0/3,711 direct BAM-status observations at e854. This is **unknown**, not evidence that all validators were disconnected. The earliest `client_type_id=6` label in the panel is one row at e832 with unknown direct BAM status; the targeted Kobe response confirms the software label only and does not expose the BAM bit. No independent public source located in this bounded audit supplies complete per-validator connection histories back to e854.

The current panel supports aggregate reporting where a direct BAM bit is present, but does not qualify treated/control cohorts or determine the network-wide treatment start. Before M2 collection windows are frozen, S-01 must either source historical BAM-rate/config data for the early period or approve a later, explicitly scoped treatment window and rule. Keep the BAM client label, thresholded connection flag, and BAM delegation eligibility as separate variables.

## Reproduction and scope

This is a source audit, not a bulk data collection. Sources were checked on 2026-11-13. No external dataset was downloaded, no vote-account identities were added, and no treatment date was inferred from missing values.
