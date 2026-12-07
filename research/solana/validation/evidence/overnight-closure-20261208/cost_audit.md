# Compute-budget evidence audit

Only exact local artifact evidence is considered; conflicts are kept UNMEASURED.

| Key | Status | Value | Reason / evidence |
|---|---|---:|---|
| `cost_detect_h` | UNMEASURED | UNMEASURED | No complete detector-stage wall-clock record with start/end and named scope was retained. |
| `cost_fetch_h` | UNMEASURED | UNMEASURED | The retained compute-budget note is approximate and lacks a reconciled per-job wall-clock manifest for the full fetch scope. |
| `cost_fp_1g_h` | UNMEASURED | UNMEASURED | No matching 1g.18gb training run for the same models, splits, seeds, and dataset is present. |
| `cost_fp_2g_h` | MEASURED | 7.9435 | research/solana/data/real_hpc_m5_v3/table4_fingerprint_results.json |
| `cost_fp_cpu_h` | UNMEASURED | UNMEASURED | No CPU run with the same Table VI workload and protocol is present. |
| `cost_graph_h` | UNMEASURED | UNMEASURED | No isolated graph-construction timing with a defined dataset scope is retained. |
| `cost_peak_ram` | UNMEASURED | UNMEASURED | M5 reports peak GPU VRAM, not host peak RAM; no complete host-RAM monitor log is present. |
| `cost_total_days` | UNMEASURED | UNMEASURED | No end-to-end CPU-only wall-clock ledger covers all pipeline stages. |
| `cost_total_days_gpu` | UNMEASURED | UNMEASURED | The 7.9435 GPU-hours is only M5 training; no end-to-end CPU+GPU study ledger is present. |
| `cost_causal_h` | CONFLICT_UNMEASURED | UNMEASURED | Same closure run labels, but JSONL and closure elapsed values describe unreconciled scopes; do not select either as the paper runtime. Observations: {"approved_jsonl_hours": 1.13, "closure_elapsed_hours": 0.24196389, "closure_elapsed_seconds": 871.07} |
| `cost_replay_h` | CONFLICT_UNMEASURED | UNMEASURED | Approved JSONL (0.2422 h) conflicts with closure replay_elapsed (0.38 s; approximately 0.00010556 h). Scope is unreconciled. Observations: {"approved_jsonl_hours": 0.2422, "closure_cost_hours": 0.0001, "closure_elapsed_hours": 0.00010556, "closure_elapsed_seconds": 0.38} |
