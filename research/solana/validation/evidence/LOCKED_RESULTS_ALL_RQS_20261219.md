# SolanaMEV — Master Locked Results Table (RQ1, RQ2, RQ3, M5 & Compute)

- **Date:** 2026-12-19
- **Venue:** IEEE Transactions on Dependable and Secure Computing (TDSC)
- **Scope:** Single authoritative reference for drafting the paper. Every number below is copied directly from verified evidence files (with job IDs and SHA-256 prefixes). **Retired pre-2026-12-12 numbers (195k wallets, HGT AUPRC 0.305, old BAM/SIMD/Alpenglow estimates, old replay 61.1%/7.2%, κ=0.75) are strictly excluded.**

---

## 0. Evidence Registry & Integrity

| Dataset / Module | Scope | Evidence Directory | Key Job(s) | Hash Verification |
|---|---|---|---|---|
| **Exploratory Tier B (RQ1/RQ3)** | 546 clusters (`e741–1072`), 3,448,667 swaps | `validation/evidence/strict-rule-20261212/` | local/HPC | `CODE.sha256` 8/8 OK |
| **Exploratory Supplements** | Real limits, victim slack, spam attacker, multi-wallet | `validation/evidence/rq-supplement-20261215/` | HPC | `CODE.sha256` |
| **RQ2 Confirmatory (10k)** | 10,000 clusters (`e940–1084`), 43,969,894 swaps | `validation/evidence/rq2-prereg-20261213/` | `450151`, `452502`, `451469`, `454258` | `outputs.sha256` verified |
| **Early Extension (2k) — Post & Bands** | 2,000 clusters (`e741–919`), 13,077,015 swaps | `validation/evidence/early-sample-20261215/analysis_469857/post_meta/` | `469032` | `post_outputs.sha256` OK (`bands.json` `593236d2...`) |
| **Early Extension (2k) — RQ1 & RQ3** | 1,364 main cases, 1,296 rebuilt, 1,265 SOL | `validation/evidence/early-sample-20261215/analysis_469857/` | `469857` | `SHA256SUMS` 9/9 OK |
| **M5 v2 Exploratory (546)** | 546 clusters, 2.09M windows, 78 attacker wallets | `validation/evidence/m5-v2-20261214/` | HPC CPU | `build_meta.json` |
| **M5 GPU Benchmark (546)** | Same `seq_v1` on `H200 MIG 1g.18gb` | `validation/evidence/m5-gpu-bench-20261218/` | `454346` | `ALL_SHA256SUMS` 12/12 OK |
| **M5 v2.1 Early (`MODE=new`)** | 2,000 early clusters, 7.65M windows, 274 wallets | `validation/evidence/early-sample-20261215/m5_new_469188/` | `469188` | `SHA256SUMS` 11/11 OK |
| **M5 v2.1 Pooled (`MODE=pooled`)** | 2,314 clusters (`e741–919`), 8.83M windows, 330 wallets | `validation/evidence/early-sample-20261215/m5_pooled_469189/` | `469189` | `SHA256SUMS` 11/11 OK |

---

## 1. RQ1 — Strict-Rule Sandwich Measurement & Validation

Frozen rule: `m3-09-strict-v1.0.0` (`same_slot_adjacent`: same wallet buys & sells 95–100% in same pool, plain single-leg swaps, profitable after network fees, >= 1 same-direction victim swap within 5 tx after entry). Pass criterion: `observed >= 10` and `observed > 5.0 * max(label_mean, order_mean)`.

### 1.1 Chance Controls across All Three Samples

| Sample & Epoch Band | Clusters | Swaps | Observed (`same_slot_adjacent`) | Label control mean | Order control mean | Ratio to max control | Pass (> 5×) | Source |
|---|---:|---:|---:|---:|---:|---:|:---:|---|
| Exploratory Tier B — Dev (`e741–1072`) | 278 | 1,768,861 | **160** | 11.9 | 20.7 | 7.73× | **PASS** | `strict-rule-20261212` |
| Exploratory Tier B — Holdout (`e741–1072`) | 268 | 1,679,806 | **163** | 11.9 | 20.5 | 7.95× | **PASS** | `strict-rule-20261212` |
| Tier A (`e1019–1064`) | 39 | 20,609,742 | 395 | — | 187 | 2.11× | **FAIL** | `strict-rule-20261212` |
| **Early Extension `0–779`** | 436 | 2,722,376 | **820** | 57.0 | 81.2 | **10.10×** | **PASS** | `469032` (`bands.json`) |
| **Early Extension `780–919`** | 1,564 | 10,354,639 | **544** | 39.0 | 108.0 | **5.04×** | **PASS** | `469032` (`bands.json`) |
| Confirmatory RQ2 `940–963` | — | — | 111 | 11.2 | 145.6 | 0.76× | **FAIL** | `454258` (`DEVIATIONS.md`) |
| Confirmatory RQ2 `964–999` | — | — | 132 | 29.6 | 201.0 | 0.66× | **FAIL** | `454258` (`DEVIATIONS.md`) |
| Confirmatory RQ2 `1000–1039` | — | — | 279 | 18.2 | 177.0 | 1.58× | **FAIL** | `454258` (`DEVIATIONS.md`) |
| Confirmatory RQ2 `1040–1084` | — | — | 234 | 11.2 | 123.4 | 1.90× | **FAIL** | `454258` (`DEVIATIONS.md`) |

### 1.2 External & Human Validation (No Jito Data Used by Rule)

- **Jito bundle check — Exploratory 546 clusters:** `194 / 323` (`60.1%`; 98 dev, 96 holdout) `same_slot_adjacent` share one Jito bundle, vs **`0 / 108` (`0.0%`)** in `same_slot_distant`. Recall proxy on length-3 bundle rule: `104 / 113` victims covered.
- **Jito bundle check — Early 2,000 clusters (`469857`, `jito.json` `6f904d7a...`):** **`781 / 1,364` (`57.3%`; dev `400/672`, holdout `381/692`)** `same_slot_adjacent` share one Jito bundle (`537` no_bundle, `46` not_one_bundle), vs **`0 / 383` (`0.0%`; dev `0/196`, holdout `0/187`)** in `same_slot_distant`.
- **Human labels v2 (exploratory holdout, 60 cases, 5 strata, 2 independent annotators, rubric 2.1):** Pre-feedback agreement `50/60`, **Cohen's $\kappa = 0.71$ [0.57, 0.85]**; post-feedback `59/60`; strict `same_slot_adjacent` **`20/20` SANDWICH**.
- **Victim slippage slack (exploratory 281 cases):** `90.4% [83.4, 94.8]` of cases have a victim within `0.5%` of its on-chain slippage limit (`82.6%` within `0.1%`), vs `11.0%` for non-victim swaps in the same slots.
- **Multi-wallet patterns (exploratory 546 clusters):** Fails both chance controls (`dev` 316 vs 355.8 label / 666.0 order; `holdout` 326 vs 364.6 / 668.6); only `1.3%` of 556 patterns have victims within `0.5%` of limit (vs `89%` positive control on 282 one-wallet cases).

---

## 2. RQ2 — Protocol Upgrades on 10,000 Confirmatory Clusters (`e940–1084`, LOCKED)

Source: `validation/evidence/rq2-prereg-20261213/RQ2_RESULTS_TABLE.md` (jobs `450151`, `452502`, `451469`; each run **once**).

### 2.1 BAM Primary Analysis (`confirm_run_450151`, `rq2_confirm_result.json` `2bb10c8ebb87`)
- Sample: `103,066` leader turns, `851` leaders, `645` cases, `43,969,894` swaps (first BAM epoch `964`; BAM: `29,748` turns / `203` cases; not BAM: `73,318` turns / `442` cases; dropped: `16,726` BAM unknown, `179` leader missing/conflict, `29` no swaps).

| Model | Rate ratio − 1 | 95% CI | p | Rows / Leaders / Cases |
|---|---:|---|---:|---|
| **Primary (Leader + Epoch FE Poisson)** | **−8.5%** | **[−36.1%, +31.0%]** | **0.626** | `75,608 / 216 / 645` |
| Primary, leader bootstrap (999) | — | `[−39.0%, +27.2%]` | — | — |
| Sensitivity: unknown BAM as 0 | −8.8% | `[−35.0%, +28.1%]` | 0.596 | `90,949 / 239 / 756` |
| Sensitivity: all strict tiers | +5.3% | `[+1.3%, +9.4%]` | 0.009 | `103,031 / 833 / 135,594` |
| Sensitivity: pooled with exploratory (596) | −12.4% | `[−35.1%, +18.1%]` | 0.385 | `82,010 / 295 / 1,001` |

- Pre-trend: Wald `2.03`, df `4`, `p = 0.730`. Placebo (999): central 95% `[−42.7%, +1.7%]`, `share_as_extreme = 0.882`.
- **Verdict by plan (Bound):** BAM did not reduce the **strict-rule case rate** by more than **36%** (95%). *(Post-freeze qualification from job `454258`: because all four `e940–1084` bands fail the order-shuffle control, this bound applies strictly to the strict-rule case rate, not to the true sandwich rate.)*

### 2.2 BAM Secondary Outcomes (`bam_secondary_run_452502`, `6d98bd2ddcc8`)
| Outcome | Level | Estimate | 95% CI | Holm p | Placebo 95% | Outside placebo | Lead p | Meets rule |
|---|---:|---:|---|---:|---|:---:|---:|:---:|
| `log10_fee` | 3.9761 | +0.0051 | `[−0.0007, +0.0109]` | 0.174 | `[−0.0003, +0.0049]` | yes | 0.021 | **no** |
| `failed_share` | 0.3900 | −0.0112 | `[−0.0192, −0.0033]` | 0.017 | `[−0.0120, −0.0051]` | no | 0.701 | **no** |
| `launch_s0` | 0.3072 | −0.0025 | `[−0.0236, +0.0186]` | 0.818 | `[−0.0241, −0.0007]` | no | 0.248 | **no** |

### 2.3 Slot-Time Steps (SIMD-0525, per 50 ms) & Alpenglow (`slot_time_run_451469`, `c3c3477bcdd5`, 8,000 clusters `e964–1084`)
| Outcome | Clusters | Step est. [95% CI] | Holm p (Step) | Outside placebo | Alpenglow est. [95% CI] | Holm p (Alpen.) |
|---|---:|---|---:|:---:|---|---:|
| `log10_fee` | 8,000 | `−0.0082 [−0.0191, +0.0027]` | 0.282 | no | `+0.0138 [−0.0143, +0.0419]` | 0.344 |
| **`priority_share`** | **8,000** | **`−0.0092 [−0.0144, −0.0040]`** | **0.003** | **yes** | `−0.0081 [−0.0198, +0.0036]` | 0.344 |
| **`failed_share`** | **8,000** | **`−0.0701 [−0.0893, −0.0509]`** | **< 0.001** | **yes** | `+0.0493 [+0.0019, +0.0967]` | 0.125 |
| `launch_s0` | 7,960 | `−0.0181 [−0.0342, −0.0019]` | 0.087 | no | **`−0.0691 [−0.1054, −0.0329]`** | **0.001** (descr.) |
| `launch_1s` | 7,960 | `+0.0117 [−0.0048, +0.0282]` | 0.282 | no | **`−0.0580 [−0.1017, −0.0144]`** | **0.039** (descr.) |

---

## 3. RQ3 — Counterfactual Replay of Ordering Mitigations (R0–R4)

### 3.1 Core R0–R4 Replay (Tolerance = 0): Exploratory 546 vs. Early 2,000 Clusters

- **Exploratory 546 (`strict-rule-20261212/replay_r0_r4.json`):** `291/323` rebuilt; **`282` SOL cases**, `116` attackers, observed R0 victim loss **`75.6 SOL`**.
- **Early 2,000 (`analysis_469857/replay_r0_r4.json` `85ba9cab...`):** `1,296/1,364` rebuilt (`95.0%`); **`1,265` SOL cases**, **`371` attackers**, observed R0 victim loss **`2,233.427 SOL`** (R3 flags `48/1,264` leaders hosting `470` cases).

| Rule | Expl. 546 Static | Expl. 546 Adaptive | Early 2k Static [95% CI] | Early 2k Adaptive [95% CI] |
|---|---:|---:|---|---|
| **R1** random order | 88.7% `[82.6, 94.7]` | 81.3% `[77.6, 83.9]` | **66.0%** `[64.2, 91.7]` | **89.6%** `[81.3, 90.2]` |
| **R2** batch 50 ms | 94.2% `[91.7, 96.7]` | 27.8% `[19.3, 34.0]` | **98.6%** `[93.7, 98.9]` | **79.0%** `[30.3, 82.3]` |
| **R2** batch 100 ms | 94.5% | 28.9% `[20.1, 35.0]` | **98.6%** `[93.9, 98.9]` | **79.1%** `[30.9, 82.4]` |
| **R2** batch 200 ms | 94.8% | 29.8% `[20.6, 36.6]` | **98.7%** `[94.7, 98.9]` | **79.4%** `[34.4, 82.5]` |
| **R2** batch 400 ms | 95.2% `[92.7, 97.9]` | 34.8% `[21.4, 43.3]` | **98.7%** `[95.6, 98.9]` | **79.6%** `[35.5, 82.6]` |
| **R3** leader penalty | 20.3% `[8.2, 38.3]` | 4.3% `[1.2, 9.2]` | **93.8%** `[23.3, 98.2]` | **0.5%** `[0.1, 7.9]` |
| **R4** MCP $k=2$ | 49.7% `[48.4, 51.2]` | 57.6% `[54.4, 60.2]` | **45.3%** `[45.1, 49.4]` | **46.0%** `[45.3, 57.1]` |
| **R4** MCP $k=4$ | 74.4% | 78.3% | **74.0%** `[73.5, 74.4]` | **74.4%** `[74.1, 78.3]` |
| **R4** MCP $k=8$ | 88.0% `[86.8, 88.9]` | 89.8% `[88.1, 91.4]` | **91.5%** `[86.8, 91.9]` | **91.7%** `[88.8, 91.9]` |

### 3.2 Real On-Chain Slippage Limits (`real_limits.json`, Scenario B, Early 2k `af19d9a9...`, 1,265 cases)
- Adaptive R0 baseline loss: `4,762.824 SOL`, ordinary-swap fail rate `1.96% [1.29, 3.01]`.
- **R1:** adaptive loss reduction **`93.46% [43.80, 95.10]`**, ordinary fail rate **`9.46% [8.22, 10.98]`**.
- **R2 (50 / 100 / 200 / 400 ms):** adaptive reduction **`89.87% / 89.95% / 90.13% / 90.22%`** (lower CI `38.8%–45.8%`), ordinary fail rate **`7.00% / 7.81% / 9.10% / 10.28%`**.
- **R4 ($k = 2 / 4 / 8$):** adaptive reduction **`50.63% / 65.55% / 86.31%`**, ordinary fail rate **`7.33% / 8.18% / 8.36%`**.
- *Note:* Every rule increases ordinary-swap failures relative to R0 (`1.96%` → `7.0%–10.3%`), consistent with the exploratory 546-cluster finding (`1.3%` → `4.6%–9.2%`).

### 3.3 Stronger Spam Attacker (`spam_attacker.json`, Early 2k `51b5699f...`, 1,265 cases, R0 loss `4,735.13 SOL`)
- **R1:** one copy `53.1% [52.6, 67.0]` → **multiple copies: `0.0% [−114.3, +31.2]`** (profit `104.29 SOL` vs R0 `128.32 SOL`).
- **R4 ($k = 2 / 4 / 8$):** one proposer `14.0% / 49.6% / 53.8%` → **copies to all proposers: `5.6% / 0.2% / 2.0%`** (profit `105.68 / 107.03 / 108.73 SOL`).
- **R2 (50–400 ms):** `92.5%–92.9%` (lower CI `37.9%–45.0%`), unchanged by splitting exit.
- *Key takeaway:* Multi-copy state-checking spam collapses both R1 and MCP ($k=2,4,8$) reductions to near zero (`0%–5.6%`) on the 2,000-cluster sample (even starker than `30%–33%` on 546 clusters).

---

## 4. M5 — Attacker-Wallet Recognition Outside Attack Clusters (T2, Protocol B)

All metrics below are **5-fold wallet-disjoint `wallet-macro hit@1` [95% bootstrap CI over wallets]**.

| Metric / Model | Expl. 546 CPU (`m5-v2-20261214`) | Early 2,000 `MODE=new` (`469188`) | **Pooled `MODE=pooled` (`469189`)** |
|---|---|---|---|
| Clusters / Windows | `546` / `2.09M` | `2,000` / `7.65M` | **`2,314` / `8.83M`** |
| Case windows (legs-only %) | `181` (`73%`) | `819` (`82%`) | **`986` (`81%`)** |
| Attacker wallets / T2 sets | `78` / `463` | `274` / `2,382` | **`330` / `2,996`** |
| Median swaps / target window | `2` | `1` | **`1`** |
| Chance (`std` / `hard`) | `0.048` / `0.082` | `0.048` / `0.077` | **`0.048` / `0.075`** |
| **`std` — `hybrid` (Ours)** | `0.776 [0.693, 0.853]` | `0.876 [0.844, 0.907]` | **`0.884 [0.855, 0.912]` (#1)** |
| **`std` — `gbdt_ctx`** | `0.809 [0.731, 0.884]` | **`0.883 [0.850, 0.910]` (#1)** | `0.870 [0.842, 0.897]` |
| `std` — `gbdt` | `0.739 [0.645, 0.823]` | `0.871 [0.837, 0.901]` | `0.872 [0.842, 0.901]` |
| `std` — `static_mlp` | `0.726 [0.637, 0.807]` | `0.831 [0.796, 0.866]` | `0.851 [0.820, 0.881]` |
| `std` — `dual` / `seq` / `pool` | `0.701` / `0.674` / `0.455` | `0.769` / `0.784` / `0.437` | `0.796` / `0.785` / `0.470` |
| `std` — `gbdt+hybrid_rankavg` (AUPRC) | `0.747` (`0.302`) | `0.874` (**`0.777`**) | `0.875` (**`0.774`**) |
| **`hard` — `gbdt_ctx`** | `0.672 [0.573, 0.761]` | **`0.781 [0.743, 0.818]` (#1)** | **`0.766 [0.729, 0.801]` (#1)** |
| **`hard` — `hybrid` (Ours)** | `0.700 [0.611, 0.783]` | `0.772 [0.734, 0.809]` | `0.751 [0.715, 0.790]` |
| `hard` — `gbdt` | `0.650 [0.556, 0.748]` | `0.740 [0.699, 0.779]` | `0.759 [0.723, 0.793]` |
| `hard` — `static_mlp` | `0.631 [0.540, 0.725]` | `0.716 [0.676, 0.757]` | `0.714 [0.678, 0.750]` |
| `hard` — `dual` / `seq` / `pool` | `0.563` / `0.566` / `0.367` | `0.602` / `0.563` / `0.316` | `0.629` / `0.604` / `0.302` |
| `hard` — `gbdt+hybrid_rankavg` (AUPRC) | `0.692` (`0.316`) | `0.741` (**`0.615`**) | **`0.766`** (**`0.618`**) |
| **`otherbot`** (`gbdt` disjoint) | `0.674 [0.572, 0.774]` | `0.764 [0.716, 0.812]` | **`0.761 [0.715, 0.804]`** |
| **`highfee`** (`gbdt` disjoint) | `0.920 [0.862, 0.966]` | `0.972 [0.958, 0.985]` | **`0.986 [0.979, 0.993]`** |
| Fee ablation (`nofee_base` → `nofee`) | `0.750` → `0.474` | `0.790` → `0.580` | `0.787` → `0.577` |

---

## 5. Compute Cost & Hardware Locks (Measured from Slurm `sacct`)

| Stage | Hardware | Wall-Clock Time | Job ID / Source |
|---|---|---:|---|
| RQ2 10k post-processing (`events` + `strict` + `BAM` + `panel`) | 16 CPU, 64 GB | `00:40:10` (`0.67 h`) | `449610` |
| RQ2 primary Poisson FE + 999 bootstrap + 999 placebo | CPU | `00:17:45` (`0.30 h`) | `450151` |
| RQ2 fee/launch extraction (10k) + BAM secondary + Slot-time | CPU | `00:26:37` (`0.44 h`) | `450152`, `452502`, `451469` |
| RQ2 10k epoch-band control check | CPU | `00:18:44` (`0.31 h`) | `454258` |
| Early 2k post-processing (`events` + `strict` + `bands`) | 8 CPU, 28 GB | `00:16:32` (`0.28 h`) | `469032` |
| Early 2k RQ1 Jito + RPC limits + RQ3 replay | 4 CPU, 24 GB | `05:52:12` (`5.87 h`, RPC/Jito-bound) | `469857` |
| M5 546-cluster GPU benchmark (`std + hard`, A+B) | 1× `H200 MIG 1g.18gb`, 4 CPU | **`01:06:27` (`1.11` GPU-h)**, `< 3 GiB` VRAM, `2.13 GiB` RAM | `454346` (`cost_fp_1g_h = 1.11`) |
| M5 2k (`MODE=new`) full pipeline (`build` + `seq` + `botneg` + `std`‖`hard`) | 8 CPU, 28 GB | `09:06:03` (`9.10 h`) | `469188` |
| M5 2.3k (`MODE=pooled`) full pipeline | 8 CPU, 28 GB | `10:20:33` (`10.34 h`) | `469189` |
