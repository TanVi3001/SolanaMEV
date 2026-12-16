# M5 v2: wallet windows with strict-rule labels (2026-12-14)

Code: `fingerprint/m5v2_build_windows.py` (dataset), `m5v2_eval_baselines.py` (T1, T2), `m5v2_t2_importance.py`,
`m5v2_t2_hardneg.py`. Data: 546 Tier B clusters (extractor 2.1.0, manifest sha256 b7fae207...), strict cases
dev/holdout (hashes in build_meta.json). Train on dev, test once on holdout. Derived files in data/derived/m5_v2/build_v1.

Dataset: 2,094,086 wallet windows; 181 windows with a main-class case (91 dev, 90 holdout) from 136 wallets.
133 of the 181 (73%) contain nothing but the case legs, so they cannot be recognised from other behaviour.

T1 (case legs removed; 26 holdout sets, chance hit@1 0.048): swap count 0.000; GBDT behaviour 0.577
[0.385, 0.769]; GBDT all 0.654 [0.462, 0.808]; logistic all 0.654.
T2 (attacker wallets in clusters where they have no strict case; 228 holdout sets of 53 wallets, chance 0.048):
swap count 0.009; logistic 0.41; GBDT behaviour 0.750 [0.689, 0.803], AUPRC 0.736; 23 sets of wallets without a dev
target window: GBDT 0.83.
Drivers (T2): fee level (max, median), fee payer differs from trader, multi-leg share, SOL amount. Without fee
features 0.474; fee features alone 0.575.
Hard negatives (same cluster, activity bin and median-fee bin; 225 holdout sets, chance 0.082): GBDT 0.658
[0.596, 0.724]; without fee features 0.449 [0.387, 0.516].

Limits: targets are wallets that sandwich somewhere, negatives are random wallets of similar activity and fee, not
other bot types (arbitrage, sniping); the score may partly mark "bot" rather than "sandwich bot". Wallet overlap
between halves: only 23 T2 holdout sets have unseen wallets. Jito tips and funding links are not in the events.

## Step 3: dual model on T2 (2026-12-14)

Code: `fingerprint/m5v2_seq_extract.py` (per-swap sequences and wallet-pool rows for the T2 windows; sets rebuilt
exactly as in step 2, checked: GBDT reproduces 0.750 / 0.658), `fingerprint/m5v2_dual_train.py`. Run on HPC CPU
(4 threads, 3 GB) inside the RQ2 fetch allocations with `srun --overlap`; the local machine had too little memory.
Windows are short: median 2 swaps (p95 5, max 31), so the sequence branch has little to read.

Variants: seq (Transformer over swaps), pool (attention over pools), dual (seq+pool, analogue of HGT+sequence),
hybrid (dual + window features), static_mlp; GBDT on window features; gbdt_ctx (GBDT + per-window aggregates of
the new sequence/pool context). Listwise loss over sets; epochs by 5-fold wallet-grouped CV on dev; 10 seeds.

Protocol A (train dev, test holdout; hit@1, chance 0.048 std / 0.082 hard):
  std : gbdt 0.750, gbdt_ctx 0.728, hybrid 0.693, static_mlp 0.689, seq 0.645, dual 0.636, pool 0.531.
  hard: gbdt 0.658, gbdt_ctx 0.653, hybrid 0.560, static_mlp 0.520, dual 0.502, seq 0.489, pool 0.324.
  Target wallets overlap between halves (32 of 78); one wallet has 193 of 463 sets (100 in holdout, GBDT hit 0.99);
  without it GBDT std hit@1 is 0.56. Wallet-macro GBDT 0.735 std / 0.670 hard (protocolA_gbdt_wallet_macro.json).

Protocol B (wallet-disjoint: dev+holdout pooled, 5 folds grouped by target wallet, every model refit per fold;
dualB_*.json, per-window scores in dualB_*_B_scores.npz). Set-pooled hit@1 is dominated by the 193-set wallet,
which no model recognises when it is held out; the wallet-macro hit@1 (each wallet weighs the same, bootstrap
over wallets, ties count as misses) is the fairer summary:
  std  wallet-macro: gbdt_ctx 0.809 [0.731,0.884], hybrid 0.776 [0.693,0.853], gbdt 0.739 [0.645,0.823],
                     static_mlp 0.726, dual 0.701, seq 0.674, pool 0.455.   (set-pooled: 0.33 / 0.32 / 0.28 ...)
  hard wallet-macro: hybrid 0.700 [0.611,0.783], gbdt_ctx 0.672 [0.573,0.761], gbdt 0.650 [0.556,0.748],
                     static_mlp 0.631, seq 0.566, dual 0.563, pool 0.367.   (set-pooled: 0.36 / 0.35 / 0.31 ...)

Reading. The fingerprint carries over to attacker wallets never seen in training (most wallets are ranked first
in their sets), except for the single dominant wallet. Neural and tree models are tied within the intervals:
the dual model alone is below GBDT; adding window features (hybrid) brings it level, best on the hard sets and
second on the standard sets. The sequence/pool context helps both families (gbdt_ctx > gbdt, hybrid > static_mlp).
Corrects the step-2 note that results on unseen wallets rest on 23 sets: protocol B uses all 78 wallets.
Limits: 78 target wallets; negatives are not other bot types; short windows.

## Other-bot negatives (2026-12-14)

Code: `fingerprint/m5v2_t2_botneg.py`; result `t2_botneg.json`. Same T2 targets; negatives from the same cluster
(same activity bin first, then nearest): "otherbot" = windows of the 2,983 wallets that make other-class strict
round trips somewhere and are never main-class attackers; "highfee" = ordinary wallets with median fee in the top
decile of their cluster and >= 2 swaps. GBDT on behaviour features. hit@1 (wallet-macro), chance about 0.05:
  otherbot  transfer (step-2 model, no retraining) 0.526 (0.553); trained on otherbot dev 0.588 (0.678);
            wallet-disjoint 5-fold: wallet-macro 0.674 [0.572,0.774] (set-pooled 0.216, dominated by one wallet).
  highfee   transfer 0.750 (0.745); trained 0.947 (0.961); wallet-disjoint wallet-macro 0.920 [0.862,0.966].
Reading: the score is not only "bot vs non-bot". Sandwich attackers stay separable from other round-trip traders
at about ten times chance, and from high-fee traders almost perfectly. Other round-trip bots are the hardest
negatives; the margin there is smaller and its interval wide (78 target wallets).
