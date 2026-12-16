# Reference Audit (`sections/bib.tex`) & 2025–2026 Literature Scan (2026-12-14)

> **Base file audited:** `E:\BlockChain\Slot_by_Slot__Solana_MEV_extracted\sections\bib.tex` (30 `\bibitem` entries; local mirror — Overleaf was not directly queried in this session, so re-check if Overleaf added/edited entries since sync). **`bib.tex` was NOT modified.**
> **Verification method:** Live Crossref REST API (`api.crossref.org/works/<doi>`), official arXiv Atom API (`export.arxiv.org/api/query`), direct HTTP GET checks, and web search for non-DOI entries. Every URL listed below was verified openable.

## 1. Audit of All 30 Entries in `sections/bib.tex`

| # | Key | Status | Suggested Fix / Notes | Verification Link |
|---|---|---|---|---|
| 1 | `daian2020flash` | **OK** | Matches Crossref (IEEE S&P 2020, pp. 910–927, all authors/title/DOI match). | https://doi.org/10.1109/SP40000.2020.00040 |
| 2 | `qin2022dark` | **OK** | Matches Crossref (IEEE S&P 2022, pp. 198–214). | https://doi.org/10.1109/SP46214.2022.9833734 |
| 3 | `wu2026scam` | **OK** | Matches Crossref (IEEE TDSC vol. 23, pp. 7673–7690, 2026). | https://doi.org/10.1109/TDSC.2026.3675905 |
| 4 | `huang2026flashshield` | **OK** | Matches Crossref (IEEE TDSC vol. 23, pp. 10099–10114, 2026). | https://doi.org/10.1109/TDSC.2026.3698115 |
| 5 | `yang2026bride` | **OK** | Matches Crossref (IEEE TDSC vol. 23, pp. 6275–6292, 2026). | https://doi.org/10.1109/TDSC.2026.3663308 |
| 6 | `gerzon2025jito` | **OK** | Matches Crossref (ACM IMC 2025, pp. 937–943). | https://doi.org/10.1145/3730567.3764493 |
| 7 | `heimbach2026hide` | **OK** | Matches arXiv API (`2026-09-23`, authors/title exact). | https://arxiv.org/abs/2609.28115 |
| 8 | `zheng2026bots` | **OK** | Matches Crossref (41st IEEE/ACM ASE 2026, pp. 2869–2881). | https://doi.org/10.1145/3832783.3837522 |
| 9 | `li2026solphish` | **OK** | Matches Crossref (IEEE TIFS vol. 21, pp. 757–771, 2026). | https://doi.org/10.1109/TIFS.2025.3649957 |
| 10 | `jito2025bam` | **OK** | Direct HTTP 200; page title `"Block Assembly Marketplace (BAM)"`. | https://www.helius.dev/blog/block-assembly-marketplace-bam |
| 11 | `solana2026slots` | **OK** | Confirmed live via web search (`solana.com/upgrades/reduced-slot-times`, SIMD-0525). Automated Python urllib gets HTTP 429 rate-limit from `solana.com`. Note: if SIMD-0525 is removed from main RQ2 scope, check if still cited. | https://solana.com/upgrades/reduced-slot-times |
| 12 | `solana2026alpenglow` | **OK** | Confirmed live via web search (`solana.com/upgrades/alpenglow`, SIMD-0326). Automated urllib gets HTTP 429. Check if still cited after pivot. | https://solana.com/upgrades/alpenglow |
| 13 | `budish2015fba` | **OK** | Matches Crossref (QJE vol. 130, no. 4, pp. 1547–1621, 2015). | https://doi.org/10.1093/qje/qjv027 |
| 14 | `garimidi2025mcp` | **OK** | Matches arXiv API (`2025-09-28`, authors/title exact). | https://arxiv.org/abs/2509.23984 |
| 15 | `oldfaithful` | **OK** | Direct HTTP 200; Triton One Old Faithful archive. | https://old-faithful.net |
| 16 | `heimbach2023pbs` | **OK** | Matches Crossref (ACM IMC 2023, pp. 406–420). | https://doi.org/10.1145/3618257.3624824 |
| 17 | `wang2025pof` | **OK** | Matches Crossref (ACM WWW 2025, pp. 2144–2157). | https://doi.org/10.1145/3696410.3714754 |
| 18 | `torres2024rolling` | **OK** | Matches Crossref (ACM CCS 2024, pp. 2591–2605). | https://doi.org/10.1145/3658644.3690259 |
| 19 | `schwarzschilling2023time` | **OK** | Confirmed AFT 2023, LIPIcs vol. 282, DOI `10.4230/LIPIcs.AFT.2023.30` (registered at DataCite/Dagstuhl, not Crossref) and arXiv:2305.09032 (HTTP 200). | https://arxiv.org/abs/2305.09032 |
| 20 | `ji2026timing` | **OK** | Matches Crossref (IEEE TDSC early access, pp. 1–16, 2026). | https://doi.org/10.1109/TDSC.2026.3737958 |
| 21 | `cernera2023sniper` | **OK** | Matches USENIX Security '23 official page (HTTP 200). Optional: add USENIX URL or arXiv:2206.08202. | https://www.usenix.org/conference/usenixsecurity23/presentation/cernera |
| 22 | `wu2026sandwatch` | **OK** | Matches Crossref (ACM Trans. Web vol. 20, pp. 1–24, 2026). | https://doi.org/10.1145/3787205 |
| 23 | `hu2020hgt` | **OK** | Matches Crossref (WWW 2020, pp. 2704–2710). Note: HGT model was retired in M5 v2 — remove if no longer cited in `02_related.tex`. | https://doi.org/10.1145/3366423.3380027 |
| 24 | `callaway2021did` | **OK** | Matches Crossref (J. Econometrics vol. 225, no. 2, pp. 200–230, 2021). | https://doi.org/10.1016/j.jeconom.2020.12.001 |
| 25 | `sun2021event` | **OK** | Matches Crossref (J. Econometrics vol. 225, no. 2, pp. 175–199, 2021). | https://doi.org/10.1016/j.jeconom.2020.09.006 |
| 26 | `roth2023did` | **OK** | Matches Crossref (J. Econometrics vol. 235, no. 2, pp. 2218–2244, 2023). | https://doi.org/10.1016/j.jeconom.2023.03.008 |
| 27 | `rambachan2023credible` | **OK** | Matches Crossref (Rev. Econ. Stud. vol. 90, no. 5, pp. 2555–2591, 2023). | https://doi.org/10.1093/restud/rdad018 |
| 28 | `lohr2021sampling` | **OK** | Matches Crossref (3rd ed., CRC Press, 2021). | https://doi.org/10.1201/9780429298899 |
| 29 | `kelkar2023themis` | **OK** | Matches Crossref (ACM CCS 2023, pp. 475–489). | https://doi.org/10.1145/3576915.3616658 |
| 30 | `anza2025alpenglow` | **SAI** | Missing individual authors and URL. Suggest updating to: `Q.~Kniep, J.~Sliwinski, and R.~Wattenhofer, ``Solana Alpenglow consensus,'' Anza white paper, May 2025. [Online]. Available: https://github.com/rogerANZA/Alpenglow-White-Paper` (HTTP 200). | https://github.com/rogerANZA/Alpenglow-White-Paper |

**Summary:** 29/30 **OK**, 1/30 **SAI** (`anza2025alpenglow`: missing individual authors and URL).

## 2. Verified 2025–2026 Papers to Consider Citing

All links below were verified live (HTTP 200) via the arXiv API and direct GET on 2026-12-14.

### Solana MEV / Sandwich Attacks
1. **Xuanming Liu, Yujing Chen, Zhiyuan Wan, Guangyu Peng**, *"Into a Darker Forest: Unveiling and Quantifying Sandwich Attacks on Solana"*, arXiv:2612.13805 (Dec 2026) — https://arxiv.org/abs/2612.13805
   - Directly relevant concurrent measurement of Solana sandwich attacks; should be positioned in Section II alongside `gerzon2025jito` and `heimbach2026hide` to contrast with our chance-controlled strict rule and causal BAM design.

### Jito BAM
- **KHÔNG TÌM THẤY** peer-reviewed or arXiv papers specifically measuring or evaluating Jito's Block Assembly Marketplace (BAM) as of 2026-12-14 (`all:"Block Assembly Marketplace"` returned 0 results on arXiv). The existing Helius technical report (`jito2025bam`) remains the primary technical reference.

### Multiple Concurrent Proposers (MCP)
2. **Steven Landers, Benjamin Marsh**, *"MEV in Multiple Concurrent Proposer Blockchains"*, arXiv:2511.13080 (Nov 2025) — https://arxiv.org/abs/2511.13080
   - Directly analyzes new MEV vectors (same-tick duplicate steals and proposer races) under MCP architectures, providing theoretical context for our R4 counterfactual replay ($k = 2, 4, 8$).
3. **Alejandro Ranchal-Pedrosa, Benjamin Marsh, Lefteris Kokoris-Kogias, Alberto Sonnino**, *"Sedna: Sharding transactions in multiple concurrent proposer blockchains"*, arXiv:2512.17045 (Dec 2025) — https://arxiv.org/abs/2512.17045
   - Proposes transaction sharding across concurrent proposers to mitigate duplicate-inclusion races, complementing our R4 uniform-routing assumption and its limitations.

### Batch Auctions & DEX Ordering Design
4. **William Diamond, Fatima Elsheimy, Dahlia Malkhi, Geoff Ramseyer**, *"FirstSwap: Pre-Consensus Trade Approvals for Decentralized Market Design"*, arXiv:2611.10254 (Nov 2026) — https://arxiv.org/abs/2611.10254
   - Proposes pre-consensus batch-style trade approvals to reduce ordering MEV on decentralized exchanges, directly relevant to our R2 batch-auction mitigation analysis.
5. **Mitchell Marfinetz**, *"Hybrid Genetic Algorithm for Optimal User Order Routing: Multi-Objective Solver Optimization in CoW Protocol Batch Auctions"*, arXiv:2510.21647 (Oct 2025) — https://arxiv.org/abs/2510.21647
   - Studies solver optimization in deployed DeFi uniform-price batch auctions (CoW Protocol), illustrating practical batch-clearing trade-offs next to our R2 replay.
