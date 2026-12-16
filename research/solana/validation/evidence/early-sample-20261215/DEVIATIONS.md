# Changes after FROZEN.sha256 (early extension sample)

## E1 (2026-12-16, 23:25 +07): fewer clusters fetched at once

Change. jobs/early/early_fetch.sbatch only: default PAR, the number of clusters fetched at once per worker, from 10 to 4.
Reason: the same setting of 10 was in use when files.old-faithful.net limited the RQ2 fetch on 2026-12-16 (see D2 in
../rq2-prereg-20261213/DEVIATIONS.md). Made before any early-extension job was submitted or any of its clusters fetched,
apart from the earlier 3-cluster smoke test.

sha256 before: abfe2787bd32672f29a359b998d1572f4c9785466303112265d9ee3c8039e34b (still listed in FROZEN.sha256, which is not edited)
sha256 after:  e75098fa08056c25732890232cc89a3f62610ec8d5897b55317644d70530abad (listed in CODE_EARLY.sha256 on HPC, 11 of 11 OK)
Old copies on HPC: early_fetch.sbatch.bak_par10_20261216, CODE_EARLY.sha256.bak_par10_20261216.

Effect on results: none intended. Same plan, source, QC and analysis; only the fetch speed changes.
