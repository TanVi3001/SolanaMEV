#!/usr/bin/env python3
"""Create the approved Step-3 JSONL from the verified M5 v3.1 result artifact.

Only one-to-one semantic matches are emitted. Baselines without corresponding
paper-key implementations (heuristics/SandWatch-style) remain unmapped.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import platform
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / "research/solana/data/real_hpc_m5_v3/table4_fingerprint_results.json"
DEFAULT_OUTPUT = ROOT / "research/solana/data/results/step3_m5_real.jsonl"
EVIDENCE_DIR = ROOT / "research/solana/validation/evidence/overnight-closure-20261208"
EXPECTED_SOURCE_SHA256 = "411d7c1301b8cb6e9d26bd21f7456e67704842972b52fc8f82108e24dac52482"
EXPECTED_TRAINER = "m5-j4-gpu-trainer-v3.1.0"
EXPECTED_MODELS = ("GBDT", "GAT", "R_GCN", "HGT_SeqTransformer", "HGT_no_pool", "HGT_no_seq", "Seq_only")
EXPECTED_SPLITS = (
    "in_distribution_temporal",
    "ood_before_after_protocol_upgrade",
    "ood_leave_one_pattern_out",
    "ood_multi_wallet_evasive",
)
MODEL_PREFIX = {
    "GBDT": "fp_xgb",
    "HGT_SeqTransformer": "fp_ours",
    "HGT_no_seq": "fp_hgt",
    "Seq_only": "fp_seq",
}
FIELDS = ("key", "value", "run", "commit", "machine")
SOURCE_COMMIT = "31cbe7b236f52f33cc2c8b03889f6039a9d7593c"
RUN_ID = "m5-j4-gpu-trainer-v3.1.0-job307834"
MACHINE = "HPC-UIT NVIDIA H200 MIG 2g.35gb"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _finite_between_zero_one(row: dict[str, Any], field: str) -> float:
    value = float(row[field])
    if not math.isfinite(value) or not 0.0 <= value <= 1.0:
        raise ValueError(f"{row.get('model')} / {row.get('split')} has invalid {field}={value}")
    return value


def ingest(source: Path, output: Path, *, require_known_hash: bool = True, audit_path: Path | None = None) -> dict[str, Any]:
    raw = source.read_bytes()
    source_hash = hashlib.sha256(raw).hexdigest()
    if require_known_hash and source_hash != EXPECTED_SOURCE_SHA256:
        raise ValueError(f"M5 source SHA mismatch: expected {EXPECTED_SOURCE_SHA256}, got {source_hash}")
    report = json.loads(raw)
    if report.get("trainer_version") != EXPECTED_TRAINER:
        raise ValueError(f"unexpected trainer_version={report.get('trainer_version')!r}")
    if report.get("cuda_name") != "NVIDIA H200 MIG 2g.35gb":
        raise ValueError(f"unexpected CUDA device={report.get('cuda_name')!r}")
    if int(report.get("n_wallets", -1)) != 195560:
        raise ValueError(f"unexpected n_wallets={report.get('n_wallets')!r}")
    summary = report.get("summary")
    expected_pairs = {(m, s) for m in EXPECTED_MODELS for s in EXPECTED_SPLITS}
    actual_pairs = [(str(r.get("model")), str(r.get("split"))) for r in summary or []]
    if len(actual_pairs) != len(expected_pairs) or len(set(actual_pairs)) != len(expected_pairs) or set(actual_pairs) != expected_pairs:
        raise ValueError("M5 summary does not contain exactly one row for each expected 7x4 model/split pair")
    by_pair = {(str(r["model"]), str(r["split"])): r for r in summary}
    for row in summary:
        mean = _finite_between_zero_one(row, "auprc_mean")
        low = _finite_between_zero_one(row, "auprc_lo")
        high = _finite_between_zero_one(row, "auprc_hi")
        _finite_between_zero_one(row, "macro_f1_mean")
        _finite_between_zero_one(row, "recall_mean")
        if not low <= mean <= high:
            raise ValueError(f"invalid AUPRC CI at {row['model']} / {row['split']}")

    budget = report.get("compute_budget") or {}
    cost_h = float(budget.get("cost_fp_gpu_h", math.nan))
    if not math.isfinite(cost_h) or cost_h < 0:
        raise ValueError("invalid cost_fp_gpu_h")
    output_rows: list[dict[str, str]] = []
    for model, prefix in MODEL_PREFIX.items():
        in_row = by_pair[(model, "in_distribution_temporal")]
        after_row = by_pair[(model, "ood_before_after_protocol_upgrade")]
        unseen_row = by_pair[(model, "ood_leave_one_pattern_out")]
        mappings = (
            (f"{prefix}_in", f"{float(in_row['auprc_mean']):.3f}"),
            (f"{prefix}_ood", f"{float(after_row['auprc_mean']):.3f}"),
            (f"{prefix}_unseen", f"{float(unseen_row['recall_mean']) * 100.0:.1f}"),
            # The existing mapper/table contract defines the single F1 cell on the in-domain split.
            (f"{prefix}_f1", f"{float(in_row['macro_f1_mean']) * 100.0:.1f}"),
        )
        output_rows.extend({"key": key, "value": value, "run": RUN_ID, "commit": SOURCE_COMMIT, "machine": MACHINE} for key, value in mappings)
    output_rows.append({"key": "cost_fp_2g_h", "value": f"{cost_h:.2f}", "run": RUN_ID, "commit": SOURCE_COMMIT, "machine": MACHINE})
    output_rows.sort(key=lambda row: row["key"])

    output.parent.mkdir(parents=True, exist_ok=True)
    payload = "".join(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n" for row in output_rows).encode("utf-8")
    output.write_bytes(payload)
    out_hash = hashlib.sha256(payload).hexdigest()
    output.with_name(output.name + ".sha256").write_text(f"{out_hash}  {output.name}\n", encoding="ascii")

    # Summarize the source matrix for the audit report; keep every model/split row.
    matrix_rows = []
    for row in sorted(summary, key=lambda x: (EXPECTED_MODELS.index(x["model"]), EXPECTED_SPLITS.index(x["split"]))):
        matrix_rows.append({
            "model": row["model"], "split": row["split"],
            "auprc_mean": row["auprc_mean"], "auprc_lo": row["auprc_lo"], "auprc_hi": row["auprc_hi"],
            "macro_f1_mean": row["macro_f1_mean"], "recall_mean": row["recall_mean"],
        })
    audit = {
        "source_path": source.as_posix(),
        "source_sha256": source_hash,
        "source_bytes": len(raw),
        "trainer_version": report["trainer_version"],
        "reported_job_id": 307834,
        "job_id_is_embedded_in_source_json": False,
        "source_commit": SOURCE_COMMIT,
        "source_commit_evidence": "Git history shows this exact commit introduced the v3.1.0 trainer and H200 MIG 2g.35gb run recipe; the result JSON does not embed a producer commit.",
        "device": report["cuda_name"],
        "n_wallets": report["n_wallets"],
        "elapsed_seconds": report["compute_budget"]["elapsed_seconds"],
        "cost_fp_gpu_h": report["compute_budget"]["cost_fp_gpu_h"],
        "peak_vram_mb": report["compute_budget"]["peak_vram_mb"],
        "models": list(EXPECTED_MODELS),
        "splits": list(EXPECTED_SPLITS),
        "summary_rows": len(matrix_rows),
        "full_summary": matrix_rows,
        "wilcoxon_holm_vs_hgt": report["wilcoxon_holm_vs_hgt"],
        "mapped_keys": [row["key"] for row in output_rows],
        "unmapped_models_with_results": ["GAT", "R_GCN", "HGT_no_pool"],
        "unmapped_reason": "No exact dedicated values.tex key for GAT, R_GCN, or HGT_no_pool; GAT is not a SandWatch implementation and R_GCN is not the HGT graph-only ablation. No heuristic or SandWatch implementation/result is present in this trainer.",
        "metric_semantics": {
            "*_in": "AUPRC on in_distribution_temporal",
            "*_ood": "AUPRC on ood_before_after_protocol_upgrade (paper table caption calls this After)",
            "*_unseen": "positive-class recall on ood_leave_one_pattern_out, converted from fraction to percent",
            "*_f1": "macro-F1 on in_distribution_temporal, converted from fraction to percent; matches the repository's earlier M5 mapping convention",
            "cost_fp_2g_h": "elapsed GPU wall seconds / 3600, formatted to two decimals as hours",
        },
        "limitations": [
            "The result JSON records trainer/device/data counts and metrics, but not job ID or a producer git commit. Job 307834 is supplied by the task context; the code commit is linked by trainer-version history, not embedded provenance.",
            "The paper's XGBoost label is inaccurate for this artifact: trainer uses sklearn HistGradientBoostingClassifier (GBDT). Update prose/table label before publication.",
            "The M5 test results establish descriptive split means and intervals; the six paired tests have raw p=0.0625–0.3125 and Holm p=0.375–0.50, so they do not establish statistical superiority.",
            "No `fp_heur_*` or `fp_sandwatch_*` result is inferred from GAT/R_GCN.",
        ],
        "output_path": output.as_posix(),
        "output_sha256": out_hash,
        "output_rows": len(output_rows),
        "ingestion_host": platform.node(),
    }
    audit_path = audit_path or (EVIDENCE_DIR / "m5_v310_ingestion_audit.json")
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    audit_bytes = (json.dumps(audit, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    audit_path.write_bytes(audit_bytes)
    audit_path.with_name(audit_path.name + ".sha256").write_text(f"{hashlib.sha256(audit_bytes).hexdigest()}  {audit_path.name}\n", encoding="ascii")
    return audit


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=SOURCE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--allow-source-hash-change", action="store_true", help="Explicitly allow a new source artifact SHA after reviewing it")
    args = parser.parse_args()
    result = ingest(args.source, args.output, require_known_hash=not args.allow_source_hash_change)
    print(json.dumps({k: result[k] for k in ("source_sha256", "summary_rows", "mapped_keys", "output_sha256", "output_rows", "n_wallets", "cost_fp_gpu_h", "peak_vram_mb")}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
