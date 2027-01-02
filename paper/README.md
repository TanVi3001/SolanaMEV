# IEEE TDSC Manuscript & Supplemental Material (`paper/`)

This directory contains the self-contained `IEEEtran` (`10pt,journal,compsoc`) LaTeX source, vector PDF figures, and compiled PDFs for:

> **Auditing Solana Sandwich Attacks Across Protocol Upgrades via Cluster Sampling and Counterfactual Replay**
> Tan-Vi Le, Minh-Trong Tra, and Tuan-Dung Tran (University of Information Technology, VNU-HCM)

## Contents

- `paper.tex` — Main manuscript (`19` pages, IEEE CS Transactions double-column format).
- `supplemental.tex` — Standalone Supplemental Material (`6` pages: Formal Proofs `S.1`, Reproduction Guide & Hyperparameters `S.2`, Consolidated Robustness Tables `S-I`–`S-IV`).
- `sections/01_intro.tex` through `sections/08_conclusion.tex`, `sections/bib.tex` — Modular manuscript sections and verified IEEE bibliography (40/40 monotonic order).
- `figures/` — Six embedded-font vector PDF figures (`Fig1.pdf`, `Fig2.pdf`, `fig3_rq2_bam.pdf`, `fig4_rq1_gate_migration.pdf`, `fig5_rq2_simd_alpenglow.pdf`, `fig6_rq3_pareto.pdf`).
- `paper.pdf` — Pre-compiled 19-page main manuscript (v6.4, 3 authors, 0 Errors / 0 Warnings / 0 Overfull).
- `supplemental.pdf` — Pre-compiled 6-page supplemental document (v6.4, 3 authors, 0 Errors / 0 Warnings / 0 Overfull).
- `SHA256SUMS.txt` — Frozen SHA-256 digests for all 20 manuscript, figure, response-letter, and compiled PDF files.

## Building from Source

```bash
cd paper
pdflatex -interaction=nonstopmode paper.tex
pdflatex -interaction=nonstopmode paper.tex

pdflatex -interaction=nonstopmode supplemental.tex
pdflatex -interaction=nonstopmode supplemental.tex
```
