# Build status — 2026-11-13

## Result

M1-01 is **complete for the CPU laptop environment**. The SIF was built on Ubuntu 24.04 WSL2 with Apptainer 1.5.5, the packaged smoke test passed, and a retained Solana block CSV was read inside the SIF by both Polars and DuckDB. HPC and GPU/MIG validation remain untested.

- SIF: `build/solmev.sif` (431,628,288 bytes)
- Runtime smoke report: `build/smoke.json` (`status: PASS`)
- Package/build manifest: `build/versions.txt` (33 installed packages, pinned build-tool and SIF hashes)
- SIF SHA-256: `97a5669c53f92e4b0897c2b9fcce547a05f4a724d26370759ad777195edaa834`
- Sample-data smoke: `sample_data_smoke.py` read 290 CSV rows; Polars and DuckDB counts matched.

## Checks completed

- `uv lock --check --python 3.11` — passed; 36 packages resolve from the committed lockfile.
- `bash -n build.sh` — passed.
- `python -m py_compile smoke_test.py` — passed.
- The Apptainer build completed, ran the `%test` smoke test, converted the sandbox to SIF, then ran the smoke test again from the SIF; both reported `PASS`.
- `sample_data_smoke.py` ran through the SIF against `learning/day03/block_transactions.csv`; both engines read 290 rows with columns `slot`, `tx_index`, and `signature`.
- The official `uv` 0.13.5 Linux archive checksum is checked by `build.sh` before use.

## Local build attempts

The original `Ubuntu` WSL distro failed to start after earlier builds. At that point Windows reported 0 bytes free on C:, and the failed build logs showed `Read-only file system`. The distro was left registered and untouched. A separate Ubuntu 24.04 WSL2 distro named `SolMEVBuilder` was installed at `E:\WSL\SolMEVBuilder`, where E: had free space. Building there succeeded. The build script uses the committed lock with caching disabled to avoid filesystem-specific cache behavior.

## Remaining checks and boundary

The image is CPU-only. The smoke report records `torch_cuda_available: false` and `torch_cuda_build: null`; GPU/MIG training is not validated. UIT HPC has not been tested. The sample CSV check is a small environment exercise, not the CAR reader, Parquet pipeline, or 2,000-slot task from the broader M1 checklist.
