# Point-by-Point Response to Reviewer Feedback (Round 2 Revision: `v2.1.5-tdsc` → `v2.3.1-tdsc`)

We thank the reviewer for an extraordinarily thorough, line-by-line technical audit of both the manuscript and the underlying artifact repository. Every single one of the 20 methodological, statistical, replay, and artifact points raised in the review has been addressed through new locked verification scripts (`v3`), re-run counterfactual replays, updated figures/tables, and precise text revisions—while keeping all **34 pre-frozen `CODE.sha256` scripts (`8` core RQ2 + `26` supplementary) 100% unmodified**.

Below we map each comment to the exact code/data fix, new verified numbers, and updated manuscript locations.

---

## 1. RQ3 Counterfactual Replay: Draw Parity, Copy-Fee Accounting, Common-Sample Loss, and Stress Tests

### 1.1 Selection-vs.-Evaluation Draw Parity & Exact R4 Copy-Fee Formula (`replay/m6_replay_v3.py`)
- **Concern:** Earlier `m6_replay_v2.py` reused the same random draw set for attacker strategy selection and evaluation, used an approximate R4 copy-fee count, omitted deterministic round-robin R4 merge, and reported `R2 400ms` as highest without paired CIs across spam rules.
- **Fix & Verified Results:** We built and ran `research/solana/replay/m6_replay_v3.py` (`17m53s`, exit 0; locked output `research/solana/validation/evidence/v3-20261228/rq3_replay_v3_results.json`) with:
  1. **Out-of-sample evaluation draws (`30` selection + `30` independent evaluation draws)** for every randomized rule.
  2. **Exact R4 copy-fee accounting** ($2 c_{\text{att}} + 2(k-1) c_{\text{other}}$) and both **shuffled** and **deterministic round-robin** R4 merge rules across all `R2` (`50/100/200/400 ms`) and `R4` (`k = 2, 4, 8`) configurations.
  3. **Common-sample victim-loss reductions** (restricted to victims executing under both R0 and the candidate rule) and full victim execution transitions (`both_exec`, `r0_only_exec`, `rule_only_exec`, `neither_exec`).
  4. **Explicit-limit-only failure rates** for Scenario C (where `554/2,684` non-victim ordinary swaps lack decoded limits).
  5. **Paired attacker-bootstrap 95% CIs** across the leading spam-exposed rules and slot-clustered CIs.
- **Key Numbers (Updated in Abstract, Sec. I, Sec. V-B, Sec. VI-D, Tables VIII & IX, Sec. VII-A, Sec. VIII):**
  - **Scenario B (`n = 1,265`, R0 `173.02 SOL`):** Single-copy `R1 76.2%` (`comm 75.5%`), `R4 k=8` `72.9%` shuffled / `75.3%` det. (`comm 72.1% / 74.6%`), `R2 50–400ms` `18.1%–38.9%` (`comm 17.2%–37.8%`). Under causal spam: `R1 38.4%` (`comm 36.1%`, fail `13.07%`), `R4 k=8` `33.7%` shuf. / `35.8%` det. (`comm 31.4% / 33.6%`, fail `13.12% / 12.89%`), `R2 400ms` `38.9%` (`comm 37.8%`, fail `11.57%`).
  - **Honest Paired CIs (ALL straddle zero):** Scenario B `R2_400ms − R1_spam = +0.48 pp [-9.48, +10.46]`, `R2_400ms − R4_k8_shuf = +5.11 pp [-1.61, +12.28]`, `R2_400ms − R4_k8_det = +3.02 pp [-5.28, +11.48]`; Scenario C `-1.17 pp [-10.30, +9.12]`, `+2.32 pp [-5.45, +11.66]`, `+1.68 pp [-5.38, +10.31]`. We removed every over-claim of a strict spam-era winner and now state that spam-era losses are statistically indistinguishable among R1, R4 MCP, and 400-ms FBA.
  - **R3 aligned to adaptive R0 denominator:** `31.1%` static / `6.0%` evasion (Sc. B); `32.4%` / `6.2%` (Sc. C).

### 1.2 Dataset Structure, CLMM Exclusion, Router-Inferred Limits, Real `slot t+1` Flow, Terminal-Price Drift, and Hindsight
- **Dataset, CLMM Pricing, Router-Inferred Limits, & Joint Multi-Case `(pool, slot)` Replay (`m6_replay_v3.py`, `m6_replay_v3_joint_audit.py`):**
  - `1,265` SOL cases span `1,190` distinct `(pool, slot)` pairs (`56` multi-case pairs containing `131` co-occurring cases, i.e., `75` excess overlapping cases) and `1,507` victim observations across `1,486` distinct signatures. Deduplicating to `1,190` unique `(pool, slot)` pairs preserves all rule rankings within `1.9 pp`.
  - **Joint multi-case `(pool, slot)` replay (`rq3_joint_multicase_v3.json`):** Replaying all `56` multi-case `(pool, slot)` pairs (`131` co-occurring cases) simultaneously inside a single shared AMM pool state (removing all co-occurring attackers jointly for $q_0^{\text{joint}}$ and counting each of the `1,479` distinct non-attacker victims once) yields `joint R0 = 170.80 SOL` (Sc. B) / `165.06 SOL` (Sc. C) and preserves every rule ranking within `2.4 pp`: Sc. B `R1 single 75.8% (-0.86 pp)`, `R1 spam 36.5% (-1.41 pp)`, `R2 400ms 40.2% (+1.39 pp)`, `R4 k=8 shuf./det. spam 33.0%/34.7% (-2.16/-0.92 pp)`; Sc. C `R1 spam 37.6% (-0.88 pp)`, `R2 400ms 38.9% (+2.44 pp)`, `R4 k=8 shuf./det. 34.0%/35.1% (-1.49/-0.07 pp)`.
  - **2 CLMM cases pricing:** Slots `328913639` (`AFyk9mqw...`, `max_error = 8.25e-5`) and `336991520` (`D48jTW6y...`, `max_error = 2.63e-5`) passed vault-balance constant-product reconstruction because within a single active tick interval CLMM pricing is locally constant-product with relative output residual $\le 8.25 \times 10^{-5}$; excluding both (`1,263` / `1,228` cases) shifts every reduction by `< 0.2 pp`.
  - **Router-inferred limits (`556` swaps: `211` victim, `345` other):** Excluding all router-inferred victim cases leaves `1,081` Scenario B cases (`R1 spam 37.1%`, `R2 400ms 37.6%`, `R4 k=8 shuf. 31.9%`) and **`1,060` Scenario C cases (`R0 = 144.40 SOL`: `R1 spam 37.0%`, `R2 400ms 35.3%` — matching the reviewer's independent `35.3%` figure identically — and `R4 k=8 shuf. 33.1%`)**.
- **Real `slot t+1` continuation (`jobs/hpc_v3/hpc_v3_rq1_patch.py`, with real `limits.json`):** Replaying observed `slot t+1` swaps on the `637` Scenario B cases with follow-on flow shifts R2 400-ms reduction from `38.9%` (`comm 37.8%`) to `42.2%` (`comm 40.4%`) if exit executes after `t+1` flow and `38.4%` (`comm 37.0%`) if batched with `t+1` flow (Scenario C: `36.4% → 40.1% / 36.1%`).
- **Exogenous terminal-price drift (`m6_replay_v3.py`):** Adverse `-2%` drift raises genuine protection (`77.3%` raw / `77.2%` common-sample, `1,395` both-executing victims), whereas favorable `+2%` drift induces `α = 8×` front-running causing `1,050` victim slippage failures (`394` both-executing victims, so raw reduction rises to `75.9%` while common-sample reduction drops to `34.7%`).
- **Dense 101-point `[0, 16]` scale-grid audit & Solana 12M-CU hot-vault write-lock audit (`replay/m6_replay_v3_grid_cu_audit.py`, locked in `v3-20261228/rq3_grid_cu_audit_v3.json`):**
  - Expanding the 11-point scale grid to a 101-point dense superset over `[0, 16]` shifts R0 attacker profit by only `+4.05%` (`128.81 → 134.02 SOL`, with `2.1%–4.0%` of cases selecting $\alpha > 8$) and changes every rule's reduction by at most `2.25 pp` (`R1 single -0.12 pp`, `R4 k=8 single -0.01 pp`, `R1 spam +0.77 pp` to `39.1%`, `R4 k=8 shuf./det. spam +0.50/+0.93 pp` to `34.2%/36.8%`, `R2 400ms -2.25 pp` to `36.6%`).
  - Enforcing Solana's protocol-level `12M CU/slot` per-writable-account lock cap on the hot AMM pool vault across `100k–300k CU/swap` (`40–120` max pool swaps/slot; existing pool swaps median `1`, p90 `9`, max `58`) shows realistic write-lock caps do **not** prevent spam erosion (`100k–150k CU/swap`: R1 `38.3%–38.4%`, R4 `k=8` `34.8%–36.7%`; even `200k–300k CU/swap` binding `36.8%–44.1%` of cases leaves R1 at `41.1%–41.3%` and R4 `k=8` at `36.2%–37.9%`), because just `16` total copies/slot (well inside `12M CU`) already erode R1 to `45.9%` and R4 `k=8` to `38.1%–39.4%`.
- **Hindsight check (`m6_replay_v3.py`):** Choosing a fixed spam policy on the earlier half of cases (`n = 632`) and evaluating on the later half (`n = 633`) shifts reductions by `<1 pp` (`-0.90 pp` R1, `+0.83 pp` R4 `k=8`).

---

## 2. RQ1 Detection, Lemma 1, Mod-64 Balance, and Short-Span Jito Controls

### 2.1 Lemma 1 Boundary Truncation, Unbroken Multi-Thousand-Slot Slicing & Mod-64 Shifted Grids (`jobs/hpc_v3/hpc_v3_rq1.py`, `validation/rq1_tier_a_p09_p10_audit.py`)
- **Concern:** Lemma 1 did not state the run-merging boundary condition; `mod 64` sampling needed verification against periodic slot effects (including shifted grids without cluster-edge truncation); Algorithm 1 and `net_profit()` needed tightening.
- **Fix & Verified Results (Sec. IV-A, Sec. IV-C, Sec. VI-B; locked JSONs `hpc_v3_rq1.json` & `rq1_tier_a_p09_p10_v3.json`):**
  - Restated Lemma 1 conditionally (run-history isolation across the cluster start boundary) and verified empirically via two complementary audits:
    1. **16-slot prefix truncation across `4,546` sampled clusters (`hpc_v3_rq1.py`):** Evaluates the 32-slot common interior (`32/48 = 66.7%` of the 48-slot interior, naturally retaining `186/323` exploratory, `942/1,364` early, and `98/169` sampled confirmatory interior cases, or `1,226/1,856 = 66.1%` pooled) with **`0 / 1,226` divergent detections (`0.00%`)**.
    2. **Complete unbroken multi-thousand-slot Tier A ranges vs. 64-slot slicing (`rq1_tier_a_p09_p10_audit.py`):** Across all **39 complete unbroken Tier A ranges (`20,609,742` swaps, `178,932` inner slots, spans `2,000–5,000` slots, median `5,000`)**, running Algorithm 1 on the unbroken ranges versus slicing into independent 64-slot clusters produces **`0 / 298`** divergences at `shift = 0` (`2,773` clusters) and **`0 / 1,165` (`0.00%`; `0` omitted, `0` spurious)** across all four shifts `{0, 8, 16, 32}` (`11,096` sliced clusters total).
  - Verified `mod 64` uniformity without cluster-edge truncation on the same 39 unbroken Tier A ranges (`395` inner strict-rule cases):
    - **8-bin `mod 64` chi-square test** (proportional to swap volume across `[0..7]`, ..., `[56..63]`): **`\chi^2 = 7.72`, `df = 7`, `p = 0.357`** (boundary bins `0..7` at `1.92` and `56..63` at `1.72` per `10^5` swaps sit cleanly inside the interior bin range `1.52–2.29`).
    - **Paired boundary (`0..7, 56..63`) vs. interior (`8..55`) across 39 unbroken ranges:** `1.66` vs. `1.93` per `10^5` swaps (`t = -1.27`, **`p = 0.210`**), alongside the 4,546-cluster balance checks (`p = 0.112–0.815` swaps/slot, `p >= 0.820` `log10` fee, `p = 0.052–0.806` strict-rule rate).
    - **Shifted 64-slot cluster grids (`shift ∈ {8, 16, 32}` vs. `shift = 0`):** Strict-rule rates are statistically indistinguishable across all shifts (`1.86`, `1.76`, and `1.94` vs. `1.92` per `10^5` swaps; all paired `p >= 0.153`, with `shift = 32` placing `0..7, 56..63` dead-center at `p = 0.826`, swaps/slot `p = 0.056`, `log10` fee `p = 0.082`).
  - Aligned Algorithm 1 explicitly to adjacent runs, qualified `net_profit()`, and removed unqualified "lower bound" language in Sec. IV-C and Sec. VII-B.

### 2.2 Short-Span ($\le 4$ tx) Distinct-Pool Jito Bundle Control & 40-Case Blinded Adjudication (`jobs/hpc_v3/hpc_v3_rq1_patch.py`, `blind_shortspan_40_results.json`)
- **Concern:** Comparing same-slot adjacent sandwiches (`57.3%`) only against distant controls (`0.0%`) could partly reflect transaction proximity; requested equally short candidate and control triples, preferably with blinded adjudication.
- **Fix & Verified Results (Sec. VI-B):**
  1. **Automated Jito short-span control (`180` distinct pools):** Audited `180` short-span ($\le 4$ transactions, median span `3`, IQR `2–4`) same-slot non-sandwich triplets strictly capped at **1 control per pool** (`180/180` pool-matched to early-sample attack pools across `178` distinct slots; median pool activity `6.0` swaps/slot, IQR `4–10`, mean `8.06`; `hpc_v3_jito_short_controls_v2.csv`). Only **`57 / 180` (`31.7%`, Fisher $p < 10^{-9}$)** share a single Jito bundle across all three legs (vs. `781 / 1,364 = 57.3%` for strict sandwiches; `78` no bundle, `43` separate bundles, `2` adjacent-pair only), confirming strong bundle enrichment beyond proximity alone.

| Control Stratum (`hpc_v3_jito_short_controls_v2.csv`) | Triplets ($N$) | Distinct Pools | Pool-Matched | Slot-Pool Swaps (Med. [IQR]) | All-3 Same Jito Bundle |
| --- | ---: | ---: | ---: | :---: | ---: |
| `tx_span = 2` (adjacent non-sandwich) | 80 | 80 | 80 (100%) | 5 [3, 7] | 56 / 80 (70.0%) |
| `tx_span = 3` | 49 | 49 | 49 (100%) | 7 [5, 12] | 1 / 49 (2.0%) |
| `tx_span = 4` | 51 | 51 | 51 (100%) | 7 [5, 12] | 0 / 51 (0.0%) |
| **Pooled short-span controls ($\le 4$ tx)** | **180** | **180** | **180 (100%)** | **6 [4, 10]** | **57 / 180 (31.7%)** |

     *Note:* Because `56/80` (`70.0%`) of exact `tx_span = 2` non-sandwich triplets still co-land in a single multi-tx Jito bundle, bundle co-membership alone cannot separate sandwiches from benign adjacent bundled swaps at `tx_span = 2`—which directly motivates our blinded dual-annotator evaluation below.
  2. **Blinded 2-annotator adjudication (`tx_span = 2`, 40 cases):** Two independent annotators inspected 40 exact `tx_span = 2` triplets (`20` strict-rule cases + `20` short-span non-sandwich controls; locked in `v3-20261228/blind_shortspan_40_results.json`) using only Solscan TX1–TX3 links on a three-label pre-adjudication scale (`1`/`0`/`?`) with detector labels and Jito bundles hidden. Before adjudication, inter-annotator agreement is **`38/40` (`95.0%`, 3-class Cohen's $\kappa = 0.902$, 95% CI `0.761–1.000`)** and **`38/39` (`97.4%`, binary $\kappa = 0.949$, 95% CI `0.836–1.000`)** on decided cases (excluding 1 `?`-flagged reverse-direction sell–sell–buy case, `BLIND_13`); both annotators unanimously rejected **`20/20` (`0` FP)** short-span controls (`38/40` for Annotator 1, `40/40` for Annotator 2 against the hidden key).

---

## 3. RQ2 Causal Identification, BAM Diagnostics, Rambachan–Roth, Fig. 3, and SIMD-0525 Robustness

### 3.1 BAM Identifying Sample, Disconnect Rate, Exposure Denominator, and Planned Epoch-Only Check (`jobs/hpc_v3/hpc_v3_rq2.py`)
- **Fix & Verified Results (Sec. V-A, Sec. VI-C):**
  - Explicitly reported the **`75,608` identifying turns from `216` leaders** (within `103,066` eligible turns).
  - Audited BAM persistence: **`467 / 475` (`98.3%`)** ever-BAM validators disconnect for at least one subsequent epoch, and **`4,743 / 34,491` (`13.75%`)** post-first panel turns are off-BAM—explaining why FE Poisson uses active turn-level treatment $D_{\ell e}$ while CS-DiD / Sun–Abraham IW estimate intent-to-treat cohort adoption.
  - Confirmed per-scheduled-turn FE Poisson (`-9.89%`, 95% CI `-36.44%` to `+27.77%`, `p = 0.559`; boot `-41.62%` to `+28.03%`) matches per-executed-swap (`-8.54%`, `p = 0.626`), and reported the planned epoch-only sensitivity (**`+0.35%`**).
  - Narrowed Proposition 1 to active-turn conditional independence and fixed Conclusion wording (`-4.1%`, narrowing the lower 95% endpoint from `-36.1%` to `-30.9%`).

### 3.2 True Rambachan–Roth Joint-Covariance FLCI, `g-1` / Balanced-Panel Diagnostics, and Upgraded 3-Panel Fig. 3
- **Fix & Verified Results (Sec. V-A, Sec. VI-C, Fig. 3):**
  - Replaced scalar plug-in sensitivity with **true Rambachan–Roth [31] relative-magnitude FLCIs** using the full joint 999-bootstrap covariance matrix across BOTH:
    1. **Short post-horizon `[0, 23]` (equal weights, `hpc_v3_rq2.py`, `post_est = +0.150`, joint SE `0.408`):** all bounds straddle zero (`Mbar=0.5`: `[-0.82, +1.12]`; `Mbar=1.0`: `[-1.10, +1.40]`, joint boot `[-4.54, +4.80]`; `Mbar=1.5`: `[-1.39, +1.69]`; `Mbar=2.0`: `[-1.69, +1.98]`).
    2. **Full post-horizon `[0, 125]` CS-DiD swap-weighted (`causal/rq2_rr_full_horizon_v3.py`, locked in `rq2_rr_full_horizon_v3.json`, `post_est = -0.216` matching Table VII `-0.22` identically, joint SE `0.394`, effective post-step horizon `9.22` bins):** all bounds straddle zero (`Mbar=0.5`: `[-1.94, +1.50]`, jboot `[-8.60, +8.36]`; `Mbar=1.0`: `[-3.01, +2.58]`, jboot `[-16.94, +16.50]`; `Mbar=1.5`: `[-4.08, +3.65]`; `Mbar=2.0`: `[-5.15, +4.72]`). Full-horizon equal weights (`-0.275`, `Mbar=1.0` FLCI `[-3.51, +2.96]`) and canonical `g-1` CS-DiD weights (`+0.374`, `Mbar=1.0` FLCI `[-8.11, +8.86]`) likewise straddle zero at every $\bar{M}$.
  - Disclosed `g-1` substitution (`29` exact, `28` substituted last pre-period, `6` dropped) and balanced 54-cohort ATT (`+0.28` per `10^5` swaps), AND implemented the **textbook saturated cohort$\times$relative-time-bin TWFE Sun–Abraham (2021) IW regression** (`causal/rq2_sun_abraham_reg_v3.py`, `34,530` validator–epoch cells, `499` validator-clustered bootstraps; locked in `rq2_sun_abraham_reg_v3.json`):
    - **Unweighted textbook OLS + empirical validator-cell IW share:** `[-24, -1]` ref yields **`-0.36`** equal-bin (`95% CI [-1.30, +0.49]`, `p = 0.404`) and **`-0.28`** share-weighted (`[-1.11, +0.47]`, `p = 0.458`); canonical `[-6, -1]` ref yields **`+0.54`** (`[-0.51, +1.58]`, `p = 0.323`).
    - **Swap-weighted WLS + empirical swap IW share:** `[-24, -1]` ref yields **`-0.47`** (`[-1.08, +0.12]`, `p = 0.131`) and **`-0.40`** share-weighted (`[-0.99, +0.13]`, `p = 0.188`); `[-6, -1]` ref yields **`-0.36`** (`[-1.28, +0.54]`, `p = 0.447`).
    - **Compositional-mix evolution:** Contributing cohorts taper from `59` cohorts / `446` validators in `[0, 23]` (mean cohort `1014.7`, pre-BAM strict rate `1.255/10^5`) to `16` earliest-adopting cohorts / `315` validators in `[96, 125]` (mean cohort `975.8`, pre-BAM rate `1.138/10^5`, mean turns `124.2` vs. `113.8`). All 8 regression specifications confirm the null.
  - Rebuilt **Fig. 3** (`paper/figures/fig3_rq2_bam.pdf`) as a clean 3-panel IEEE figure: (a) zoomed `[-4, 6.2]` with `clip_on=True` (zero CI bleed) and 6 truncated low-cohort bins explicitly marked, (b) full unclipped 95% CI `[-21, 6.8]` with matching `Gap (per 10^5)` y-label, and (c) edge-aligned `n_cohorts` bar chart; moved the code-style suptitle into the Figure 3 caption.

### 3.3 SIMD-0525 Fitted Associations, HAC/Calendar-Time/Local Robustness, and DEX+LP Multi-Sig Audit
- **Fix & Verified Results (Abstract, Sec. I, Sec. V-A, Sec. VI-C, Sec. VII, Sec. VIII):**
  - Reframed SIMD-0525 claims consistently as **fitted dose-response associations** (not causal identification without an untreated control).
  - Verified both slopes under **Newey–West HAC lags 0/3/6/12** (`priority_share` `-0.96 pp`, all `p <= 0.046`, lag-6 `p = 0.033`; `failed_share` `-7.25 pp`, all `p <= 0.00002`), **calendar-time HAC** (`-1.34 pp`, `p = 0.012`; `-7.60 pp`, `p = 0.0001`), **length-5 moving-block bootstrap** (`[-2.15, -0.08]`, `[-11.74, -3.84]`), and **local `±3 / ±5`-epoch windows** (`-0.16 / -0.64 pp` and `-2.02 / -2.31 pp`).
  - Audited **`3,605` raw Solana blocks across `14` epochs covering ALL FOUR SIMD-0525 transitions and Alpenglow** (`causal/rq2_simd_multisig_4steps_v3.py`, locked in `rq2_simd_multisig_4steps_v3.json`: `3,157` local blocks + `448` live Old Faithful boundary blocks across `1023/1024`, `1036/1037`, `1052/1053`, and `1063`, zero failed blocks; `1,297,543` non-vote, `681,822` `compact_dex_mode`, and `525,265` DEX+LP registry txs):

| Boundary Transition | `dex_lp_registry` Bias Pre → Post ($\Delta$ pp) | `compact_dex_mode` Bias Pre → Post ($\Delta$ pp) | `all_nonvote` $\Delta$ pp | Observed SIMD Priority-Fee Step (Table/Text) |
| --- | :---: | :---: | ---: | ---: |
| Step 1: `1019 → 1020` | $+1.298 \to +1.031$ (**$-0.267$**) | $+2.628 \to +2.393$ (**$-0.235$**) | $-1.569$ | $-0.52$ pp ($p_{\text{Holm}}=0.234$) |
| Step 2: `1023 → 1024` | $+0.499 \to +0.390$ (**$-0.109$**) | $+1.065 \to +1.116$ (**$+0.051$**) | $+0.070$ | **$-2.08$ pp ($p_{\text{Holm}}=0.0005$)** |
| Step 3: `1036 → 1037` | $+0.955 \to +0.569$ (**$-0.386$**) | $+1.817 \to +1.354$ (**$-0.463$**) | $-0.257$ | $+0.79$ pp ($p_{\text{Holm}}=0.375$) |
| Step 4: `1052 → 1053` | $+0.346 \to +0.546$ (**$+0.200$**) | $+2.333 \to +4.492$ (**$+2.159$**) | $+2.217$ | **$-1.75$ pp ($p_{\text{Holm}}=0.0005$)** |
| **Mean across 4 SIMD steps** | **$-0.141$ pp** (max $|\Delta| = 0.386$) | **$+0.378$ pp** (opposite sign!) | **$+0.115$ pp** | **$-0.92$ pp/50ms ($p_{\text{Holm}}=0.003$)** |
| Alpenglow: `1063 → 1064` | $+0.492 \to +0.187$ ($-0.305$) | $+1.298 \to +0.846$ ($-0.452$) | $-0.294$ | $-0.81$ pp ($p_{\text{Holm}}=0.344$) |

    This definitively proves multi-signature drift cannot account for the $-0.92$ pp/50ms priority-fee association (on the exact `compact_dex_mode` population entering Eq. (4), bias actually moves in the *opposite* direction at both significant priority-fee transitions `1024` and `1053` and on average across all four steps).

---

## 4. RQ4 Wallet Recognition: Tie-Fixed AP, Holm Multiplicity, In-Fold Scaling, 2×2 Ablation, and Proposed Models on `otherbot`/`highfee`

### 4.1 Tie-Fixed AP, Fold Reuse, Wallet-Weighted Chance, In-Fold Scaling, and Holm Multiplicity (`jobs/hpc_v3/hpc_v3_rq4.py`)
- **Fix & Verified Results (Sec. IV-D, Sec. VI-E, Table X):**
  - Declared `W-hit@1` as primary metric and labeled Zheng et al. [10] and SandWatch GNN [19] explicitly as **adaptations**.
  - Fixed AP tie handling (tie-aware weighted AP) and reported exact score-tie frequencies (`0.14%` ensemble, `0.22%` `gbdt_ctx` vs. `16.18%` Zheng GBDT), negative-window fold reuse (`334 / 59,384 = 0.56%`), and wallet-weighted chance (`4.793%` `std`, `5.35%` `hard`).
  - Verified **within-fold z-score scaling** (`std`: `89.4% W / 76.1% S / 0.739 raw / 0.826 softmax`; `hard`: `77.0% / 61.1% / 0.558 / 0.684`) matches pooled scaling to `<0.004`.
  - Reported **Holm multiplicity correction across the 20-test family**: on `std`, `GBDT+ctx+Hybrid` retains Holm significance (`p = 0.020`) over SandWatch GNN on 4/5 metrics and over Zheng RF/GBDT on AUPRC (`p <= 0.028`), while its smaller edges over `gbdt_ctx` are nominal (`Holm p = 0.144–0.168`); on `hard`, it retains Holm `p <= 0.022` over `gbdt_ctx` (softmax AUPRC), Zheng RF (4/5 metrics), Zheng GBDT (S-hit@1, softmax AUPRC), and SandWatch GNN (S-hit@1, raw & softmax AUPRC).
  - Clarified `89.4%` in Conclusion as average within-wallet 1-vs-20 hit@1 (not a population-wide scan).

### 4.2 2×2 Learner × Feature Cross & Proposed Models on `otherbot` / `highfee` (`Table XI`)
- **Fix & Verified Results (Sec. VI-E, Table XI):**
  - Full 2×2 cross on `otherbot`: `rf_32feat` (`82.4% W [78.5, 86.2]`, `46.2% S`, `0.485 AP`) and `rf_zheng` (`82.7% [79.0, 86.5]`, `46.2%`, `0.480`) both outperform `gbdt_32feat` (`76.2%`, `38.5%`, `0.424`) and `gbdt_zheng` (`76.6%`, `38.8%`, `0.418`) — proving the gain comes from the Random Forest learner, not from dropping slot-position features.
  - **Proposed `gbdt_ctx`, nested `Hybrid`, and `GBDT+ctx+Hybrid` on exact Table XI `otherbot` & `highfee` (`fingerprint/rq4_otherbot_leakfree_v3.py`, locked in `v3-20261228/rq4_otherbot_leakfree_v3.json`):**
    - Matching frozen `m5v2_t2_botneg.py` verbatim (`2,996` sets, `330` unseen wallets; wallet-level `otherbot` sampling, per-range `q90` & `act_bin >= 2` for `highfee`), we audited `flip_same_pool` firing rates on exact Table XI `otherbot` and confirmed **zero leakage** (`31.98%` of positives vs. `31.92%` of negatives, `0.06 pp` diff).
    - On **`otherbot` (unmasked, exact Table XI):** `gbdt_ctx` lifts GBDT to `81.4% W-hit@1 [77.7, 85.2]` (`44.3% S-hit@1`, `0.477 AP`, rank `3.79`); nested `Hybrid` achieves the **highest W-hit@1 (`83.5% [80.0, 87.0]`, `46.2% S-hit@1`, `0.461 AP`)** overtaking both `RF (32 feat.)` (`82.4%`) and `Zheng et al. RF` (`82.7%`); and **`GBDT+ctx+Hybrid`** achieves `83.2% W-hit@1 [79.7, 86.9]` (in-fold `83.2%`), the **highest S-hit@1 (`46.3%` pooled / `46.6%` in-fold)**, tied-best mean rank (`3.65` / `3.64` in-fold), and `0.483 AP`.
    - **Flip-masked ablation (`otherbot_mask_flip`, dropping `flip_same_pool` & `p_w_flip`):** `GBDT+ctx+Hybrid` shifts by only `-0.2 pp` to `83.0% W-hit@1 [79.4, 86.7]`, `45.7% S-hit@1`, `0.479 AP` (`83.0% / 45.9% / 0.475` in-fold), confirming zero round-trip leakage.
    - On **`highfee` (exact Table XI):** `gbdt_ctx` achieves `98.7% W-hit@1 [98.0, 99.2]` (`90.6% S-hit@1`, `0.920 AP`), nested `Hybrid` achieves `98.9% [98.2, 99.4]` (`91.3% S`, `0.921 AP`), and **`GBDT+ctx+Hybrid`** leads every metric at **`98.9% W-hit@1 [98.3, 99.4]`**, **`91.7% S-hit@1`**, **`1.17` mean rank**, and **`0.929 AP`** (`98.9% / 91.6% / 0.929` in-fold).

---

## 5. Literature, Compute Accounting, Protocol Generality, and Artifact Reproducibility

- **Citations (`bib.tex`, Sec. II, Sec. III):** Added **Gogol et al. (2026)** (`arXiv:2601.19570`) comparing L2 private-mempool sandwiching with Solana's public leader schedule, and **Jito BAM mainnet launch** (**September 25, 2025**, `https://bam.dev`); clarified on-chain tip transfers vs. off-ledger bundle metadata.
- **Compute Budget (Table V, Sec. VI-A):** Separated **Wall-clock (h)** and **Effort (CPU-h / GPU-h)** columns cleanly.
- **Protocol Generality (Sec. IV-A, Sec. VII-B):** Documented parameterized leader-turn length $L_{\text{turn}}$ (compatible with upcoming 2-slot turns under `SIMD-0497`) and relevance of joint R4 MCP + 50-ms R2 FBA replay to proposed multi-proposer/short-slot architectures (`Constellation`).
- **One-Command Table Reproduction & Disclosure (`scripts/reproduce_tables.py`, `DEVIATIONS.md`, Appendix B):** Added `scripts/reproduce_tables.py` (`exit 0`, regenerating Tables VI–XI directly from named locked JSON inputs), explicitly disclosed the unimplemented off-ledger bundle-share secondary outcome in `DEVIATIONS.md` and Appendix B, preserved all `34/34` pre-frozen `CODE.sha256` files untouched, and tagged release **`v2.3.1-tdsc`**.
