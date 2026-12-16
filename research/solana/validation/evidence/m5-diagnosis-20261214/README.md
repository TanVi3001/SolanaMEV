# Diagnosis of the M5 wallet classifier (2026-12-14)

Input: `m5_graph_bundle.json.gz` (sha256 80ac7ce3...e5a6c3, HPC ~/solanamev/data), converted to arrays by
`bundle_to_npz.py`. Scripts `diag2.py`, `diag3.py`; output in `diag_output.txt`. Grid results read from
HPC `~/solanamev/data/m5_v32_grid/`.

Findings
1. Data: Tier A only (epochs 1019-1064). Labels come from the old M3-02 detector. The strict rule fails its chance
   control on Tier A (strict-rule-20261212/README.md), so these labels are not validated.
2. Labels track activity: P(label) rises from 0.0004 for 1-transaction wallets to 0.50 for wallets with >= 300.
3. A single feature, the wallet's transaction count, gives test AUPRC 0.342 / 0.335 / 0.375 / 0.214 on the four
   splits. Every trained model (full model 0.28-0.30, SandWatch 0.31-0.33 on temporal splits) is below it.
4. GBDT on the count alone: 0.329; with all 12 tabular features: 0.232; without the count: 0.080. Extra features
   drift over time and lower test AUPRC.
5. Graph is degenerate: 0 tip edges, 0 funder edges, 1 program node ("Raydium"), 76% of wallets have no pool edge.
   The heterogeneous model has in effect one usable relation.
6. Sequence features: failed flag always 0; fee constant within 59% of wallets; only the last 32 events, mean pooled.
7. Training is full batch: one optimizer step per epoch, at most 120 steps.
8. The two "OOD" splits fall back to thresholds on transaction count (>= 11) and pool degree (>= 3), because tip and
   funder edges are empty. Test prevalence changes 0.0037 -> 0.049, so they measure extrapolation in activity.
Conclusion: rank differences between models on this bundle are not interpretable. Retuning on these labels is not useful.
