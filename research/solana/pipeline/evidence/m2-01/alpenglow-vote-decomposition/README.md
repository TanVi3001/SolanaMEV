# M2-01 Alpenglow vote/non-vote feasibility evidence

This folder contains a compact, reproducible audit of the saved 256-slot e1064 pilot around the supplied slot boundary `459653000`. It checks whether the raw transactions-per-produced-block change is explained by legacy on-chain Tower-vote transactions, and measures non-vote transactions and failures separately.

## Files

- `alpenglow_vote_decomposition.py` — offline analyzer. Reads an existing run only; no RPC/CAR, collection, or HPC calls.
- `alpenglow_vote_nonvote.md` — readable results, classification rule, error distribution, outlier sensitivity, QC and limitations.
- `alpenglow_vote_nonvote.json` — full machine-readable evidence, source provenance, QC checks, error counts, and block influence data.
- `alpenglow_vote_nonvote_summary.csv` — two-row PRE/POST summary.
- `alpenglow_vote_nonvote_by_slot.csv` — one row for each of 256 requested slots, with skipped slots retained and block-level counts for produced blocks.
- `alpenglow_vote_nonvote_errors.csv` — failed transaction categories by side and classification group.
- `prior_raw_aggregate_reference.json` — unchanged copy of the earlier raw-count report used for the independent totals/mean/median comparison.
- `INPUT_SHA256SUMS.txt` — relative checksums for source manifest/QC/Parquets and the current pipeline source files. Raw/derived data are intentionally not in Git.
- `SHA256SUMS.txt` — relative checksums for the tracked evidence files in this folder (excluding this checksum file itself).

## Reproduce after clone

The source run is large and excluded from Git. Restore the exact saved run under:

`research/solana/data/derived/epoch=1064/slot_range=459652872-459653127/run=20261113T163855900320Z/`

The folder must contain `manifest.json`, `qc.json`, and the five Parquets listed in `INPUT_SHA256SUMS.txt`. From the repository root, verify the tracked package immediately after clone:

```bash
sha256sum -c research/solana/pipeline/evidence/m2-01/alpenglow-vote-decomposition/SHA256SUMS.txt
```

After restoring the ignored run, verify source inputs:

```bash
sha256sum -c research/solana/pipeline/evidence/m2-01/alpenglow-vote-decomposition/INPUT_SHA256SUMS.txt
```

The analyzer requires CPython 3.11 and `pyarrow==26.0.1`. It automatically compares raw totals/means/medians to the tracked prior report copy. In the existing E-backed `SolMEVBuilder` WSL distro, run from the repository root. This command uses `$PWD`, so it works when the clone is in a different directory:

```bash
apptainer exec --bind "$PWD:/repo" --pwd /repo --env PYTHONDONTWRITEBYTECODE=1 --env TMPDIR=/repo/research/solana/data/tmp "$PWD/research/solana/environment/build/solmev.sif" python /repo/research/solana/pipeline/evidence/m2-01/alpenglow-vote-decomposition/alpenglow_vote_decomposition.py
```

The SIF is intentionally not tracked; if it is absent after clone, build it using the existing `research/solana/environment/README.md` and `build.sh`, or run with CPython 3.11 and `pyarrow==26.0.1` installed. The script uses repository-relative defaults for the input and output. If the saved run is stored at another location inside the clone, pass `--run-dir` and `--out-dir` as repository-relative paths. The evidence output directory is fixed to this package so that generated checksums remain portable.

## Research status

This is a small feasibility pilot, not full Tier-A. The supplied boundary and window have not been independently approved or verified. Results cover legacy on-chain vote instructions, not off-chain Alpenglow consensus messages, and are descriptive rather than causal. M2-01 remains `Chờ kiểm chứng`; its two DoDs and research outcome/estimand/window are unchanged.
