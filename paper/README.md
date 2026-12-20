# IEEE TDSC Manuscript Source (`paper/`)

This directory contains the complete, self-contained 12-page `IEEEtran` LaTeX source and vector PDF figures for:

> **Slot by Slot: Empirical and Causal Measurement of MEV on Solana across BAM, 200 ms Slots, and Alpenglow, with Counterfactual Replay of Mitigations**
> Tan-Vi Le and Tuan-Dung Tran (University of Information Technology, VNU-HCM)

## Contents

- `paper.tex` — Root LaTeX document (`\documentclass[journal]{IEEEtran}`, `hidelinks` hyperref).
- `smev-macros.tex` — Shared math and formatting macros.
- `sections/01_intro.tex` through `sections/09_appendix.tex` — All manuscript sections and Appendixes A–B.
- `sections/bib.tex` — 29 verified references in exact reading order (`[1]`–`[29]`).
- `figures/` — Vector PDF figures (`Fig1.pdf`, `Fig2.pdf`, `fig3_rq2_bam.pdf`).
- `SHA256SUMS.txt` — SHA-256 digests of the frozen manuscript files.

## Building the 12-Page PDF

```bash
cd paper
pdflatex paper.tex
pdflatex paper.tex
```

The manuscript compiles cleanly to **12 pages** with **0 errors**, **0 warnings**, and **0 `Overfull \hbox`**.

## Regenerating Figure 3

Figure 3 (`figures/fig3_rq2_bam.pdf`) can be regenerated directly from the locked confirmatory JSON outputs:

```bash
python research/solana/plot_all_final_charts_20261219.py
```
