# Research Design Approval v1

**Record state:** Draft for recording technical choices; not approved. BAM, SIMD-0525 slot-time, and Alpenglow remain in scope together. No research question is removed or narrowed. Each selected option remains null until the research group/GVHD records its choice.

**Purpose:** Set out the design and data decisions needed to prepare M2 for the complete proposal: RQ1 detection/fingerprinting, RQ2 causal analysis of BAM + all four SIMD-0525 steps + Alpenglow, and RQ3 counterfactual replay. This is a decision sheet, not a new administrative approval gate and not authorization for full collection.

## Source and evidence boundary

The proposal available in the workspace and the Drive-readable copy both state the same study title and RQ1–RQ3. The local file is ../Paper/Solana_paper/14 - SolanaMEV.pdf (SHA-256 0f2da64542d7f505b890a40c2c5e0dfe924a248cc7448832391ff4321768789e, 330,572 bytes). The connected Drive copy is named 14 - SolanaMEV.pdf (188,809 bytes). Their sizes differ, so they are not claimed to be byte-identical. The exact filename 14 - SolanaMEV(3).pdf was not found in the project workspace, and an exact-name connected Drive search returned only the un-suffixed 14 - SolanaMEV.pdf. If the (3) suffix identifies a later substantive revision, its contents still need version-level comparison before the sheet can be finalized.

../todo.docx is the task source (SHA-256 3e6d475ab6fd42c94f40111d0c9d7cf8c3a849030be4f9a27878e302ef45143c). Its requirements retained here include the 40-epoch 10% clustered Tier-B sample, all three RQ families, the Alpenglow epoch 1056–1072 event study, and RQ3 replay data. Neither source is stored in Git.

The verified protocol timeline is research/solana/validation/protocol-timeline-20261113.json (SHA-256 555b3ed73040054de6d3e9738f01456e2e268c32152c6645e3f3059904bb7423). The existing window proposal and independent audit are cited as evidence of candidate calculations, not approval: proposal JSON SHA-256 e2a4f99c81c08d874ba3ac55b9fd609c5c77e50b6e7f1640c555a34161e25df5; independent canonical audit SHA-256 05a5a37aa822246b56195b0c39bd06948d06205fa95b7a192d59ef5d22c70124.

## Fixed research scope

| Question | Scope retained from the proposal | M2 data must preserve |
|---|---|---|
| RQ1 | Measure same-slot, cross-slot and evasive sandwiching and memecoin sniping beyond Jito bundles; assess concentration by bot/operator/leader and whether learned fingerprints generalize better than heuristics. | Ordered transactions, slot and leader identifiers, program/account references, token-balance deltas, success/error and fee/tip fields, DEX/pool identity, cross-slot buffers, and provenance. The proposal’s 40–48 epoch evaluation frame and the Todo’s 40-epoch clustered 10% sample are different coverage descriptions; do not call the sample full-frame coverage. |
| RQ2 | Estimate the effects of BAM, the four SIMD-0525 slot-time reductions and Alpenglow on sandwich rate, sniping latency and tip/priority-fee distributions, using leader assignment only after its identifying assumptions are checked. | The full three-intervention panel, four distinct slot-time effect boundaries, leader assignment and produced-block status, validator-level BAM exposure with missingness, retail/bot split, time-varying controls and event-time provenance. |
| RQ3 | Compare R0 observed order with R1 random ordering, R2 short batch auctions, R3 leader-reputation penalty and R4 multiple concurrent proposers, for static and adaptive attackers. | Actual ordering/status, token amounts, pool/vault identity and pre-slot reserves for supported constant-product pools and bonding curves, plus fees, slippage/failure and slot-time fields. M2 prepares these inputs; it does not perform the RQ3 replay. |

## Verified protocol facts versus candidate research designs

| Intervention | Verified fact | Candidate design from the proposal/Todo | Current decision state |
|---|---|---|---|
| BAM | Jito announced early mainnet on 2025-09-25. This is not a network-wide treatment date. In the checked survivor panel, e854 has 699/699 BAM status unknown; 552 client labels are observed. The is_bam_connected signal is delayed and threshold-derived, not an instantaneous connection timestamp. | Staggered DiD keyed to independently observed validator-level adoption; not-yet-treated controls; leader and epoch effects; report retail separately. | Treatment start, exposure rule, cohort coverage and event windows are UNKNOWN/BLOCKED. Do not assign e854 as treated or use unknown status as control. selected_option: null. |
| SIMD-0525 | Finalized feature-account evidence verifies the gate/effect boundaries below. The four effects are global changes, not four validator adoption cohorts. | Dose-response over five slot durations (400, 350, 300, 250, 200 ms); candidate adjacent full-epoch comparisons can be reported separately if retained. | Boundaries verified; model, estimand, windows and outcome denominator remain unselected. selected_option: null. |
| Alpenglow | Gate at slot 459,648,000; genesis block at 459,652,999; consensus handoff starts at slot 459,653,000, 5,000 slots after the gate. | Todo specifies an event study for epochs 1056–1072 with relative epoch −1 as reference and only the 200 ms slot-time regime. The existing e1063/e1064 pair and 256-slot handoff pilot are feasibility options, not replacements for that window. | The e1064 epoch contains a mixed gate-to-handoff interval. Whether to model its treated-slot share, exclude it from clean epoch comparisons, or estimate a separate slot-boundary contrast is unresolved. selected_option: null. |

### SIMD-0525 effect boundaries

| Slot duration after effect | Gate epoch / slot | Effect epoch / slot | Candidate adjacent full epochs (not approved) |
|---:|---|---|---|
| 350 ms | e1019 / 440,208,000 | e1020 / 440,640,000 | e1019 → e1020 |
| 300 ms | e1023 / 441,936,000 | e1024 / 442,368,000 | e1023 → e1024 |
| 250 ms | e1036 / 447,552,000 | e1037 / 447,984,000 | e1036 → e1037 |
| 200 ms | e1052 / 454,464,000 | e1053 / 454,896,000 | e1052 → e1053 |

These are verified effect boundaries. The adjacent-epoch pairs are candidate windows only; the project has not approved a causal estimand from them.

## Per-intervention decision matrices

### BAM

| Field | Draft decision record |
|---|---|
| Research question | RQ2: how validator adoption of BAM changes sandwich rate, sniping latency and tip/priority-fee distributions. BAM stays in scope even though current exposure evidence is inadequate. |
| Pre/post window | No actual adoption-based pre/post window can yet be set. e854 is an announcement-era candidate only. The Todo’s overall observation horizon is 2025-02 through 2026-11; a DiD event-time window must be anchored on a verified first-treated epoch for each validator. |
| Observational unit | Candidate treatment unit: validator × epoch. Candidate outcome panel: leader × epoch, linked to the leader’s verified BAM status. Whether to use validator-epoch or leader-epoch as the primary estimation unit is unresolved. |
| Outcomes and denominator | Proposal outcomes: sandwich events per 10,000 swaps, first-slot sniping share/latency, and distributions of tip and CU/priority price. Decide exact eligible-swap denominator, event definition, fee summary and all-versus-retail split before estimation. |
| Horizon | Candidate project frame 2025-02 to 2026-11, with relative time around each validator’s verified adoption. This is not an adopted window. |
| Exclusions | Do not classify the 2025-09-25 announcement or e854 as treatment. Keep unknown BAM status as unknown, not untreated/control. Report panel attrition and do not generalize a survivor-only panel to all validators. |
| Confounders and missingness | Global slot-time steps, Alpenglow, Firedancer/client changes, stake and validator composition, SOL price/volatility, launchpad/token activity, volume, private order flow, bots selecting leaders, and delayed/thresholded status measurement. Adoption-time coverage is missing. |
| Data present / missing | Jito announcement and API/client-label probes exist; the checked e854 panel has 0 observed statuses of 699 and 552 client labels. The first observed status in the survivor panel at e964 is not network-wide adoption. Historical validator-level treatment timing and representative coverage are missing. |
| Feasibility / inference limit | BAM causal estimation is BLOCKED by exposure timing and coverage. Descriptive client labels or eligibility are not substitutes for connection/adoption. No causal result is supported. |
| selected_option | null — retain staggered-DiD as the proposal’s candidate design; no treatment rule/window has been approved or selected. |

### SIMD-0525 slot-time

| Field | Draft decision record |
|---|---|
| Research question | RQ2: how the four global reductions affect sandwich rate, sniping latency and tip/priority-fee distributions; preserve all four steps and the 400 ms baseline. |
| Pre/post window | Verified effect epochs: e1020, e1024, e1037 and e1053. The current proposal’s adjacent pairs are e1019/e1020, e1023/e1024, e1036/e1037 and e1052/e1053. The Todo’s primary method is a five-level dose-response; whether paired contrasts are secondary diagnostics is unresolved. |
| Observational unit | Candidate leader × epoch panel, as in the Todo’s causal analysis. Transaction/episode-level event records feed the numerator; unit-level choice and clustering remain to be finalized. |
| Outcomes and denominator | Sandwiches per 10,000 eligible swaps; first-slot sniping rate/latency; tip and CU/priority-fee distributions. Define swap eligibility, failed-swap treatment, and all-versus-retail split before analysis. |
| Horizon | Four separate effect boundaries, embedded in the Todo’s five-duration dose-response. Full windows, bandwidth around each event and overlap rules are unresolved. Do not pool four transitions as one intervention without a declared model. |
| Exclusions | Preserve all four changes. Do not silently drop failed transactions, missing slots or unsupported DEX groups; report each coverage gap. Separate Alpenglow’s 200 ms-period observations from the earlier slot-time transitions. |
| Confounders and missingness | Market/volume/volatility, token launches, validator and leader composition, Firedancer adoption, bot leader selection, archive missingness, schedule gaps, and time trends. Global treatment means leader assignment is not assumed to eliminate time confounding. |
| Data present / missing | Six focal-epoch CAR metadata/index preflights cover e854, e1020, e1024, e1037, e1053 and e1064; these are not full CAR/Parquet data. The proposed pre-epochs e1019/e1023/e1036/e1052 have not all passed the same M2-01 preflight. e1020/e1024 leader mappings are missing. Full Tier A/B outcomes are absent. |
| Feasibility / inference limit | Gate/effect dates are verified, but full outcome data, a complete leader join and approved analysis windows are not. Candidate one-epoch contrasts alone would not establish a causal effect. |
| selected_option | null — preserve the five-level dose-response and all four milestone effects in the candidate design; the primary model/window choice remains open. |

### Alpenglow

| Field | Draft decision record |
|---|---|
| Research question | RQ2: Alpenglow’s effect on sandwich rate, sniping latency and tip/priority-fee distributions. The study remains the Todo’s event study, not an Alpenglow-only replacement for the full research question. |
| Pre/post window | Todo candidate: epochs 1056–1072, reference relative epoch −1 (e1063), within the 200 ms slot-time regime. The earlier e1063/e1064 pair is a separate candidate in the window proposal. The 256-slot pilot [459652872, 459653128) is only a boundary-feasibility sample. |
| Observational unit | Candidate event-study unit: leader × epoch. The within-e1064 pilot is slot/block-level and must not be pooled into the epoch event study as if it were the same estimand. |
| Outcomes and denominator | Same predeclared RQ2 outcomes: sandwich per 10,000 eligible swaps, first-slot sniping latency/share, tip and CU/priority-fee distributions. Raw transaction count per produced block is a QC measure, not an MEV outcome. |
| Horizon | 1056–1072 inclusive per Todo; reference e1063. This 17-epoch design is broader than the currently preflighted six focal epochs. |
| Exclusions | Handle e1064 explicitly because its first 5,000 slots are after the feature gate but before consensus handoff. Candidate handling options are (a) model the within-epoch post-handoff share, (b) exclude e1064 from clean epoch-level treatment contrasts and report it separately, or (c) a separate slot-boundary design. None is selected. Preserve the exact handoff at 459,653,000. |
| Confounders and missingness | Concurrent consensus/network/client changes, token launch cycles, market volume/volatility, transaction composition and vote removal, schema changes, archive completeness, leader mapping, and unequal pre/post observation. |
| Data present / missing | Existing 128-requested-slot-per-side pilot indicates raw tx/produced block 975.556 → 437.633 (−55.140%); vote-bearing 649.879 → 0; non-vote 325.677 → 437.633 (+34.376%); non-vote failure 23.078% → 39.140%. This is descriptive, not causal. The frozen Tier-B sample selects only e1059, e1060, e1070 and e1072 from the 17 epochs 1056–1072; the other 13 are not selected, and no full event-window Parquet exists. |
| Feasibility / inference limit | Feasibility is demonstrated for a bounded handoff pilot only. The raw-count fall is largely explained by vote-bearing transactions disappearing in that pilot, while non-vote transactions increase; this neither establishes an Alpenglow effect nor identifies other causes. Full event-study inference is not currently feasible from the collected data. |
| selected_option | null — retain the 1056–1072 event study as the proposal’s specified candidate; decide treatment-epoch handling and whether the handoff pilot remains a separate secondary analysis. |

## M2 coverage crosswalk and unresolved design decisions

| M2 input | Current evidence | Gap for full RQ1–RQ3 |
|---|---|---|
| M2-01 Tier A | Six focal epochs passed metadata/index preflight; bounded pilots exist. No full Tier-A dataset or full-window completeness report exists. | Collect the exact approved windows for BAM, each slot step and Alpenglow. The needed adjacent pre-epochs are not covered by the six focal-epoch list; the full Alpenglow 1056–1072 window is much broader than the existing e1064 pilot. Do not infer a smaller window from the storage estimate. |
| M2-02 Tier B | Seed 20261113 and 40-epoch manifest are frozen; 10% clustered sample within selected epochs, with 64-slot buffers; only a bounded 768-slot pilot was collected. The selected random epochs include four from e1056–e1072. | No full 40-epoch Parquet. Four sampled event-study epochs do not provide all 17 Alpenglow event times. Keep the existing seed/manifest; any extra coverage must be an explicit scope-preserving supplement, not a silent reroll. |
| M2-03 leader map | Full e1064 ValidBlocks pagination audit is PASS; three epoch schedules are mapped. | e1020/e1024 vintage-correct leader assignments remain missing; e1064 ValidBlocks vs Old Faithful delta remains 590 and unresolved. |
| M2-06 QC / RQ3 data | Pilot QC is repeatable; current decoded examples are limited to Raydium CPMM candidates. | No full Tier A/B denominator, broad DEX/pool coverage, or complete pool-state inputs for replay. Public RPC checks are not Dune results. |

Technical choices to record before freezing executable collection windows:

1. BAM exposure source and first-treated rule for each validator, control eligibility, and how to report unknown/attrited validators. The announcement date cannot substitute.
2. Primary RQ2 analysis unit and outcome definitions, denominators, failed-transaction policy, retail split and clustering.
3. How the five-level slot-time dose-response relates to four step-specific contrasts; retain all four milestones.
4. Alpenglow event-study handling for mixed epoch e1064 and the exact relationship between the 1056–1072 event study and the separate handoff pilot.
5. How M2 Tier-A windows and the frozen Tier-B sample provide enough coverage for all three RQs without reducing the Todo’s 40-epoch and 1056–1072 requirements.
6. The minimum DEX/pool and pre-slot reserve coverage to support RQ1 labels and RQ3 replay; retain unsupported groups as measured missingness.

These are substantive analysis inputs, not a new administrative process. Until the choices are recorded, selected_option remains null and full-collection jobs must not be generated from a guessed window. No scope change is proposed.

## Evidence and reproduction boundary

Existing S-01 proposal generator/auditor and independent checks passed on 2026-11-14; they are not rerun here. M2-01/M2-02 pilots and M2-03 pagination checks are cited as existing evidence and are not rerun. This sheet was prepared by offline review of the source documents and current committed reports; no CAR, RPC, HPC, Drive upload or full collection was used.

GitHub HEAD at review: 25d7e3cf393560ddbeea4a55fbefccc08f644b07. This document adds a scope-preserving decision record; it does not modify the prior 2026-11-14 proposal or change S-01/M2 status.
