# S-02 Verification: SandWatch (ACM TWEB 2026) & GasTrace (IEEE ICWS 2024)

**Verified at:** 2026-11-27T15:01:00Z (`2026-11-27T22:01:00+07:00`)  
**Status:** `VERIFIED_COMPLETE`  
**Correction to `todo.docx` (2026-11-12):** The earlier note stating *"SandWatch (ACM TWEB 2026) — KHÔNG tìm thấy công bố này"* is **superseded**. SandWatch is a real, peer-reviewed publication in *ACM Transactions on the Web* (Vol. 20, No. 4, Article 43, November 2026), verified both from the full local PDF and live via the Crossref API, with a live public GitHub repository.

---

## 1. Publisher-Verified Metadata Comparison

| Field | SandWatch | GasTrace |
|---|---|---|
| **Title** | SandWatch: Towards Detecting Sandwich Attacks in Ethereum Using a Dual-Task Graph Neural Network | GasTrace: Detecting Sandwich Attack Malicious Accounts in Ethereum |
| **Authors** | Changhao Wu, Luyu Chen, Kai Wang, Weili Han, Hongfeng Chai (Fudan University) | Zekai Liu, Xiaoqi Li, Hongli Peng, Wenkai Li (Hainan University) |
| **Published Venue** | *ACM Transactions on the Web* (ACM Trans. Web), Vol. 20, No. 4, Article 43 (November 2026) | *2024 IEEE International Conference on Web Services (ICWS)* |
| **Pages** | 43:1–43:24 (24 pages; Crossref `page: 1-24`) | 1409–1411 |
| **DOI (Crossref LIVE)** | `10.1145/3787205` (published online `2026-09-17`) | `10.1109/ICWS62655.2024.00181` (published `2024-07-07`) |
| **Preprint / Version** | Published journal version (`SandWatch.pdf`, 24 pp., SHA-256 `02688e8c80f27fb4bcc56adafab7f366318d38a7bebd0abe7853bd5ad2753025`) | `arXiv:2405.19971v2` (updated `2024-06-09`; `GasTrace.pdf`, 4 pp., SHA-256 `3536efe9a3c36f2030de4ff6fd5185ac38df4007a3fee090dd74de60737f8262`) |
| **Public Code / Artifact** | `https://github.com/fduwch/SandWatch` (**HTTP 200 LIVE**, checked 2026-11-27) | `https://doi.org/10.6084/m9.figshare.25142996` (**LIVE Figshare**, redirects to article 25142996) |
| **Target Chain / Scope** | **Ethereum only** (mempool pre-execution + on-chain Jan–May 2024; 2-layer shared GCN Dual-GNN + PU learning) | **Ethereum only** (13 Gas & tx-stat features + RBF-SVM → GAT cascade) |
| **Reported Ethereum Metrics** | F1 = 99.78% (benchmark), recall = 98.63% (deployment, 563,453 sandwiches) | Accuracy = 96.73%, F1 = 95.71% (account classification) |

---

## 2. Scope Boundary & Baseline Decision for SolanaMEV

1. **Restore SandWatch (`10.1145/3787205`) to the paper's Related Work and M5 baseline framing.** It is the closest peer-reviewed GNN sandwich-detection framework (Dual-GNN + PU learning) and directly supports our M5 comparison against graph baselines.
2. **Retain GasTrace (`10.1109/ICWS62655.2024.00181`, `arXiv:2405.19971v2`) as a secondary Ethereum account-level GAT/SVM baseline** (and update its citation from preprint-only to its published IEEE ICWS 2024 proceedings record).
3. **Strict Ethereum ≠ Solana boundary (do not conflate):**
   - Neither SandWatch nor GasTrace evaluates Solana. SandWatch relies on Ethereum's public mempool pre-execution and EVM token-transfer graphs; GasTrace relies on Ethereum gas-price volatility.
   - Solana is mempool-less (Gulf Stream), uses compute-unit priority fees + Jito tips, and has multi-instruction account-locked transactions.
   - Therefore, **Ethereum metrics (e.g., 99.78% F1, 95.71% F1) must NEVER be cited as Solana performance**. Any baseline comparison in M5 must re-implement/adapt the graph architecture (GCN/GAT) on our Solana feature schema and evaluate on our Solana splits.

---

## 3. Verified BibTeX

```bibtex
@article{wu2026sandwatch,
  author  = {Wu, Changhao and Chen, Luyu and Wang, Kai and Han, Weili and Chai, Hongfeng},
  title   = {SandWatch: Towards Detecting Sandwich Attacks in Ethereum Using a Dual-Task Graph Neural Network},
  journal = {ACM Transactions on the Web},
  volume  = {20},
  number  = {4},
  articleno = {43},
  numpages = {24},
  pages   = {43:1--43:24},
  month   = nov,
  year    = {2026},
  doi     = {10.1145/3787205},
  url     = {https://doi.org/10.1145/3787205}
}

@inproceedings{liu2024gastrace,
  author    = {Liu, Zekai and Li, Xiaoqi and Peng, Hongli and Li, Wenkai},
  title     = {GasTrace: Detecting Sandwich Attack Malicious Accounts in Ethereum},
  booktitle = {2024 IEEE International Conference on Web Services (ICWS)},
  pages     = {1409--1411},
  year      = {2024},
  doi       = {10.1109/ICWS62655.2024.00181},
  url       = {https://doi.org/10.1109/ICWS62655.2024.00181},
  note      = {Preprint: arXiv:2405.19971v2; artifact: https://doi.org/10.6084/m9.figshare.25142996}
}
```
