# M2 final GO / NO-GO — 2026-11-14

## Decision

**NO-GO for declaring M2 complete or starting M3.** Current acceptance is **2/6**, with M2-04 and M2-05 complete within their accepted scope. M2-01, M2-02, M2-03, and M2-06 remain `Chờ kiểm chứng`. No task status was promoted.

| Task | DoD met | DoD still missing | Run 1 / Run 2 | Independent check | Status |
|---|---|---|---|---|---|
| M2-01 | Source preflight, bounded pilots, pilot provenance/QC; vote/non-vote feasibility evidence | Full Tier-A data and completeness across final approved windows; S-01 window/estimand is not recorded as approved; no full-scope checksum/uniqueness report | e1020 engineering pilot rerun twice with matching outputs. Full collection not run. | Public RPC spot-check 3/3 for pilot; committed Alpenglow decomposition and QC artifacts. In that 128-slot-per-side pilot, raw tx/produced block fell 55.140% (975.556→437.633); legacy vote tx/block fell 649.879→0 while non-vote tx/block rose 34.376% (325.677→437.633). | **BLOCKED / partial** |
| M2-02 | Frozen seed/frame, reproducible 40-epoch sampling plan, bounded sample/buffer pilot | Full 40-epoch Tier-B Parquet and full coverage/DEX/leader/rare-event report | Two idempotent rechecks of 8 J1 units, 12 bounded ranges; no full Tier-B run. | Sampling manifest/window fingerprints, hashes, QC and 4/4 public RPC pilot checks reconcile. | **BLOCKED / partial** |
| M2-03 | Parser/source path and three-epoch schedule pilot; sampled identity check | Verified complete e1020/e1024 mapping; independent completeness report for required epochs; e1064 −590 discrepancy resolved | Saved bounded schedule rechecks pass; 128-slot RPC samples pass twice. New 10k-chunk full-epoch attempt did not return on its first request and was cancelled; no Run 2. | 849/849 sampled produced-block identities; sampled `getBlocks` windows match Old Faithful. No independent full-epoch set check. | **BLOCKED** |
| M2-04 | Accepted source/coverage audit DoD | None within accepted scope | Existing result retained; regression only. | 236,971/236,971 overlap cells match; limits are documented. | **VERIFIED_COMPLETE** |
| M2-05 | Local J1 idempotency/checkpoint/resume/retry behavior in accepted scope | None within accepted local scope | Existing accepted smoke retained; regression only. | Saved smoke and local integration evidence; no Slurm/HPC claim. | **VERIFIED_COMPLETE** |
| M2-06 | Bounded range QC, Table 2, decoder output, provenance/checksum checks | Full-scope QC over complete approved Tier-A/B datasets; full DEX/pool denominator; Dune export where required | Latest two offline validations match for quality/Table 2/DEX outputs; 43/43 unit tests pass twice. | 59 SHA sidecars plus row/hash/metadata checks; artifacts are repeatable. | **BLOCKED / partial** |

## Resource and dependency gate

| Gate | Result | Evidence / consequence |
|---|---|---|
| Local disk for full Tier A | **NO-GO** | About 29.5 GB free on E at audit; M1-05 projects about 818.8 GB raw+Parquet for one full epoch, before backup. Estimate is extrapolated from one measured pilot. |
| UIT HPC / S-05 | **NOT VERIFIED** | No verified account quota, Slurm access, or GPU/MIG allocation. No job was submitted. |
| S-01 research window | **NOT APPROVED IN CURRENT RECORD** | Protocol boundaries are documented; selected pre/post windows, denominator, estimand, and exclusions remain a research-record decision. Treat this as an unresolved design choice, not a new administrative workflow. |
| Historical leader schedule e1020/e1024 | **NO-GO** | Public RPC did not return these historical schedules; reconstructing them needs historical stake vintage and vote-account-to-node mapping. Snapshot bodies were not downloaded. |
| e1064 block-count difference | **UNRESOLVED** | Old Faithful index: 430,954; ValidBlocks `/api/blocks-live`: 430,364; delta −590. Existing 128-slot RPC windows agree with Old Faithful but do not establish full-epoch equivalence. A new chunked full-range attempt did not return before cancellation. |
| Tier-B/Dune | **PARTIAL** | Frozen plan and bounded pilot are reproducible; full frame is absent. Dune is view-only and no export was available; public RPC checks are not Dune validation. |

## Next executable steps

1. Keep M2-01 and M2-02 collection gated until the research record names the final windows, denominator, estimand/exclusions and S-05 provides a verified storage/compute route. The research note can capture the technical decision directly; no extra approval bureaucracy is needed.
2. For M2-03, obtain a small, checkable historical `epoch_stakes`/vote-to-node input for e1020/e1024 or access to complete archived leader schedules. For e1064, use a stable provider or explicit ValidBlocks coverage definition, then complete two full metadata runs and an independent set comparison.
3. After upstream data exists, run M2-06 over the complete accepted M2 scope and refresh DEX/pool coverage and missingness. Preserve the statement that no Dune export was available.
4. Do not start M3 yet: four M2 DoDs remain unmet.

## Reproduction commands

The offline regression suite command recorded in the existing acceptance report is:

```bash
python -m unittest discover -s /repo/research/solana/pipeline -p 'test_*.py' -q
```

The targeted e1064 full-range attempt and the command for a future stable-endpoint retry are documented in [`e1064-block-presence-attempt-20261114.md`](../m2-03/e1064-block-presence-attempt-20261114.md). Its current result is incomplete; do not cite it as a completed run.

Detailed task evidence: [`M2_STATUS_AUDIT_20261114.md`](M2_STATUS_AUDIT_20261114.md), [`m2-sequential-acceptance-20261114.md`](m2-sequential-acceptance-20261114.md), and the task-level evidence under `../m2-01/`, `../m2-02/`, `../m2-03/`, `../m2-04/`, `../m2-05/`, and `../m2-06/`.
