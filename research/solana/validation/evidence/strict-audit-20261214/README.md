# Blind human audit of strict-rule round trips (sample built 2026-12-14, not yet labelled)

Builder: `validation/build_strict_audit_sample.py` (seed 20261214, design fixed before labelling).
90 items from the 546 Tier B clusters, shuffled, neutral ids S001-S090:
A 40 main-class cases from epochs < 920 (passing bands), B all 14 main-class cases from epochs >= 920 (failing
bands), C 20 same-slot-distant, D 16 span-1 round trips. Stratum, class, epoch and Jito result are in
`sample/key.csv` only. **Do not give key.csv to annotators.**

Annotators get `sample/annotator_1.xlsx` or `annotator_2.xlsx` plus `sample/GUIDE.md`, and label independently.
Planned analysis (after both files come back): share labelled sandwich per stratum with Wilson 95% intervals,
Cohen's kappa between annotators, then adjudication of disagreements. Expected reading: A high, C/D low; B tells
whether late-epoch main-class cases are real attacks or coincidences (the chance-control check says coincidence).

## Update (same day, before any labelling): reduced to strata A and B
Existing human labels (Gia Bảo, Xuân Anh; closure-20261208-v4, labels_manual*.csv) were made for the old M3-02
detector on Tier A and share no transaction with any strict-rule case (checked: 0 overlaps), so they cannot measure
the strict rule. To save annotator time, the sample sent out is `sample_AB/` (54 items: the same 40 A and 14 B
cases as in `sample/`, re-numbered and re-shuffled). `sample/` (90 items) is kept but not used.
Files sent: GiaBao.xlsx = sample_AB/annotator_1.xlsx, XuanAnh.xlsx = sample_AB/annotator_2.xlsx, GUIDE.md.

## Correction and withdrawal (2026-12-15): not sent, not needed
The statement above that existing labels share no transaction with strict-rule cases is wrong: that check read only
the old CSV files. The version 2 set (`data/derived/label_v2/`, 60 main + 5 practice cases, built for the strict rule)
was labelled by both people and returned on 2026-12-13: kappa 0.71 [0.57, 0.85] on first submissions, 20/20
main-class cases labelled sandwich by both. See "Human labels, version 2" in `strict-rule-20261212/README.md`.
Both samples here are therefore withdrawn; nothing was sent to annotators and no labels exist for them.
What version 2 does not cover: of the 14 main-class cases from epochs >= 920, one is in version 2 (N36, sandwich by
both) and two are in version 1 (drafts, not usable as human labels); 11 were never shown. Such labels would confirm
the form of a case, not exclude a chance match, so they cannot replace the chance controls by epoch band.
