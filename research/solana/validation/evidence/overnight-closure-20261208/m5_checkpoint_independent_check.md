# M5 checkpoint independent check

Status: **PASS**. Offline recomputation only; no model training or external access.

- Result JSON SHA-256: `411d7c1301b8cb6e9d26bd21f7456e67704842972b52fc8f82108e24dac52482`
- Raw checkpoint SHA-256: `d7d381e2994f05f9ad9f2e9d09f8537097c1181463153d1856768d78a8d0bd64`
- 28/28 model-split summaries verified; each has five saved seed rows.
- Published AUPRC means and 95% interval endpoints, Macro-F1 means, and Recall means match the checkpoint within 1.1e-6.
- Macro-F1 and Recall 95% intervals are recomputed below from saved seeds; the source summary stores their means only.
- Recomputed Wilcoxon/Holm table matches the result JSON. No corrected p-value is below 0.05.

## Recomputed summaries

| Model | Split | AUPRC mean [95% CI] | Macro-F1 mean [95% CI] | Recall mean [95% CI] |
|---|---|---:|---:|---:|
| GBDT | in_distribution_temporal | 0.219937 [0.179807, 0.260067] | 0.617254 [0.597055, 0.637453] | 0.191304 [0.128511, 0.254098] |
| GBDT | ood_before_after_protocol_upgrade | 0.225810 [0.155895, 0.295725] | 0.634448 [0.593077, 0.675819] | 0.238150 [0.130056, 0.346244] |
| GBDT | ood_leave_one_pattern_out | 0.145524 [0.122284, 0.168764] | 0.537841 [0.520352, 0.555330] | 0.062418 [0.038942, 0.085894] |
| GBDT | ood_multi_wallet_evasive | 0.271241 [0.248576, 0.293906] | 0.656272 [0.651035, 0.661510] | 0.257722 [0.246357, 0.269086] |
| GAT | in_distribution_temporal | 0.274224 [0.235691, 0.312757] | 0.639389 [0.613896, 0.664882] | 0.280151 [0.131466, 0.428836] |
| GAT | ood_before_after_protocol_upgrade | 0.264821 [0.219798, 0.309845] | 0.630478 [0.606532, 0.654424] | 0.238150 [0.159258, 0.317043] |
| GAT | ood_leave_one_pattern_out | 0.267016 [0.232405, 0.301627] | 0.617551 [0.596236, 0.638865] | 0.214668 [0.153730, 0.275607] |
| GAT | ood_multi_wallet_evasive | 0.302528 [0.272746, 0.332310] | 0.660534 [0.634893, 0.686175] | 0.305146 [0.226278, 0.384015] |
| R_GCN | in_distribution_temporal | 0.277623 [0.258284, 0.296962] | 0.639232 [0.633734, 0.644731] | 0.260492 [0.240686, 0.280297] |
| R_GCN | ood_before_after_protocol_upgrade | 0.293240 [0.263360, 0.323120] | 0.645208 [0.641317, 0.649099] | 0.282081 [0.262656, 0.301506] |
| R_GCN | ood_leave_one_pattern_out | 0.313522 [0.286231, 0.340813] | 0.623922 [0.586556, 0.661289] | 0.218028 [0.127555, 0.308501] |
| R_GCN | ood_multi_wallet_evasive | 0.315691 [0.275742, 0.355640] | 0.678592 [0.659319, 0.697866] | 0.363673 [0.337800, 0.389546] |
| HGT_SeqTransformer | in_distribution_temporal | 0.296211 [0.273149, 0.319273] | 0.639389 [0.623872, 0.654905] | 0.267297 [0.193995, 0.340599] |
| HGT_SeqTransformer | ood_before_after_protocol_upgrade | 0.305385 [0.300375, 0.310395] | 0.646633 [0.641894, 0.651372] | 0.290173 [0.274408, 0.305939] |
| HGT_SeqTransformer | ood_leave_one_pattern_out | 0.325020 [0.312680, 0.337360] | 0.635973 [0.615771, 0.656175] | 0.231222 [0.178270, 0.284174] |
| HGT_SeqTransformer | ood_multi_wallet_evasive | 0.298715 [0.269333, 0.328096] | 0.665623 [0.656957, 0.674289] | 0.320844 [0.289666, 0.352022] |
| HGT_no_pool | in_distribution_temporal | 0.277876 [0.258698, 0.297054] | 0.632386 [0.629319, 0.635453] | 0.257089 [0.241256, 0.272921] |
| HGT_no_pool | ood_before_after_protocol_upgrade | 0.290713 [0.279569, 0.301858] | 0.644117 [0.638287, 0.649946] | 0.283237 [0.241773, 0.324700] |
| HGT_no_pool | ood_leave_one_pattern_out | 0.261926 [0.233625, 0.290228] | 0.605765 [0.566432, 0.645098] | 0.207113 [0.092223, 0.322002] |
| HGT_no_pool | ood_multi_wallet_evasive | 0.273230 [0.249626, 0.296835] | 0.637372 [0.625313, 0.649432] | 0.225305 [0.190962, 0.259647] |
| HGT_no_seq | in_distribution_temporal | 0.269999 [0.245639, 0.294360] | 0.627923 [0.586316, 0.669531] | 0.252930 [0.058379, 0.447481] |
| HGT_no_seq | ood_before_after_protocol_upgrade | 0.286967 [0.274089, 0.299845] | 0.644982 [0.599107, 0.690857] | 0.319653 [0.025138, 0.614168] |
| HGT_no_seq | ood_leave_one_pattern_out | 0.287713 [0.268191, 0.307235] | 0.587488 [0.561588, 0.613388] | 0.148215 [0.088756, 0.207674] |
| HGT_no_seq | ood_multi_wallet_evasive | 0.245106 [0.202701, 0.287511] | 0.652762 [0.624291, 0.681232] | 0.312742 [0.211793, 0.413690] |
| Seq_only | in_distribution_temporal | 0.242983 [0.218541, 0.267424] | 0.626772 [0.606026, 0.647518] | 0.266162 [0.193905, 0.338420] |
| Seq_only | ood_before_after_protocol_upgrade | 0.229889 [0.193371, 0.266408] | 0.624279 [0.603906, 0.644652] | 0.258960 [0.186847, 0.331072] |
| Seq_only | ood_leave_one_pattern_out | 0.247643 [0.221493, 0.273793] | 0.616307 [0.593221, 0.639393] | 0.366663 [0.129173, 0.604153] |
| Seq_only | ood_multi_wallet_evasive | 0.279492 [0.262589, 0.296396] | 0.673207 [0.664575, 0.681840] | 0.417096 [0.354754, 0.479439] |

## Paired tests on temporal post-upgrade split

| Baseline vs HGT+SeqTransformer | Raw p | Holm p |
|---|---:|---:|
| GBDT | 0.1250 | 0.5000 |
| GAT | 0.1250 | 0.5000 |
| R_GCN | 0.3125 | 0.5000 |
| HGT_no_pool | 0.0625 | 0.3750 |
| HGT_no_seq | 0.1250 | 0.5000 |
| Seq_only | 0.0625 | 0.3750 |

## Limits

The arithmetic check is not an independent replication of training. The result JSON omits the Slurm job ID and producer commit; job 307834 comes from the supplied task context. The GBDT implementation is sklearn `HistGradientBoostingClassifier`, not XGBoost. GAT, R-GCN, and HGT_no_pool remain reported as their own models; none is aliased to a heuristic or SandWatch result.
