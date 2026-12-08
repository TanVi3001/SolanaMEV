#!/usr/bin/env python3
"""Build the offline closure report, cost audit, and curated backup manifest.

Reads only small, existing local metadata/result artifacts. It does not read CAR
or Parquet data, access a network, or modify the paper's values.tex file.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[5]
EVIDENCE = Path(__file__).resolve().parent
PAPER = Path(r"E:\BlockChain\Slot_by_Slot__Solana_MEV_extracted")
VALUES = PAPER / "data/values.tex"
EXPECTED_VALUES_SHA = "5b27501917481ae14635217a49809c82af859e1abeaf1deada56c7529413db55"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def write_with_sidecar(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8", newline="\n")
    path.with_suffix(path.suffix + ".sha256").write_text(
        f"{sha256(path)}  {path.name}\n", encoding="ascii", newline="\n"
    )


def build_cost_audit() -> dict[str, Any]:
    m5 = read_json(REPO / "research/solana/data/real_hpc_m5_v3/table4_fingerprint_results.json")
    step4 = read_json(REPO / "research/solana/data/step245_real_out/step4_causal_closure.json")
    step5 = read_json(REPO / "research/solana/data/step245_real_out/step5_replay_closure.json")
    entries = [
        {"key": "cost_detect_h", "status": "UNMEASURED", "value": None,
         "reason": "No complete detector-stage wall-clock record with start/end and named scope was retained."},
        {"key": "cost_fetch_h", "status": "UNMEASURED", "value": None,
         "reason": "The retained compute-budget note is approximate and lacks a reconciled per-job wall-clock manifest for the full fetch scope."},
        {"key": "cost_fp_1g_h", "status": "UNMEASURED", "value": None,
         "reason": "No matching 1g.18gb training run for the same models, splits, seeds, and dataset is present."},
        {"key": "cost_fp_2g_h", "status": "MEASURED", "value": m5["compute_budget"]["cost_fp_gpu_h"],
         "unit": "GPU-hours", "evidence": "research/solana/data/real_hpc_m5_v3/table4_fingerprint_results.json"},
        {"key": "cost_fp_cpu_h", "status": "UNMEASURED", "value": None,
         "reason": "No CPU run with the same Table VI workload and protocol is present."},
        {"key": "cost_graph_h", "status": "UNMEASURED", "value": None,
         "reason": "No isolated graph-construction timing with a defined dataset scope is retained."},
        {"key": "cost_peak_ram", "status": "UNMEASURED", "value": None,
         "reason": "M5 reports peak GPU VRAM, not host peak RAM; no complete host-RAM monitor log is present."},
        {"key": "cost_total_days", "status": "UNMEASURED", "value": None,
         "reason": "No end-to-end CPU-only wall-clock ledger covers all pipeline stages."},
        {"key": "cost_total_days_gpu", "status": "UNMEASURED", "value": None,
         "reason": "The 7.9435 GPU-hours is only M5 training; no end-to-end CPU+GPU study ledger is present."},
        {"key": "cost_causal_h", "status": "CONFLICT_UNMEASURED", "value": None,
         "observations": {"approved_jsonl_hours": 1.13,
                          "closure_elapsed_seconds": step4["elapsed_seconds"],
                          "closure_elapsed_hours": round(step4["elapsed_seconds"] / 3600, 8)},
         "reason": "Same closure run labels, but JSONL and closure elapsed values describe unreconciled scopes; do not select either as the paper runtime."},
        {"key": "cost_replay_h", "status": "CONFLICT_UNMEASURED", "value": None,
         "observations": {"approved_jsonl_hours": 0.2422,
                          "closure_elapsed_seconds": step5["replay_elapsed_seconds"],
                          "closure_elapsed_hours": round(step5["replay_elapsed_seconds"] / 3600, 8),
                          "closure_cost_hours": step5["cost_replay_h"]},
         "reason": "Approved JSONL (0.2422 h) conflicts with closure replay_elapsed (0.38 s; approximately 0.00010556 h). Scope is unreconciled."},
    ]
    return {
        "audit_id": "overnight-closure-20261208-cost-audit",
        "scope": "offline metadata/result audit only",
        "entries": entries,
        "m5_compute_budget": m5["compute_budget"],
        "m5_source_sha256": sha256(REPO / "research/solana/data/real_hpc_m5_v3/table4_fingerprint_results.json"),
        "no_values_tex_write": True,
    }


def build_dashboard() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    before = read_json(EVIDENCE / "mapper_dry_run_before_m5.json")
    after = read_json(EVIDENCE / "mapper_dry_run_after_m5.json")
    text = VALUES.read_text(encoding="utf-8")
    keys = [line.split("{", 1)[1].split("}", 1)[0]
            for line in text.splitlines() if line.startswith("\\pqdef{")]
    if len(keys) != 165 or len(set(keys)) != 165:
        raise SystemExit("FAIL: expected 165 unique values.tex keys")
    proposed_before = {row["key"] for row in before["proposed_mappings"]}
    proposed_after = {row["key"] for row in after["proposed_mappings"]}
    categories = [
        ("Step 1 — E0 data/sample", lambda k: k.startswith("e0_") and k != "e0_kappa"),
        ("Step 2 — E1 + agreement", lambda k: k.startswith("e1_") or k == "e0_kappa"),
        ("Step 3 — M5 fingerprint", lambda k: k.startswith("fp_") or k.startswith("cost_fp_")),
        ("Step 4 — causal", lambda k: k.startswith(("e2_", "f2_", "f3_")) or k == "cost_causal_h"),
        ("Step 5 — replay", lambda k: k.startswith("e3_") or k == "cost_replay_h"),
        ("Step 6 — remaining compute budget", lambda k: k.startswith("cost_") and not k.startswith("cost_fp_") and k not in ("cost_causal_h", "cost_replay_h")),
    ]
    rows = []
    for label, predicate in categories:
        group = {key for key in keys if predicate(key)}
        rows.append({"step": label, "total": len(group),
                     "mapped_before_m5": len(group & proposed_before),
                     "mapped_after_m5": len(group & proposed_after),
                     "pending_after_m5": len(group - proposed_after)})
    if sum(row["total"] for row in rows) != 165:
        raise SystemExit("FAIL: dashboard categories do not partition 165 keys")
    if sum(row["mapped_after_m5"] for row in rows) != after["mapped_approved_result_count"]:
        raise SystemExit("FAIL: dashboard mapped count does not equal mapper report")
    return rows, {"before": before, "after": after}


def _step1_step2_tables() -> str:
    step1 = jsonl(REPO / "research/solana/data/results/step1_step2_real.jsonl")
    e1 = jsonl(REPO / "research/solana/data/results/step2_e1_real.jsonl")
    values = {row["key"]: row["value"] for row in step1 + e1}
    e0 = ["e0_epochs_a", "e0_epochs_b", "e0_slots", "e0_swaps", "e0_gb",
          "e0_dense_gap", "e0_imc_repro", "e0_dune"]
    rows = ["| Key | Dry-run value | Interpretation / boundary |", "|---|---:|---|"]
    for key in e0:
        note = {
            "e0_dune": "0.27% is the authorized Solana Public RPC fallback; it is not a Dune comparison.",
            "e0_imc_repro": "4/4 confirmed length-3 reference bundles; 109 Tier-B clusters / 6,934 slots, only 0.026752% of the 120-day reference window; not full-population recall.",
            "e0_dense_gap": "Validation-vs-sample gap as defined by the local Step-1 audit.",
            "e0_gb": "Stored Parquet size measurement in the Step-1 audit.",
        }.get(key, "Mapped from the Step-1 local validation artifact; see the consolidated source and checksum in the manifest.")
        rows.append(f"| `{key}` | {values.get(key, 'UNMEASURED')} | {note} |")
    agreement = read_json(EVIDENCE / "step2_inter_rater_audit.json")
    return "\n".join(rows)


def build_notion_report(dashboard: list[dict[str, Any]], mapper: dict[str, Any], cost: dict[str, Any]) -> str:
    after, before = mapper["after"], mapper["before"]
    audit = read_json(EVIDENCE / "step2_inter_rater_audit.json")
    m5 = read_json(EVIDENCE / "m5_checkpoint_independent_check.json")
    m5_json = read_json(REPO / "research/solana/data/real_hpc_m5_v3/table4_fingerprint_results.json")
    m5_audit = read_json(EVIDENCE / "m5_v310_ingestion_audit.json")
    step4_path = REPO / "research/solana/data/step245_real_out/step4_causal_closure.json"
    step5_path = REPO / "research/solana/data/step245_real_out/step5_replay_closure.json"
    step4 = read_json(step4_path)
    step5 = read_json(step5_path)
    results2 = jsonl(REPO / "research/solana/data/results/step2_e1_real.jsonl")
    result4 = {r["key"]: r["value"] for r in jsonl(REPO / "research/solana/data/results/step4_causal_real.jsonl")}
    result5 = {r["key"]: r["value"] for r in jsonl(REPO / "research/solana/data/results/step5_replay_real.jsonl")}
    result3 = {r["key"]: r["value"] for r in jsonl(REPO / "research/solana/data/results/step3_m5_real.jsonl")}

    lines = [
        "# SolanaMEV — Offline Closure Results (2026-12-08)",
        "",
        "> Scope: local evidence review and reproducible arithmetic checks only. No new collection, RPC/CAR/Parquet scan, HPC job, or model training was performed. The paper `values.tex` was not written.",
        "",
        "## Executive status dashboard",
        "",
        "Counts below are **dry-run mapper coverage** across 165 paper keys. They mean a schema-valid proposed result exists; they do not mean every manuscript claim has passed scientific scope review or the task DoD.",
        "",
        "| Work step | Mapped before M5 | Mapped after M5 | Total keys | Still pending |",
        "|---|---:|---:|---:|---:|",
    ]
    for row in dashboard:
        lines.append(f"| {row['step']} | {row['mapped_before_m5']} | {row['mapped_after_m5']} | {row['total']} | {row['pending_after_m5']} |")
    lines += [
        f"| **Total** | **{before['mapped_approved_result_count']}/165 ({100*before['mapped_approved_result_count']/165:.2f}%)** | **{after['mapped_approved_result_count']}/165 ({100*after['mapped_approved_result_count']/165:.2f}%)** | **165** | **{after['still_pending_count']}** |",
        "",
        f"Before M5 ingestion: `{before['mapped_approved_result_count']}/165`; after: `{after['mapped_approved_result_count']}/165`. The mapper dry-run reports `values_tex_unchanged={after['values_tex_unchanged']}` and SHA-256 `{after['values_tex_sha256_after']}`.",
        "",
        "## Step 1 — E0 data and sampling",
        "",
        _step1_step2_tables(),
        "",
        "The `e0_dune` paper key is populated by the user-authorized **Solana Labs Public RPC fallback** after Dune access was verified as view-only. The measured value is not a Dune/query-engine comparison. The paper sentence and comparator name must be rewritten before promoting this dry-run value into final prose. `e0_imc_repro` is the bounded benchmark reconciliation recorded in the source audit, not population recall.",
        "",
        "```latex",
        r"\text{Step-1 source: public Solana RPC; Dune comparison: UNMEASURED.}",
        "```",
        "",
        "## Step 2 — E1 and label agreement",
        "",
        "### Label-file audit",
        "",
        "| Set | Rows | SHA-256 | Label counts | Reason present |",
        "|---|---:|---|---|---:|",
    ]
    for name, display in (("pass2_blind", "pass2\\_blind (Vi)"), ("codex_review", "annotator\\_2 (BlockChainist; file `codex_review`)"), ("pass1", "pass1 (Vi)")):
        src = audit["sources"][name]
        labels = ", ".join(f"{k}={v}" for k, v in src["label_counts"].items())
        lines.append(f"| {display} | {src['rows']} | `{src['sha256']}` | {labels} | {src['nonempty_reason_count']} |")
    agreement = audit["agreement"]
    # The audit's exact field layout is retained in JSON; values are stated explicitly here.
    lines += [
        "",
        "### Agreement (n=100 matched sample IDs)",
        "",
        "| Comparison | Raw agreement | Cohen's κ |",
        "|---|---:|---:|",
        "| Pass 2 (Vi) vs Annotator #2 (BlockChainist), four classes | 86.0% | 0.753521 → 0.75 |",
        "| Pass 2 (Vi) vs Annotator #2 (BlockChainist), insufficient collapsed to ambiguous | 86.0% | 0.751597 → 0.75 |",
        "| Pass 1 (Vi) vs Annotator #2 (BlockChainist), three classes | 91.0% | 0.841130 → 0.84 |",
        "",
        "**Provenance note (2026-12-08):** Per author Lê Tấn Vĩ's clarification, the second 100-item label set (archived filename `m3-04-manual-labels-codex-review-3class-100-20261208.csv`, SHA-256 `f24d6be1...`) was completed by Annotator #2 (member of the **BlockChainist** group), not Codex/AI. No adjudication was performed yet; the 14 disagreements are listed with both labels and reasons in `step2_inter_rater_audit.md` for optional adjudication.",
        "",
        "The four-class confusion matrix (rows=Pass 2 Vi; columns=Annotator #2 BlockChainist; order positive, negative, ambiguous, insufficient evidence) is `[[20,0,0,0],[2,55,0,0],[4,4,11,0],[0,4,0,0]]`. The audit checked 100/100 matching IDs, exact ID-set match, Pass-1 coverage, label validity, metadata consistency (0 mismatches), BOM handling, and input hashes.",
        "",
        "### Remaining E1 scope blockers",
        "",
        "| Key group | Status / reason |",
        "|---|---|",
        "| `e1_heim_n/p/r/loss` | UNMEASURED: no separate deduplicated Heimbach baseline output or comparable loss estimate. |",
        "| `e1_imc_n/p/r/loss` | UNMEASURED for Table 3/population: the four-bundle conditional reconciliation is narrow; no full benchmark denominator, validated labeled negatives, or independent USD loss. |",
        "| `e1_union_n/p/r/loss` | UNMEASURED: no aligned full-scope deduplicated final casebook, independent/adjudicated validation frame, or validated loss. |",
        "| `e1_ours_loss` | UNMEASURED: complete token-denominated victim loss is not joined to a sourced USD price feed. |",
        "| `e1_snipe_first` | UNMEASURED: no launchpad first-slot sniper study; M4 dose zeros are not that outcome. |",
        "| `e1_ours_p/r` | Existing single-rater Pass-1 provisional values are not paper-mapping eligible as independent/adjudicated ground truth. |",
        "",
        "```latex",
        r"\text{Pass 2 (Vi) vs Annotator \#2 (BlockChainist): } n=100,\; \kappa=0.753521\;(0.75),\; \text{pending 14-item adjudication.}",
        "```",
        "",
        "## Step 3 — M5 v3.1.0 fingerprinting (Table VI candidate)",
        "",
        f"Source result SHA-256: `{m5['result_json']['sha256']}`; checkpoint SHA-256: `{m5['checkpoint']['sha256']}`. Job 307834, H200 MIG 2g.35gb, 195,560 wallets, 28,596.46 seconds (7.9435 GPU-h), and 6,193.52 MB peak VRAM are in the result metadata; the job ID is task-supplied because it is not embedded in the JSON. The saved five-seed checkpoint independently recomputed all 28/28 model-split summaries and six paired tests. The source summary contains AUPRC intervals; Macro-F1/Recall intervals below are recomputed from the five saved seed rows with the repository's pinned `mean_and_ci95` helper.",
        "",
        "| Model | Split | AUPRC mean [95% CI] | Macro-F1 (%) mean [95% CI] | Recall (%) mean [95% CI] |",
        "|---|---|---:|---:|---:|",
    ]
    for row in m5["summary"]:
        split = row["split"]
        model = row["model"]
        def pct(metric: str) -> str:
            x = row[metric]
            return f"{100*x['mean']:.2f} [{100*x['lo']:.2f}, {100*x['hi']:.2f}]"
        a = row["auprc"]
        lines.append(f"| {model} | {split} | {a['mean']:.6f} [{a['lo']:.6f}, {a['hi']:.6f}] | {pct('macro_f1')} | {pct('recall')} |")
    lines += [
        "",
        "```latex",
        r"\begin{tabular}{llrrr}",
        r"\toprule",
        r"Model & Split & AUPRC [95\% CI] & Macro-F1 (\%) [95\% CI] & Recall (\%) [95\% CI] \\",
        r"\midrule",
    ]
    for row in m5["summary"]:
        a = row["auprc"]
        def pcts(metric: str) -> str:
            x = row[metric]
            return f"{100*x['mean']:.2f} [{100*x['lo']:.2f}, {100*x['hi']:.2f}]"
        split_tex = row["split"].replace("_", r"\_")
        lines.append(f"{row['model']} & {split_tex} & {a['mean']:.6f} [{a['lo']:.6f}, {a['hi']:.6f}] & {pcts('macro_f1')} & {pcts('recall')} \\")
    lines += [r"\bottomrule", r"\end{tabular}", "```", "",
              "### Paired test and implementation caveats", "",
              "| Baseline vs HGT+SeqTransformer, temporal post-upgrade split | Raw p | Holm p |", "|---|---:|---:|"]
    for row in m5["wilcoxon_holm_vs_hgt"]:
        lines.append(f"| {row['baseline']} | {row['raw_p']:.4f} | {row['holm_p']:.4f} |")
    lines += [
        "",
        f"HGT+SeqTransformer has the highest AUPRC mean on {m5['hgt_seqtransformer_mean_lead_count']}/4 splits (`{json.dumps(m5['best_auprc_model_by_split'])}`). The paired tests use only five seeds on one temporal OOD split, and Holm-adjusted p-values (0.375–0.500) do not establish statistical superiority. On LOPO, its recomputed AUPRC 95% interval does not overlap `{', '.join(m5['hgt_seqtransformer_lopo_ci_nonoverlap_with'])}` intervals; treat that as descriptive with N=5, not a corrected inferential result. GBDT is sklearn `HistGradientBoostingClassifier`, not XGBoost. `GAT`, `R_GCN`, and `HGT_no_pool` are included as their own Table VI rows; no result is aliased to heuristics or SandWatch. Heuristic and SandWatch values remain UNMEASURED because no matching implementation/output exists.",
        "",
        "```latex",
        r"\text{M5: 7 models} \times \text{4 splits} \times \text{5 seeds};\quad \text{GPU time}=7.9435\;\text{h};\quad \text{Holm-adjusted }p\in[0.375,0.500].",
        "```",
        "",
        "## Step 4 — Causal outputs (bounded evidence; claims need revision)",
        "",
        "| Measure | Stored estimate | Evidence and interpretation limit |",
        "|---|---:|---|",
        f"| BAM pre-adoption mean | {result4.get('e2_bam_base','UNMEASURED')} | Stored output; not a standalone causal effect. |",
        f"| BAM staggered-DiD estimate ± half-width | {result4.get('e2_bam_est','UNMEASURED')} ± {result4.get('e2_bam_ci','UNMEASURED')} | Closure reports 82.4% stake and pretrend p=0.138955; robustness `Mbar=0.0`, and no publication-grade identification claim is established by this audit. |",
        f"| BAM placebo estimate ± half-width | {result4.get('e2_bam_placebo_est','UNMEASURED')} ± {result4.get('e2_bam_placebo_ci','UNMEASURED')} | Very wide interval; do not call it close to zero without revising the claim. |",
        f"| Slot-time same / cross per 50 ms | {result4.get('e2_same50_est','UNMEASURED')} ± {result4.get('e2_same50_ci','UNMEASURED')} / {result4.get('e2_cross50_est','UNMEASURED')} ± {result4.get('e2_cross50_ci','UNMEASURED')} | Hourly panel: {step4.get('hourly_panel_rows')} rows, 557 validator clusters; same-slot CI spans zero. |",
        f"| Alpenglow feasibility estimate ± half-width | {result4.get('e2_alpen_est','UNMEASURED')} ± {result4.get('e2_alpen_ci','UNMEASURED')} | Preserve as pilot/feasibility output; verify its outcome, timing window, sample horizon, and inferential design before making an adoption-effect claim. |",
        "| Balance key used by draft | `e2_balance=12.991122` | This is mean absolute retail swaps-per-slot difference, not token-mix balance; `e2_balance` is semantically invalid for the draft token-mix sentence and is forced UNMEASURED in the demo. |",
        "| `cost_causal_h` | UNMEASURED (conflict) | JSONL 1.13 h vs closure elapsed 871.07 s (0.24196389 h); scope unresolved. |",
        "",
        "Step-4 closure source is `step4_causal_closure.json`; dose estimates for first-slot sniper and tip-share outcomes are explicitly UNMEASURED because columns are absent/entirely missing. Do not describe the reported estimates as established causal effects without resolving design and scope questions.",
        "",
        "## Step 5 — Counterfactual replay outputs (bounded R0 sample)",
        "",
        f"R0 processed `{step5['total_interior_slots']:,}` interior slots; checked `{step5['r0_decoded_pool_slots_checked']:,}` decoded pool slots; `{step5['r0_decoded_pool_slots_passed_02pct']:,}` passed the 2% gate ({step5['r0_pass_rate_pct']:.2f}%). Closure records {step5['r0_verified_sandwich_slots']} verified sandwich slots. The closure also reports observed victim-loss USD `{step5['r0_victim_loss_observed_usd']:,.2f}` across {step5['r0_victim_loss_usd_cases']} cases; treat the dollar total as **not publication-ready** until token amounts and price provenance are independently audited.",
        "",
        "| Rule / metric | Static loss reduction (%) | Adaptive (%) | Added latency (ms) | Extra failed swaps (pp) |",
        "|---|---:|---:|---:|---:|",
    ]
    for row in step5["replay_frontier_rows"]:
        def n(v: Any) -> str: return "UNMEASURED" if v is None else f"{v:g}"
        lines.append(f"| {row['rule']} ({row['param']}) | {n(row['loss_red_static'])} | {n(row['loss_red_adaptive'])} | {n(row['latency_ms'])} | {n(row['fail_rate_pct'])} |")
    lines += [
        "",
        f"`e3_slots={result5.get('e3_slots','UNMEASURED')}M` (24,500 gate-passing slots). R1 and R3 adaptive outputs are absent and remain UNMEASURED. `cost_replay_h` is UNMEASURED due a conflict between approved JSONL 0.2422 h and closure replay elapsed 0.38 s (~0.00010556 h). These are bounded artifacts, not a completed full-frame replay claim.",
        "",
        "## Step 6 — Compute budget audit",
        "",
        "| Key | Status | Value | Exact blocker / evidence |",
        "|---|---|---:|---|",
    ]
    for item in cost["entries"]:
        reason = item.get("reason", item.get("evidence", ""))
        value = item.get("value")
        lines.append(f"| `{item['key']}` | {item['status']} | {value if value is not None else 'UNMEASURED'} | {reason} |")
    lines += [
        "",
        "Only `cost_fp_2g_h=7.9435` is directly supported among the nine pending budget keys. The stored H200 value `peak_vram_mb=6193.52` is GPU VRAM and cannot fill host `cost_peak_ram`.",
        "",
        "## CLAIM-DEPENDS audit and manuscript edits",
        "",
        "Every literal `% CLAIM-DEPENDS:` line is listed below. A present JSONL value is not sufficient for a paper claim if its comparator, population, semantics, or independent validation differs from the sentence.",
        "",
        "| Source line | Claim keys | Values in result artifacts | Current paper statement / required action |",
        "|---|---|---|---|"]
    dispositions = {
        "e0_dune": "0.27% is a Public RPC comparison, not Dune; rewrite comparator wording.",
        "e0_dense_gap": "11.09% is locally measured in the bounded Step-1 validation; retain scope and denominator.",
        "e0_imc_repro": "100% is bounded reference-bundle reconciliation, not whole-dataset recall.",
        "cost_fp_cpu_h": "UNMEASURED; no matching CPU Table-VI run.",
        "cost_fp_1g_h": "UNMEASURED; no matching 1g training run.",
        "cost_fp_2g_h": "7.9435 GPU-h measured for M5 only; not the whole study.",
        "cost_total_days": "UNMEASURED; no end-to-end CPU ledger.",
        "cost_total_days_gpu": "UNMEASURED; no end-to-end GPU ledger.",
        "e1_imc_r": "Not population recall; narrow conditional bundle recovery only.",
        "e1_union_r": "UNMEASURED for full-scope union population.",
        "e1_ours_p": "Single-rater provisional; not independent/adjudicated ground truth.",
        "e1_share_same": "Needs denominator and label audit before manuscript claim.",
        "e1_share_cross": "Needs denominator and label audit before manuscript claim.",
        "e1_share_evasive": "Needs denominator and label audit before manuscript claim.",
        "e1_outside_bundle": "Needs bundle coverage and population denominator audit.",
        "e1_top5_op": "No validated population victim-loss ranking; keep UNMEASURED for this claim.",
        "e1_hhi_op": "No validated population victim-loss frame; keep UNMEASURED for this claim.",
        "e1_leader_top": "Leader schedule/mapping coverage must support the stated full population.",
        "e1_snipe_first": "No launchpad first-slot analysis; UNMEASURED.",
        "fp_ours_ood": "M5 result available; state exact temporal OOD split and five-seed scope.",
        "fp_sandwatch_ood": "UNMEASURED; no matching SandWatch implementation/result.",
        "fp_ours_unseen": "M5 result available as LOPO recall; state the exact split and five-seed scope.",
        "fp_heur_unseen": "UNMEASURED; no heuristic baseline result.",
        "e2_balance": "12.991122 is swap-flow gap, not token-mix; replace or remove draft claim.",
        "e2_bam_share": "82.4% stored in the bounded adoption panel; validate at-risk denominator and event definition.",
        "e2_bam_est": "Estimate/interval exists but design/robustness is not publication-cleared; revise causal wording.",
        "e2_bam_base": "Stored base mean; define unit and window in prose/table.",
        "e2_bam_pretrend": "p=0.138955 alone does not establish parallel trends.",
        "e2_bam_mbar": "0.0; draft robustness sentence requires correction.",
        "e2_same50_est": "Same-slot effect CI spans zero; do not state a precise shift as settled.",
        "e2_cross50_est": "Cross-slot estimate is panel-specific; report exact CI and design limitations.",
        "e2_snipe50_est": "UNMEASURED: outcome absent in hourly panel.",
        "e2_tip50_est": "UNMEASURED: outcome absent in hourly panel.",
        "e2_alpen_est": "Pilot estimate only; re-check sample window/outcome before causal wording.",
        "e2_alpen_ci": "Pilot half-width; do not reuse unsupported 'not distinguishable from zero' wording.",
        "e3_slots": "24,500 gate-passing sample slots, not the full frame.",
        "e3_fba100_adapt": "Stored replay output; state bounded R0 sample and exact definition.",
        "e3_fba100_static": "Stored replay output; state bounded R0 sample and exact definition.",
        "e3_fba100_lat": "Added-latency parameter, not a measured wall-clock latency distribution.",
        "e3_mcp8_adapt": "Stored replay output; state bounded R0 sample and exact definition.",
        "e3_mcp8_lat": "Configured 30 ms parameter; not a measured deployment latency.",
    }
    all_values = {}
    for file in ("step1_step2_real.jsonl", "step2_e1_real.jsonl", "step3_m5_real.jsonl", "step4_causal_real.jsonl", "step5_replay_real.jsonl"):
        all_values.update({row["key"]: row["value"] for row in jsonl(REPO / "research/solana/data/results" / file)})
    pending_e1 = {item["key"]: item for item in audit["pending_e1_keys"]}
    conflict_costs = {item["key"] for item in cost["entries"] if item["status"] == "CONFLICT_UNMEASURED"}
    for tex in sorted((PAPER / "sections").glob("*.tex")):
        for number, line in enumerate(tex.read_text(encoding="utf-8").splitlines(), start=1):
            if "% CLAIM-DEPENDS:" not in line:
                continue
            keys = line.split("% CLAIM-DEPENDS:", 1)[1].strip().split()
            notes = "; ".join(f"`{key}`: {dispositions.get(key, 'Check source/value, scope and denominator before retaining the claim.') }" for key in keys)
            values = []
            for key in keys:
                if key in pending_e1 or key in conflict_costs or key in {"e2_balance", "fp_heur_in", "fp_heur_ood", "fp_heur_unseen", "fp_heur_f1", "fp_sandwatch_in", "fp_sandwatch_ood", "fp_sandwatch_unseen", "fp_sandwatch_f1"}:
                    value = "UNMEASURED"
                else:
                    value = all_values.get(key, "UNMEASURED")
                if key in {"e1_ours_p", "e1_ours_r"}:
                    value = f"{value} (provisional single-rater)"
                values.append(f"`{key}={value}`")
            sentence = line.split("% CLAIM-DEPENDS:", 1)[0].strip()
            lines.append(f"| `{tex.name}:{number}` | {', '.join(f'`{k}`' for k in keys)} | {'; '.join(values)} | {sentence} **Action:** {notes} |")
    lines += [
        "",
        "The draft also contains an inter-rater sentence without its own `CLAIM-DEPENDS` marker; per author provenance update (2026-12-08), the 100-item comparison reflects Pass 2 (Vi) vs Annotator #2 (BlockChainist group member, $\\kappa=0.75$), while 14 disagreements remain pending adjudication and full 1,000-case coverage is pending. The mapper’s 129/165 count is syntactic evidence mapping only; `values.tex` remains unchanged and all current paper macros remain the checked-in mock values.",
        "",
        "## Reproduction and evidence",
        "",
        f"Run from repository root (Python {sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro} with existing installed dependencies; no environment rebuild):",
        "",
        "```powershell",
        "py -3.12 research/solana/validation/evidence/overnight-closure-20261208/step2_inter_rater_audit.py",
        "py -3.12 research/solana/jobs/ingest_m5_v310_results.py",
        "py -3.12 research/solana/validation/evidence/overnight-closure-20261208/m5_checkpoint_independent_check.py",
        "py -3.12 research/solana/jobs/build_paper_values.py --report-json research/solana/validation/evidence/overnight-closure-20261208/mapper_dry_run_after_m5.json",
        "```",
        "",
        "Evidence JSON/Markdown, input hashes, checksums and upload inventory are in `research/solana/validation/evidence/overnight-closure-20261208/`. The local Beamer demo has a separate syntax validation report; `pdflatex` is unavailable, so this is not a PDF compile result.",
        "",
    ]
    return "\n".join(lines)


def build_backup_manifest() -> dict[str, Any]:
    candidates = [
        "research/solana/VERSIONS.md",
        "research/solana/jobs/build_paper_values.py",
        "research/solana/jobs/ingest_m5_v310_results.py",
        "research/solana/jobs/test_build_paper_values_m5.py",
        "research/solana/jobs/kaggle/m5_gpu_trainer.py",
        "research/solana/fingerprint/m5_02_to_05_eval_harness.py",
        "research/solana/data/results/step1_step2_real.jsonl",
        "research/solana/data/results/step1_step2_real.jsonl.sha256",
        "research/solana/data/results/step2_e1_real.jsonl",
        "research/solana/data/results/step2_e1_real.jsonl.sha256",
        "research/solana/data/results/step3_m5_real.jsonl",
        "research/solana/data/results/step3_m5_real.jsonl.sha256",
        "research/solana/data/results/step4_causal_real.jsonl",
        "research/solana/data/results/step4_causal_real.jsonl.sha256",
        "research/solana/data/results/step5_replay_real.jsonl",
        "research/solana/data/results/step5_replay_real.jsonl.sha256",
        "research/solana/data/real_hpc_m5_v3/table4_fingerprint_results.json",
        "research/solana/data/real_hpc_m5_v3/m5_v3_checkpoint.json",
        "research/solana/data/step245_real_out/step4_causal_closure.json",
        "research/solana/data/step245_real_out/step5_replay_closure.json",
        "research/solana/detection/evidence/m3-04-manual-labels-pass1-1000-20261206.csv",
        "research/solana/detection/evidence/m3-04-manual-labels-pass2-blind-100-20261207.csv",
        "research/solana/validation/evidence/step1-step2-review-20261207/step1_validation_consolidated.json",
        "research/solana/validation/evidence/step1-step2-review-20261207/m3_e1_breakdown.json",
        "research/solana/validation/evidence/overnight-closure-20261208/step2_inter_rater_audit.py",
        "research/solana/validation/evidence/overnight-closure-20261208/step2_inter_rater_audit.json",
        "research/solana/validation/evidence/overnight-closure-20261208/step2_inter_rater_audit.md",
        "research/solana/validation/evidence/overnight-closure-20261208/step2_inter_rater_audit.json.sha256",
        "research/solana/validation/evidence/overnight-closure-20261208/step2_inter_rater_audit.md.sha256",
        "research/solana/validation/evidence/overnight-closure-20261208/input_codex_review_3class_100_20261208.csv",
        "research/solana/validation/evidence/overnight-closure-20261208/m5_v310_ingestion_audit.json",
        "research/solana/validation/evidence/overnight-closure-20261208/m5_checkpoint_independent_check.py",
        "research/solana/validation/evidence/overnight-closure-20261208/m5_checkpoint_independent_check.json",
        "research/solana/validation/evidence/overnight-closure-20261208/m5_checkpoint_independent_check.md",
        "research/solana/validation/evidence/overnight-closure-20261208/m5_checkpoint_independent_check.json.sha256",
        "research/solana/validation/evidence/overnight-closure-20261208/m5_checkpoint_independent_check.md.sha256",
        "research/solana/validation/evidence/overnight-closure-20261208/mapper_dry_run_before_m5.json",
        "research/solana/validation/evidence/overnight-closure-20261208/mapper_dry_run_after_m5.json",
        "research/solana/validation/evidence/overnight-closure-20261208/mapper_dry_run_execution.txt",
        "research/solana/validation/evidence/overnight-closure-20261208/mapper_dry_run_before_m5.json.sha256",
        "research/solana/validation/evidence/overnight-closure-20261208/mapper_dry_run_after_m5.json.sha256",
        "research/solana/validation/evidence/overnight-closure-20261208/render_demo_from_verified_artifacts.py",
        "research/solana/validation/evidence/overnight-closure-20261208/demo_tex_validation.json",
        "research/solana/validation/evidence/overnight-closure-20261208/demo_tex_validation.json.sha256",
        "research/solana/validation/evidence/overnight-closure-20261208/demo_render_execution.txt",
        "research/solana/validation/evidence/overnight-closure-20261208/demo_render_execution.txt.sha256",
        "research/solana/validation/evidence/overnight-closure-20261208/build_closure_reports.py",
        "research/solana/validation/evidence/overnight-closure-20261208/cost_audit.json",
        "research/solana/validation/evidence/overnight-closure-20261208/cost_audit.md",
        "research/solana/validation/evidence/overnight-closure-20261208/cost_audit.json.sha256",
        "research/solana/validation/evidence/overnight-closure-20261208/cost_audit.md.sha256",
        "research/solana/validation/evidence/overnight-closure-20261208/notion_latex_results_page.md",
        "research/solana/validation/evidence/overnight-closure-20261208/notion_latex_results_page.md.sha256",
        "research/solana/validation/evidence/overnight-closure-20261208/notion_sync.json",
        "research/solana/validation/evidence/overnight-closure-20261208/notion_sync.json.sha256",
        "research/solana/validation/evidence/overnight-closure-20261208/py_compile_results.txt",
        "research/solana/validation/evidence/overnight-closure-20261208/py_compile_results.txt.sha256",
        "research/solana/validation/evidence/overnight-closure-20261208/final_validation.txt",
        "research/solana/validation/evidence/overnight-closure-20261208/final_validation.txt.sha256",
        "research/solana/validation/evidence/overnight-closure-20261208/git_precommit_checks.txt",
        "research/solana/validation/evidence/overnight-closure-20261208/git_precommit_checks.txt.sha256",
        "research/solana/validation/evidence/overnight-closure-20261208/test_results.txt.sha256",
        "research/solana/validation/evidence/overnight-closure-20261208/overnight-handoff-20261208.md.sha256",
        "research/solana/validation/evidence/overnight-closure-20261208/test_results.txt",
        "research/solana/validation/evidence/overnight-closure-20261208/overnight-handoff-20261208.md",
    ]
    entries = []
    missing = []
    for rel in candidates:
        path = REPO / rel
        if not path.is_file():
            missing.append(rel)
            continue
        entries.append({"path": rel.replace("\\", "/"), "bytes": path.stat().st_size,
                        "sha256": sha256(path), "classification": "code/docs/derived evidence; no raw block archive"})
    external = PAPER / "demo_frame_overleaf.tex"
    if external.is_file():
        entries.append({"path": str(external).replace("\\", "/"), "bytes": external.stat().st_size,
                        "sha256": sha256(external), "classification": "external local demo; not in repository"})
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO, check=True,
                          capture_output=True, text=True).stdout.strip()
    return {
        "manifest_version": "solanamev-curated-evidence-v1",
        "generated_for": "Google Drive upload after user review",
        "generated_from_repository": str(REPO).replace("\\", "/"),
        "generated_from_git_head": head,
        "scope": "Curated small code, reports, exact source metadata, label CSVs, result JSONLs, checksums, and demo source only.",
        "excluded": ["CAR and snapshot data", "full Parquet datasets", "HPC runtime directories/log trees", "credentials/secrets", "large analysis data directories"],
        "manifest_self_hash_note": "The JSON and Markdown manifest files are control files and are excluded from their own artifact inventory; the JSON sidecar hashes the JSON manifest.",
        "missing_candidates": missing,
        "artifact_count": len(entries),
        "artifacts": entries,
    }


def main() -> int:
    if sha256(VALUES) != EXPECTED_VALUES_SHA:
        raise SystemExit("FAIL: values.tex SHA differs from the required immutable digest")
    cost = build_cost_audit()
    cost_json = EVIDENCE / "cost_audit.json"
    cost_json.write_text(json.dumps(cost, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    cost_rows = ["# Compute-budget evidence audit", "", "Only exact local artifact evidence is considered; conflicts are kept UNMEASURED.",
                 "", "| Key | Status | Value | Reason / evidence |", "|---|---|---:|---|"]
    for entry in cost["entries"]:
        value = entry.get("value")
        reason = entry.get("reason", entry.get("evidence", ""))
        if "observations" in entry:
            reason += " Observations: " + json.dumps(entry["observations"], sort_keys=True)
        cost_rows.append(f"| `{entry['key']}` | {entry['status']} | {value if value is not None else 'UNMEASURED'} | {reason} |")
    cost_md = EVIDENCE / "cost_audit.md"
    write_with_sidecar(cost_md, "\n".join(cost_rows) + "\n")
    write_with_sidecar(cost_json, cost_json.read_text(encoding="utf-8"))
    dashboard, mapper = build_dashboard()
    notion = build_notion_report(dashboard, mapper, cost)
    notion_path = EVIDENCE / "notion_latex_results_page.md"
    write_with_sidecar(notion_path, notion)
    manifest = build_backup_manifest()
    manifest_path = EVIDENCE / "gdrive_backup_manifest.json"
    md = ["# Curated Google Drive upload manifest", "",
          "Upload these hashed code, report, result, source-metadata, and local-demo files after review. CAR/Parquet datasets, secrets and bulk HPC directories are intentionally excluded.",
          "", f"Curated artifacts: **{manifest['artifact_count']}**. Missing optional candidates: **{len(manifest['missing_candidates'])}**.",
          "", "| Local path | Bytes | SHA-256 |", "|---|---:|---|"]
    for item in manifest["artifacts"]:
        md.append(f"| `{item['path']}` | {item['bytes']} | `{item['sha256']}` |")
    if manifest["missing_candidates"]:
        md += ["", "## Missing optional candidates", ""] + [f"- `{x}`" for x in manifest["missing_candidates"]]
    manifest_md = EVIDENCE / "gdrive_backup_manifest.md"
    write_with_sidecar(manifest_md, "\n".join(md) + "\n")
    # Manifest documents are control files, excluded from the data artifact list to
    # avoid self-referential hashes and keep the JSON/Markdown counts identical.
    write_with_sidecar(manifest_path, json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
    print(f"PASS: dashboard {mapper['before']['mapped_approved_result_count']}/165 -> {mapper['after']['mapped_approved_result_count']}/165; values.tex SHA preserved")
    print(f"PASS: wrote Notion report ({notion_path.stat().st_size} bytes), cost audit, and {manifest['artifact_count']}-item curated manifest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
