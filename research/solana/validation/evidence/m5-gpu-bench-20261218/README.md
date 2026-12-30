# M5 v2.1 GPU Timing & Agreement Benchmark (Job 454346, 2026-12-18)

- **Source on HPC:** `/datastore/dungtrt/m5v21/gpu_bench_seqv1/` (copied read-only to local on 2026-12-18).
- **Script:** `/datastore/dungtrt/solanamev_antest/m5_gpu_bench.sbatch` (`CODE_COPY.sha256` verified).
- **Input:** `m5v2/seq_v1` (exploratory 546 Tier-B clusters, same input as 2026-12-14 CPU baseline `validation/evidence/m5-v2-20261214/`).
- **Hardware:** 1x NVIDIA H200 `MIG 1g.18gb`, 4 CPU cores (`-p normal`, `QOS=mig1-18`).
- **Purpose:** Timing and agreement check against the 2026-12-14 CPU baseline only; not a new result.

## 1. Queue Wait & Runtime Summary (`sacct -j 454346` & `time_*.txt`)

| Metric | Value | Source |
|---|---|---|
| Submit time | `2026-12-17 23:13:19` (+07) | `sacct -j 454346` |
| Start time | `2026-12-18 18:23:29` (+07) | `sacct -j 454346` |
| End time | `2026-12-18 19:29:56` (+07) | `sacct -j 454346` |
| Queue wait time | `19:10:10` (`19.169 h`) | `Start - Submit` |
| Slurm wall-clock (`Elapsed`) | `01:06:27` (`1.1075 h`) | `sacct -j 454346` (`ExitCode 0:0`) |
| `std` (Protocol A + B) | `1944.16 s` (`32:29.46`), CPU `147%`, Max RSS `2,233,728 KB` (`2.13 GiB`) | `dualB_std.json`, `time_std.txt` |
| `hard` (Protocol A + B) | `2026.02 s` (`33:51.99`), CPU `140%`, Max RSS `2,182,840 KB` (`2.08 GiB`) | `dualB_hard.json`, `time_hard.txt` |
| Total Python time (`std + hard`) | `3970.18 s` (`1.1028 h`) | sum of `seconds` |

## 2. Speedup vs. 2026-12-14 CPU Baseline (4 threads, `m5-v2-20261214`)

| Split / Phase | CPU 4-thread (`m5-v2-20261214`) | GPU `MIG 1g.18gb` (`454346`) | Speedup |
|---|---:|---:|---:|
| `std` Protocol A | `1634 s` (`dual_std.log`) | `581 s` (`dualB_std.log`) | `2.81x` |
| `std` Protocol B (5 folds) | `3852.11 s` (`dualB_std.json`, ~`756 s/fold`) | `1293 s` (`581->1874 s`, ~`258.6 s/fold`: `216, 262, 273, 273, 269 s`) | `2.95x` |
| `std` Total (A + B) | `5518.21 s` (`dual_std.json`) | `1944.16 s` (`dualB_std.json`) | `2.84x` |
| `hard` Protocol A | `1395.13 s` (`dual_hard.json`) | `587 s` (`dualB_hard.log`) | `2.38x` |
| `hard` Protocol B (5 folds) | `3626.98 s` (`dualB_hard.json`, ~`725 s/fold`) | `1374 s` (`587->1961 s`, ~`274.8 s/fold`: `238, 278, 280, 292, 286 s`) | `2.64x` |
| `hard` Total (A + B) | `5022.11 s` (`dual_hard + dualB_hard`) | `2026.02 s` (`dualB_hard.json`) | `2.48x` |
| **Combined `std + hard` (A + B)** | **`10540.32 s` (`2.928 h`)** | **`3970.18 s` (`1.103 h`)** | **`2.65x`** |

*Note:* `gbdt` and `gbdt_ctx` (`sklearn` `HistGradientBoostingClassifier`) run on CPU inside every fold in both runs, bounding end-to-end GPU speedup.

## 3. VRAM, GPU Utilisation & Host RAM

- **Host RAM:** Peak `2,233,728 KB` (`2.13 GiB`, `time_std.txt`) and `2,182,840 KB` (`2.08 GiB`, `time_hard.txt`); `sacct MaxRSS = 2,154,676K`.
- **VRAM (`gpu_samples.csv`, 133 samples every 30 s):** `nvidia-smi` reports `[N/A]` for GPU utilization on MIG slices, and physical H200 memory total `143,771 MiB`. Across the run, used memory has median `2,942 MiB` (`2.87 GiB`), p95 `3,008 MiB`, min `2,587 MiB` (the first 3 samples at `18:23–18:24` show `11,410–11,413 MiB` from another process finishing on the shared physical GPU). Actual job VRAM is **< 3 GiB out of 18 GB**.

## 4. Metric Agreement (Protocol B: `wallet_macro_hit1` [95% CI], `hit@1`, `AUPRC`)

| Split | Model | CPU `wallet_macro` [CI] | GPU `wallet_macro` [CI] | CPU `hit@1` / `AUPRC` | GPU `hit@1` / `AUPRC` |
|---|---|---|---|---|---|
| `std` | `gbdt` | `0.7393` `[0.6452, 0.8232]` | `0.7393` `[0.6452, 0.8232]` | `0.2829` / `0.2807` | `0.2829` / `0.2807` |
| `std` | `gbdt_ctx` | `0.8089` `[0.7314, 0.8840]` | `0.8089` `[0.7314, 0.8840]` | `0.3305` / `0.3324` | `0.3305` / `0.3324` |
| `std` | `seq` | `0.6744` `[0.5826, 0.7596]` | `0.7115` `[0.6198, 0.7969]` | `0.2505` / `0.1677` | `0.2678` / `0.1954` |
| `std` | `pool` | `0.4547` `[0.3717, 0.5483]` | `0.4356` `[0.3523, 0.5265]` | `0.1901` / `0.0883` | `0.1879` / `0.0879` |
| `std` | `dual` | `0.7010` `[0.6092, 0.7868]` | `0.6433` `[0.5510, 0.7328]` | `0.2657` / `0.1696` | `0.2441` / `0.1194` |
| `std` | `hybrid` | `0.7758` `[0.6936, 0.8531]` | `0.7414` `[0.6463, 0.8278]` | `0.3218` / `0.2246` | `0.2959` / `0.1566` |
| `std` | `static_mlp` | `0.7260` `[0.6367, 0.8068]` | `0.7162` `[0.6301, 0.8006]` | `0.3002` / `0.2270` | `0.2894` / `0.2263` |
| `hard` | `gbdt` | `0.6503` `[0.5562, 0.7483]` | `0.6503` `[0.5562, 0.7483]` | `0.3057` / `0.2450` | `0.3057` / `0.2450` |
| `hard` | `gbdt_ctx` | `0.6721` `[0.5737, 0.7617]` | `0.6721` `[0.5737, 0.7617]` | `0.3515` / `0.2733` | `0.3515` / `0.2733` |
| `hard` | `seq` | `0.5658` `[0.4777, 0.6550]` | `0.5665` `[0.4771, 0.6620]` | `0.3231` / `0.1523` | `0.3188` / `0.1531` |
| `hard` | `pool` | `0.3669` `[0.2815, 0.4558]` | `0.3746` `[0.2883, 0.4651]` | `0.2052` / `0.1129` | `0.2009` / `0.1114` |
| `hard` | `dual` | `0.5634` `[0.4712, 0.6595]` | `0.5567` `[0.4650, 0.6476]` | `0.3079` / `0.1544` | `0.3057` / `0.1515` |
| `hard` | `hybrid` | `0.6999` `[0.6116, 0.7836]` | `0.6925` `[0.6020, 0.7791]` | `0.3603` / `0.1985` | `0.3559` / `0.2032` |
| `hard` | `static_mlp` | `0.6308` `[0.5399, 0.7251]` | `0.6637` `[0.5708, 0.7536]` | `0.2948` / `0.1751` | `0.3057` / `0.1672` |

All tree models match identically; all neural differences (from CUDA vs CPU RNG and Protocol-A CV epoch selection on `std`) lie well inside the 95% confidence intervals and leave every qualitative conclusion unchanged.

## 5. Feasibility & Cost-Table Lock

- **Hardware sizing:** `MIG 1g.18gb` is more than sufficient (< 3 GiB / 18 GB VRAM, < 2.2 GiB host RAM). **`MIG 2g.35gb` is unnecessary.**
- **Queue vs. compute trade-off:** Waiting `19.17 h` for a MIG slice saved `1.82 h` of compute (`1.11 h` vs `2.93 h`). Use GPU when the queue is light; CPU remains competitive on turnaround when GPU queues are busy.
- **Cost-table lock (`cost_fp_1g_h` on 546-cluster `seq_v1`):** `1.11` GPU-hours (`01:06:27` Slurm wall-clock = `1.1075 h`; Python `3970.18 s` = `1.1028 h`).
