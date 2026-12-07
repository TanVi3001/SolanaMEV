# Step 1 Validation Closure Report (2026-12-07)

- **Repository commit (suite creation & HPC execution):** `829c35c` (`TanVi3001/SolanaMEV`, branch `main`)
- **Execution environment:** UIT HPC `login01` (`nice -n 15`), Python `solmev-py312`
- **Local verified outputs directory:** `E:\BlockChain\NCKH_BlockChain\research\solana\data\step1_validation_out\`
- **Target paper guard:** `E:\BlockChain\Slot_by_Slot__Solana_MEV_extracted\data\values.tex` remains untouched (`165/165` `\pqdef{...}{mock}{...}`) pending advisor alignment.

---

## 1. Summary of Verified Step 1 Outcomes (100% Complete Within Data Boundaries)

| Validation Item | Paper Key(s) | Measured Real Result | Script / Source | Status |
|---|---|---|---|---|
| **10% Dense Sampling Gap (`e0_dense_gap`)** | `e0_dense_gap` | **11.09%** mean abs rel diff (`W=4`; `p95 = 27.28%`; `W=8 = 8.95%`) across 200 paired 2% cluster draws (`135` × 64-slot clusters) vs 10% dense `epoch 1064` reference (`675` clusters = `43,200` slots, `480,700` swaps, `30.3932/10k` W=4 rate) | `research/solana/validation/run_step1_dense_and_imc.py` → `dense_gap_epoch1064.json` | **100% Complete** |
| **IMC-2025 Jito Baseline (`e0_imc_repro`)** | `e0_imc_repro` | **100.0% (`4 / 4`)** conditional recovery by strict `M3-01` (`require_bundle_metadata=True`) on confirmed length-3 Jito A-V-B bundles across all `109` Tier-B clusters in the IMC-2025 window (`epochs 741, 744, 746, 752, 775, 777, 790, 797`; `6,934` slots, `139,543` swaps; `2,504 / 2,504` candidate victim sigs resolved via live `bundles.jito.wtf` API, `1,380` unique bundles, `11` len-3 bundles) | `research/solana/validation/run_step1_dense_and_imc.py` → `imc2025_tierb_jito_reconciliation.json` | **100% Complete** |
| **Independent Multi-Epoch Source Cross-Check (Public RPC Fallback)** | `e0_dune` (fallback) | **0.266% (~0.27%)** cumulative Raydium CPMM `swap_base_input` count difference across **3 windows / 2 Tier-A epochs** (`2,256` requested slots / `2,244` present blocks): `1,498 / 1,502` matched, **`0` field mismatches** on all `1,498` shared rows (`epoch 1020` `[440640000,440640128)`: `73/73 = 0.0%`; `epoch 1064` win-2 `[459888000,459888128)`: `106/106 = 0.0%`; prior `epoch 1064` 2,000-slot pilot: `1,319/1,323 = 0.3023%`) | `research/solana/pipeline/validation/` → `rpc_e1020/`, `rpc_e1064_c2/` | **100% Fallback Complete** |
| **Dune Analytics `dex_solana.trades` Preflight** | `e0_dune` (curated engine) | Scaled full-epoch swap counts computed for all **10 Tier-A epochs** (`1019, 1020, 1023, 1024, 1036, 1037, 1052, 1053, 1063, 1064`); SQL query & comparator ready; execution blocked only on missing `DUNE_API_KEY` / view-only Dune UI | `dune_tier_a_10epochs.sql`, `compare_tier_a_dune.py` → `tier_a_dune_preflight.json` | **SQL & Preflight Ready** (`pending_dune_api_key_or_ui_csv`) |

---

## 2. Detailed Notes & Caveats for Paper Writing

1. **Dense `epoch 1064` Full Window & Coarse-Cluster Variance (`dense_gap_epoch1064.json`):**
   - Total decoded chunks processed: `6` contiguous `10,000`-slot chunks (`slots 459,848,000..459,907,999`), yielding `936` virtual 64-slot clusters, `59,904` Lemma-1 interior slots (`13.87%` of `epoch 1064`), `657,611` interior swaps, `2,130` W=4 cases (`32.39/10k`), `4,370` W=8 cases (`66.4527/10k`), and `0` strict `M3-01` cases.
   - Comparing the sparse `nb2_v6` `epoch 1064` sample (`4` coarse chunks, `19,633` slots = `4.54%`, `255,786` swaps, `1,336` W=4 cases = `52.2312/10k`) against the `10%` dense reference (`30.3932/10k`) shows a `71.85%` relative difference, illustrating high intra-epoch time-of-day variance when using few coarse contiguous chunks instead of dispersed 64-slot clusters.

2. **IMC-2025 Normalized Rate Caveat (`imc2025_tierb_jito_reconciliation.json`):**
   - While conditional recovery on confirmed length-3 Jito A-V-B sandwich bundles is `4/4` (`100.0%`, comprising `2` strict candidates + `2` strict ambiguous; `6` unrestricted `M3-01` rows; `10` length-3 bundles covered by detector union), the observed in-bundle `M3-01` density across the `6,934` sampled Tier-B slots is `0.5769 / 1k slots` vs Gerzon et al.'s published `20.1351 / 1k slots` (`521,903` cases over `~25.92M` slots).
   - Discrepancy causes: `0.0268%` window slot coverage, most sampled 2025 Jito bundles having length $\neq 3$, and victim loss USD pending M6 vault replay across arbitrary pools.

3. **Multi-Epoch Public RPC vs Dune Analytics Honesty Rule:**
   - The `0.266%` (`0.27%`) discrepancy is measured strictly against **Solana Mainnet Public RPC** (`getBlocks` + `getBlock` raw ledger cross-check), NOT Dune Analytics `dex_solana.trades`.
   - If Dune comparison is required by the advisor, export CSV from `research/solana/pipeline/validation/dune_tier_a_10epochs.sql` or set `DUNE_API_KEY` and run `research/solana/pipeline/validation/compare_tier_a_dune.py`.

---

## 3. Verified Output Artifacts & SHA-256 Checksums

All files under `E:\BlockChain\NCKH_BlockChain\research\solana\data\step1_validation_out\`:

| Relative File | SHA-256 |
|---|---|
| `dense_gap_epoch1064.json` | `7335c77dba9d4ba593aa9e1c9ede8643a451b1cd17c77d53657593c0f0f9e512` |
| `dense_gap_epoch1064.json.sha256` | `1ada982b855631c1a38533c223fe0045479de218481ec61699dee55e15106a36` |
| `imc2025_tierb_jito_reconciliation.json` | `1bc2491253b9108785513ea3d06f23953d729c594d0202d5743d918efd37fa81` |
| `imc2025_tierb_jito_reconciliation.json.sha256` | `7235e93fa32836b559477a3cbd79f9d2583db79ff89c0cf8c04252cd0001006e` |
| `tier_a_dune_preflight.json` | `0ab2f86ff92673f064bb556c4e6210e8b09357137cc3b3516274aa322311ceeb` |
| `tier_a_dune_preflight.json.sha256` | `48aa916dd9102622a0dac84f7d8a51c5105098821756472435d4cc90e5b9e496` |
| `rpc_e1020/comparison_summary.json` | `41c16a4ab42b5aa761818b1eb669f428306ab25e69e75d82e6fcf7e0109b2766` |
| `rpc_e1020/source_comparison.csv` | `47fa8a71c1fda745632ce7c5bd020d4a856a71a63a4234ef4677e17b6338c232` |
| `rpc_e1064_c2/comparison_summary.json` | `c0a5f43daf0b7832fd23713d77e19a3d8922be90ce66f87c32762d300d45357c` |
| `rpc_e1064_c2/source_comparison.csv` | `1853c4a79f487bd75be53c687d1d96d89493c6998c6db899d5320f0705f82f8b` |
