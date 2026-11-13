# Repository working rules

- Read PROJECT_BRIEF.md and the matching task page before changing research code.
- Keep task IDs and milestone names aligned with the Notion tracker; do not mark a task complete without a checked artifact or recorded limitation.
- Preserve existing results. Add new summaries and evidence without overwriting prior output unless a task explicitly requests a correction.
- Keep raw CAR/block responses, Parquet datasets, local caches, container images, secrets, and machine-specific storage snapshots out of Git.
- Keep environment definitions, lockfiles, scripts, schemas, documentation, and compact reproducibility reports versioned.
- Store RPC/API credentials only in process environment variables; never commit secrets or paste them into docs.
- Do not infer Dune results from public RPC, HPC capacity from local measurements, or causal effects from descriptive evidence.
- M1 is complete within its stated scope. M2 collection is not authorized by this repository scaffold; wait for an explicit task before collecting or processing a larger dataset.
- Do not delete or move research outputs without explicit instruction. Prefer additive changes and record paths, hashes, scope, and limitations.
