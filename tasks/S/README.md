# Kiểm tra bổ sung — Xác minh nguồn & hạ tầng

**Notion status snapshot (2026-11-14):** S-01 Chờ kiểm chứng; other task statuses shown per row.

This folder mirrors the milestone page in Notion. The checklist below is a task frame; it does not claim implementation or completion.

| ID | Subtask | Status | Notion page |
|---|---|---|---|
| S-01 | Kiểm chứng feature gate và mốc các nâng cấp giao thức | Chờ kiểm chứng | Finalized RPC confirms slot-time gates/effects e1020/e1024/e1037/e1053 and Alpenglow handoff at slot 459,653,000. BAM launch announcement is verified, but e854 has 0/699 observed status; treatment window remains unresolved. [Timeline](../../research/solana/validation/protocol-timeline-20261113.md) |
| S-02 | Xác minh paper SandWatch và định danh baseline | Hoàn thành | SandWatch verified published in ACM TWEB 20(4) Art. 43 (Nov 2026), DOI `10.1145/3787205`, GitHub `fduwch/SandWatch` HTTP 200; GasTrace verified in IEEE ICWS 2024 (`10.1109/ICWS62655.2024.00181`) + `arXiv:2405.19971v2`. Both are Ethereum-only; restored SandWatch & retained GasTrace with strict no-transfer rule. [Report](../../research/solana/validation/s02-sandwatch-gastrace-verification-20261127.md) |
| S-04 | Xác minh Zheng et al. ASE 2026 và artifact bot | Hoàn thành | 8 authors & ACM ASE '26 DOI `10.1145/3832783.3837522` (pp. 2869–2881) verified; Zenodo `10.5281/zenodo.21359451` open CC-BY-4.0 (`SolanaBotDemystifyPublic.zip`, 40.93 MB). 586 repos & 200 addresses are independent (no 1:1 mapping); M5 auxiliary/OOD-only plan recorded. [Data Card](../../research/solana/validation/s04-zheng-ase2026-datacard-20261127.md) |
| S-03 | Kiểm tra metadata và DOI của tài liệu tham khảo | Hoàn thành | All 21/21 `\bibitem` entries in Overleaf `main.tex` (`[1–5]`, `[16–21]` + Solana core) verified live via Crossref/arXiv/USENIX PDF; 0 undefined citations, 0 fabricated DOIs; 3 minor M7-05 metadata upgrades documented. [Report](../../research/solana/validation/s03-bibliography-verification-20261127.md) · [BibTeX](../../research/solana/validation/s03-verified-references-20261127.bib) |
| S-06 | Theo dõi concurrent work, kiểm tra giả thuyết hằng tháng | Đang làm | 2026-11 arXiv sweep complete: no new causal Solana BAM/200ms/Alpenglow MEV study found; core research gap intact. [Log 2026-11](../../research/solana/validation/s06-arxiv-research-log-202611.md) (SHA-256 `2523a739ca52c63107ffbb951ff619d62425ffda52718f2e46ea496121e5ed3b`). |
| S-05 | Kiểm tra quota HPC và khả năng chạy MIG / sbatch | Chờ kiểm chứng | [Open](https://app.notion.com/p/41696678cf8c81e09b89f8efb261b692) |

When work starts, add implementation links, evidence, methods, and limitations here. Keep task status aligned with the Notion tracker.

## S-01 proposal update — 2026-11-14

The verified slot-time effect boundaries are 440,640,000 (e1020), 442,368,000
(e1024), 447,984,000 (e1037), and 454,896,000 (e1053). Alpenglow's feature
gate at 459,648,000 is separate from the verified consensus handoff at
459,653,000. The manifest proposes adjacent full-epoch pairs and separate
128-slot pre/post engineering pilots around each slot-time boundary. These are
not causal-window approvals. The existing 256-slot Alpenglow boundary pilot is
linked as collected evidence.

The 2025-09-25 BAM announcement is not a validator-level treatment date. The
candidate e854 panel has zero observed BAM status cells, so no BAM causal window
is proposed and e854 remains excluded as a treated/control boundary.

- [Proposed window manifest](../../research/solana/validation/research-window-proposal-20261114.json), SHA-256 `e2a4f99c81c08d874ba3ac55b9fd609c5c77e50b6e7f1640c555a34161e25df5`.
- [Human-readable proposal](../../research/solana/validation/research-window-proposal-20261114.md), SHA-256 `82916828e0dfa7b9b1de97d0121b575fe8c15ea4aa9d959dac82f5a20bbfb293`.
- [Run and independent-check report](../../research/solana/validation/research-window-proposal-verification-20261114.json), SHA-256 `3e34d8f0c731005b2d26cabd24b408ff03f4171aab2e6773e0e8a482d8722ecd`.
- Generation and four unit tests passed twice; independent PowerShell boundary/BAM checks returned zero errors.

**Status remains Chờ kiểm chứng.** Group approval, sampling-frame/outcome decisions, and S-05 resource/access verification are still required before full Tier-A collection.

## S-01 Tier-A window approval — 2026-11-27

Lê Tấn Vĩ approved the Tier-A window scope (`APPROVED_TIER_A_WINDOW_SCOPE`):

- **Approved Tier-A epochs (10 full epochs, 5 adjacent pre/post pairs):** `e1019–e1020` (350 ms), `e1023–e1024` (300 ms), `e1036–e1037` (250 ms), `e1052–e1053` (200 ms), and `e1063–e1064` (Alpenglow).
- **BAM (`e854`):** Excluded as a treated/control BAM boundary (`0/3,711` observed status cells in `M2-04`); BAM staggered DiD remains separated for epochs with verified validator-level status coverage.
- **Alpenglow estimands:** Both the adjacent-epoch pair (`e1063` vs `e1064`, with the 5,000-slot gate-to-handoff interval `[459648000, 459653000)` explicitly tagged) and the slot-level handoff boundary (`459,653,000`) are retained as separate estimands; the M4 `e1056–e1072` event-study scope is preserved.
- **Missingness & denominator:** Indexed skips tracked separately from fetch/RPC errors; no imputation; failed transactions and unsupported DEX candidates preserved; primary denominator is eligible swaps (`Y = sandwich / 10^4 eligible swaps`).

Artifacts (additive; prior drafts preserved unmodified):
- [Approved Tier-A manifest (JSON)](../../research/solana/validation/tier-a-window-approval-20261127.json), SHA-256 `9f55106869ffe466e328767f112016d5e1337d5be6d41ea58d2ac0c9328754c4`.
- [Approved Tier-A decision record (MD)](../../research/solana/validation/tier-a-window-approval-20261127.md), SHA-256 `6378678328066b99f4cd7f20a2788238e11ecb3842923cd397ed907d512073c0`.

**Status remains Chờ kiểm chứng** because historical per-validator BAM adoption timing remains unknown and `S-05` storage/compute verification is still open.
