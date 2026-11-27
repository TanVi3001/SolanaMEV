# S-04 Verification & Data Card: Zheng et al. (ASE 2026)

**Verified at:** 2026-11-27T15:01:00Z (`2026-11-27T22:01:00+07:00`)  
**Status:** `VERIFIED_COMPLETE`

---

## 1. Publisher-Verified Citation & Metadata

- **Title:** *Demystifying Solana Bots: From GitHub Blueprints to On-Chain Fingerprints*
- **Full Authors (8):** Xiaoye Zheng, Yujing Chen, Minghao Wu, David Lo, Difan Xie, Daoyuan Wu, Xiaohu Yang, Zhiyuan Wan
- **Venue:** *Proceedings of the 41st IEEE/ACM International Conference on Automated Software Engineering (ASE '26)*, October 12–16, 2026, Munich, Germany
- **Pages:** 2869–2881 (Crossref proceedings pagination; 17-page camera-ready/arXiv PDF)
- **DOI (Crossref LIVE):** `https://doi.org/10.1145/3832783.3837522` (published `2026-10-07`)
- **Preprint (arXiv LIVE):** `arXiv:2607.28424v2` (submitted `2026-07-30`; local PDF SHA-256 `dee9a9bbfb6b93b0db2155a1856d02e1baf8aef94d48378324dccc199488e773`)
- **Paper License:** Creative Commons Attribution 4.0 International (CC BY 4.0)

### Verified BibTeX
```bibtex
@inproceedings{zheng2026demystifying,
  author    = {Zheng, Xiaoye and Chen, Yujing and Wu, Minghao and Lo, David and Xie, Difan and Wu, Daoyuan and Yang, Xiaohu and Wan, Zhiyuan},
  title     = {Demystifying Solana Bots: From GitHub Blueprints to On-Chain Fingerprints},
  booktitle = {Proceedings of the 41st IEEE/ACM International Conference on Automated Software Engineering (ASE '26)},
  pages     = {2869--2881},
  year      = {2026},
  month     = oct,
  address   = {Munich, Germany},
  publisher = {ACM},
  doi       = {10.1145/3832783.3837522},
  url       = {https://doi.org/10.1145/3832783.3837522},
  note      = {Preprint: arXiv:2607.28424v2; artifact: https://doi.org/10.5281/zenodo.21359451}
}
```

---

## 2. Zenodo Artifact Live Verification

Queried `https://zenodo.org/api/records/21359451` (and earlier version `19248227`, which resolves to `21359451`) on 2026-11-27:
- **DOI:** `https://doi.org/10.5281/zenodo.21359451`
- **Access Right:** `open` (publicly downloadable, no gate/login required)
- **License:** `cc-by-4.0`
- **Publication Date:** `2026-07-14`
- **File:** `SolanaBotDemystifyPublic.zip` (`40,933,484` bytes ≈ 39.04 MiB, `md5:b4c4acb3f1f8b7fec0954593c425d52e`)

---

## 3. Data Card: Structure, Independence, and Bias Assessment

### Two Strictly Independent Datasets (NO 1:1 Mapping)
1. **GitHub Bot Repository Corpus (586 repositories):**
   - Collected via GitHub GraphQL API (Jan 2021 – Jun 2025; two-round keyword search + manual screening + tree-sitter filtering).
   - Languages: TypeScript 48.2%, Python 17.9%, JavaScript 15.5%, Rust 14.9%, Go 1.9%.
   - Used to build the **15-category / 5-domain taxonomy** and **5-stage operational pipeline**.
2. **On-Chain Bot Address Corpus (200 baseline + 200 validation addresses):**
   - **Baseline window (Oct 1 – Nov 1, 2025):** Top-100 **Trojan** addresses from Dune Analytics DEX trading-bot leaderboard + Top-100 **SolanaMevBot** addresses from circular.bot arbitrage leaderboard (`44,118,825` total transactions retrieved via Dune SQL).
   - **Validation window (Feb 1 – Mar 1, 2026):** Top-100 **Axiom** addresses (Dune Analytics) + Top-100 **SolanaMevBot** addresses (circular.bot).
   - **Critical rule (Section 8, p. 11):** The 586 GitHub repos and 200 on-chain addresses were **collected independently and CANNOT be mapped 1:1**; correspondence is behavioral/cluster-level only.

### Sampling Bias, Coverage Gaps & Label Leakage Risks
- **Leaderboard & public-visibility bias:** High-ranked private services (e.g., **NotArb** on circular.bot) were excluded because their addresses are not publicly exposed. Top-100 leaderboard selection skews heavily toward high-volume retail bot-as-a-service platforms (Trojan, Axiom) and one public arbitrage framework (SolanaMevBot).
- **Missing taxonomy domains:** Three of the five GitHub domains (*Market Manipulation*, *On-chain Analytics*, *Tooling and Infrastructure*) are **completely absent** from the on-chain clusters.
- **Not ground-truth operator identities:** Leaderboard addresses represent users/proxies of third-party trading services, **not verified real-world MEV/sandwich operator identities**.
- **Label leakage risk in M5:** Training a GNN directly on Trojan/Axiom/SolanaMevBot leaderboard labels risks learning platform-specific fee-recipient/router artifacts rather than general MEV bot behavior.

---

## 4. Plan for M5 (Bot Fingerprinting)

- **DO NOT** use the 200 Zenodo addresses as primary supervised ground truth for M5, and **DO NOT** assign GitHub taxonomy labels 1:1 to on-chain wallets.
- **DO** use `SolanaBotDemystifyPublic.zip` (`10.5281/zenodo.21359451`) in M5 strictly as:
  1. An **auxiliary external cross-check / OOD sanity set** (testing whether our M5 HGT+Transformer trained on M3 heuristic + 1,000 manual adjudicated labels `labels_manual.csv` detects known public bot-service wallets without leaking platform router features).
  2. A **descriptive prior-work comparison** for bot taxonomy and behavioral clusters.
