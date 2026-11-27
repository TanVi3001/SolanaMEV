# S-06 Monthly Concurrent Work & Research Gap Log — 2026-11

**Checked at:** 2026-11-27T15:29:00Z (`2026-11-27T22:29:00+07:00`)  
**Owner:** Lê Tấn Vĩ  
**Source:** Live arXiv API query (`export.arxiv.org/api/query`, sorted by `submittedDate` descending).

---

## 1. Queries Executed
1. `all:"Solana" AND (all:"MEV" OR all:"sandwich")`
2. `all:"Alpenglow" AND all:"Solana"`
3. `all:"sandwich attack" AND (all:"DeFi" OR all:"blockchain")`

---

## 2. Relevant Preprints Identified (2025–2026)

| Submitted | arXiv ID | Authors | Title | Relevance & Overlap Assessment |
|---|---|---|---|---|
| 2026-09-23 | `arXiv:2609.28115v1` | Heimbach, Solmaz, Öz, Torres | *No Place to Hide: An Analysis on Protected Order Flow Sandwich Attacks* | **Closest concurrent work.** Descriptive 3-year cross-chain study ending 2026-06-30. Does **not** cover SIMD-0525 200ms steps, Alpenglow (2026-10), causal DiD/event-study, or counterfactual replay. |
| 2026-09-01 | `arXiv:2609.00837v1` | He, Qiu, Liu | *Breaking Cycles for Scalable Fair Ordering in Blockchain Systems* | Fair-ordering consensus theory; useful context for RQ3 mitigation discussion, no Solana empirical measurement. |
| 2026-07-30 | `arXiv:2607.28424v2` | Zheng et al. (ASE '26) | *Demystifying Solana Bots: From GitHub Blueprints to On-Chain Fingerprints* | Published at ASE '26 (`10.1145/3832783.3837522`, verified in `S-04`). Taxonomy + 200 leaderboard addresses; no network-scale GNN fingerprint or causal protocol study. |
| 2026-07-13 | `arXiv:2607.11496v1` | Chen, Zheng, Li | *Time Is Money: Incentivized Causal Transaction Ordering* | Theoretical ordering mechanism; no Solana MEV measurement. |
| 2026-04-08 | `arXiv:2604.07568v2` | Wang | *MEV-ACE: Identity-Authenticated Fair Ordering for Proposer-Controlled MEV Mitigation* | Fair-ordering mitigation proposal; relevant to Related Work / RQ3 context. |
| 2025-11-19 | `arXiv:2511.15245v2` | Li, Sun, Yuu | *The Walls Have Ears: Unveiling Cross-Chain Sandwich Attacks in DeFi* | Cross-chain sandwich measurement; distinct from our single-chain Solana protocol-upgrade causal study. |

---

## 3. Research Gap Status (November 2026)

- **No new concurrent arXiv preprint** as of 2026-11-27 performs causal measurement of Solana MEV across **BAM**, **SIMD-0525 slot-time reductions (400→200 ms)**, or **Alpenglow (Votor)**, nor counterfactual replay (`R0–R4`) on real Solana slots.
- **Core research gap remains intact.** Next scheduled monthly check: **December 2026**.
