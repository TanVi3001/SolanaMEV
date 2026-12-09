# Step 2 Inter-Rater Adjudication Record (14/14 Disagreements Resolved)

- **Pre-adjudication agreement (Pass-2 Vi vs Annotator #2 BlockChainist, n=100):** `86.0%` raw agreement, four-class Cohen's `κ = 0.753521` (`0.75`), `14` disagreements.
- **Post-adjudication resolution:** `14/14` resolved (`5 positive`, `9 negative`, `0` remaining).
- **Final 100-item consensus distribution:** `positive=25`, `negative=64`, `ambiguous=11`, `insufficient_evidence=0`.
- **Agreement with final consensus:** Pass-2 (Vi) = `87/100`; Annotator #2 (BlockChainist) = `99/100` (differs only on borderline 55% close-ratio `M304-0058`).
- **Adjudicated CSV SHA-256:** `24ce678d0b8e428c373754341e9e517697d1b3e773d6f007507081aa7c29745b`

## Adjudicated 14 Disagreements

| Sample | Stratum | Pass-1 (Vi) | Pass-2 (Vi) | Annotator #2 (BlockChainist) | Adjudicated | Rule | Rationale |
|---|---|---|---|---|---|---|---|
| M304-0001 | `flagged_m3_02` | negative | ambiguous | negative | **negative** | `R_MAJORITY_NEG` | Pass-1 (Vi) and Annotator #2 (BlockChainist) both labeled negative: 3 distinct signers / OTHER leg with no confirmed base-target swap on the same pair. |
| M304-0002 | `unflagged_negative_pool` | insufficient_evidence | insufficient_evidence | negative | **negative** | `R_UNFLAGGED_EMPTY` | Unflagged negative-pool item with no candidate frontrun/backrun signatures; full-slot scan confirms no same-wallet sandwich bracket around victim. |
| M304-0004 | `unflagged_negative_pool` | negative | insufficient_evidence | negative | **negative** | `R_UNFLAGGED_EMPTY` | Unflagged negative-pool item; Pass-1 (Vi) and Annotator #2 both labeled negative after full-slot scan found no frontrun/backrun pair. |
| M304-0010 | `flagged_m3_02` | ambiguous | ambiguous | negative | **negative** | `R_ALG1_DIRECTION` | Candidate leg marked OTHER / missing base-target delta on the same pair; fails Algorithm 1 swap-pair requirement. |
| M304-0019 | `flagged_m3_02` | positive | ambiguous | positive | **positive** | `R_MAJORITY_POS` | Pass-1 (Vi) and Annotator #2 both labeled positive; same signer buys/sells target around victim within 2-slot window with net positive base and 93.28% back/front ratio (within 10% close-volume tolerance). |
| M304-0035 | `unflagged_negative_pool` | negative | insufficient_evidence | negative | **negative** | `R_UNFLAGGED_EMPTY` | Unflagged negative-pool item; Pass-1 (Vi) and Annotator #2 both labeled negative after full-slot scan found no frontrun/backrun pair. |
| M304-0036 | `flagged_m3_02` | ambiguous | ambiguous | negative | **negative** | `R_ALG1_DIRECTION` | Pool flow shows frontrun selling target while victim and backrun buy target (no sandwich bracket); fails Algorithm 1 opposite-direction condition. |
| M304-0052 | `unflagged_negative_pool` | negative | insufficient_evidence | negative | **negative** | `R_UNFLAGGED_EMPTY` | Unflagged negative-pool item; Pass-1 (Vi) and Annotator #2 both labeled negative after full-slot scan found no frontrun/backrun pair. |
| M304-0054 | `flagged_m3_02` | positive | negative | positive | **positive** | `R_MAJORITY_POS` | Pass-1 (Vi) and Annotator #2 both labeled positive; same signer brackets victim within 4-slot window with matched volume and net positive base. |
| M304-0058 | `flagged_m3_02` | ambiguous | negative | positive | **negative** | `R_ALG1_CLOSE_VOL` | Conservative Algorithm 1 rejection: Pass-2 (Vi) measured back/front volume ratio at only 55% (45% shortfall), exceeding close-volume tolerance eps. |
| M304-0069 | `flagged_m3_02` | positive | ambiguous | positive | **positive** | `R_MAJORITY_POS` | Pass-1 (Vi) and Annotator #2 both labeled positive; same signer brackets victim within 3-slot window with matched volume and net positive base. |
| M304-0077 | `unflagged_negative_pool` | ambiguous | ambiguous | negative | **negative** | `R_UNFLAGGED_EMPTY` | Unflagged negative-pool item with no candidate frontrun/backrun signatures; full-slot scan confirms no sandwich bracket around victim. |
| M304-0087 | `flagged_m3_02` | positive | ambiguous | positive | **positive** | `R_MAJORITY_POS` | Pass-1 (Vi) and Annotator #2 both labeled positive; same signer brackets victim within 2-slot window with matched volume and net positive base. |
| M304-0093 | `flagged_m3_02` | positive | ambiguous | positive | **positive** | `R_MAJORITY_POS` | Pass-1 (Vi) and Annotator #2 both labeled positive; same signer brackets victim within 4-slot window with matched volume and net positive base. |
