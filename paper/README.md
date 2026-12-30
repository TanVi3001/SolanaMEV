# IEEE TDSC Manuscript & Supplemental Material (`paper/`)

This directory contains the self-contained `IEEEtran` (`10pt,journal,compsoc`) LaTeX source, vector PDF figures, and compiled PDFs for:

> **Auditing Solana Sandwich Attacks Across Protocol Upgrades via Cluster Sampling and Counterfactual Replay**
> Tan-Vi Le and Tuan-Dung Tran (University of Information Technology, VNU-HCM)

## Contents

- `paper.tex` — Main manuscript (`18` pages, IEEE CS Transactions double-column format).
- `supplemental.tex` — Standalone Supplemental Material (`5` pages: Formal Proofs `S.1`, Reproduction Guide & Hyperparameters `S.2`, Consolidated Robustness Tables `S-I`–`S-IV`).
- `sections/01_intro.tex` through `sections/08_conclusion.tex`, `sections/bib.tex` — Modular manuscript sections and verified IEEE bibliography.
- `figures/` — Six embedded-font vector PDF figures (`Fig1.pdf`, `Fig2.pdf`, `fig3_rq2_bam.pdf`, `fig4_rq1_gate_migration.pdf`, `fig5_rq2_simd_alpenglow.pdf`, `fig6_rq3_pareto.pdf`).
- `Auditing_Solana_Sandwich_Attacks_v3.1.1_tdsc.pdf` — Pre-compiled 18-page main manuscript.
- `Supplemental_Material_v3.1.0_p22_tdsc.pdf` — Pre-compiled 5-page supplemental document.
- `SHA256SUMS.txt` — Frozen SHA-256 digests for all 17 source and figure files.

## Building from Source

```bash
cd paper
pdflatex -interaction=nonstopmode paper.tex
pdflatex -interaction=nonstopmode paper.tex

pdflatex -interaction=nonstopmode supplemental.tex
pdflatex -interaction=nonstopmode supplemental.tex
```
