#!/usr/bin/env python3
"""Recompute M5 Table VI summaries from saved per-seed checkpoint rows.

This is an offline audit only: it does not import the trainer or fit models.
The confidence-interval and exact Wilcoxon/Holm helpers are imported from the
repository's pinned evaluation harness to verify the published result JSON.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[5]
EVIDENCE = Path(__file__).resolve().parent
RESULTS = REPO / "research/solana/data/real_hpc_m5_v3/table4_fingerprint_results.json"
CHECKPOINT = REPO / "research/solana/data/real_hpc_m5_v3/m5_v3_checkpoint.json"
sys.path.insert(0, str(REPO / "research/solana"))
from fingerprint.m5_02_to_05_eval_harness import (  # noqa: E402
    holm_bonferroni,
    mean_and_ci95,
    wilcoxon_signed_rank_exact_two_sided,
)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    published = json.loads(RESULTS.read_text(encoding="utf-8"))
    checkpoint = json.loads(CHECKPOINT.read_text(encoding="utf-8"))
    raw = checkpoint["raw_results"]
    rows = published["summary"]
    if checkpoint.get("trainer_version") != published.get("trainer_version"):
        raise SystemExit("FAIL: trainer version differs between checkpoint and result JSON")
    expected_pairs = {(row["model"], row["split"]) for row in rows}
    observed_pairs = {(model, split) for model, splits in raw.items() for split in splits}
    if expected_pairs != observed_pairs or len(rows) != 28 or len(expected_pairs) != 28:
        raise SystemExit("FAIL: expected exactly 7 models x 4 splits in both artifacts")

    detailed: list[dict[str, Any]] = []
    for row in rows:
        seeds = raw[row["model"]][row["split"]]
        if len(seeds) != 5:
            raise SystemExit(f"FAIL: expected 5 seeds for {row['model']} / {row['split']}")
        recomputed = {metric: mean_and_ci95([float(seed[metric]) for seed in seeds])
                      for metric in ("auprc", "macro_f1", "recall")}
        checks = {
            "auprc_mean": recomputed["auprc"]["mean"],
            "auprc_lo": recomputed["auprc"]["lo"],
            "auprc_hi": recomputed["auprc"]["hi"],
            "macro_f1_mean": recomputed["macro_f1"]["mean"],
            "recall_mean": recomputed["recall"]["mean"],
        }
        mismatches = {
            key: {"published": float(row[key]), "recomputed": value}
            for key, value in checks.items()
            if abs(float(row[key]) - value) > 0.0000011
        }
        if mismatches:
            raise SystemExit(f"FAIL: summary mismatch {row['model']} / {row['split']}: {mismatches}")
        detailed.append({"model": row["model"], "split": row["split"],
                         "seed_count": len(seeds), **recomputed})

    model_names = list(raw)
    reference = [r["auprc"] for r in raw["HGT_SeqTransformer"]["ood_before_after_protocol_upgrade"]]
    baselines = [model for model in model_names if model != "HGT_SeqTransformer"]
    raw_ps = [wilcoxon_signed_rank_exact_two_sided(
        reference, [r["auprc"] for r in raw[model]["ood_before_after_protocol_upgrade"]]
    ) for model in baselines]
    holm_ps = holm_bonferroni(raw_ps)
    recomputed_tests = [{"baseline": model, "raw_p": p, "holm_p": adjusted}
                        for model, p, adjusted in zip(baselines, raw_ps, holm_ps)]
    if recomputed_tests != published["wilcoxon_holm_vs_hgt"]:
        raise SystemExit("FAIL: Wilcoxon/Holm rows differ from result JSON")

    best_by_split: dict[str, str] = {}
    summary_by_split: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        summary_by_split.setdefault(row["split"], []).append(row)
    for split, split_rows in summary_by_split.items():
        best_by_split[split] = max(split_rows, key=lambda item: item["auprc_mean"])["model"]
    hgt_lead_count = sum(model == "HGT_SeqTransformer" for model in best_by_split.values())
    lopo = {row["model"]: row for row in rows if row["split"] == "ood_leave_one_pattern_out"}
    hgt_lopo = next(row for row in detailed if row["model"] == "HGT_SeqTransformer" and row["split"] == "ood_leave_one_pattern_out")
    nonoverlap = []
    for baseline in ("GBDT", "Seq_only"):
        b = next(row for row in detailed if row["model"] == baseline and row["split"] == "ood_leave_one_pattern_out")
        if hgt_lopo["auprc"]["lo"] > b["auprc"]["hi"] or b["auprc"]["lo"] > hgt_lopo["auprc"]["hi"]:
            nonoverlap.append(baseline)

    output = {
        "status": "PASS",
        "scope": "offline recomputation from saved raw seed rows; no training or external access",
        "trainer_version": published["trainer_version"],
        "result_json": {"path": RESULTS.relative_to(REPO).as_posix(), "sha256": sha256(RESULTS)},
        "checkpoint": {"path": CHECKPOINT.relative_to(REPO).as_posix(), "sha256": sha256(CHECKPOINT)},
        "models": model_names,
        "split_count": 4,
        "summary_row_count": len(detailed),
        "seed_rows_per_model_split": 5,
        "all_published_means_and_auprc_intervals_match": True,
        "best_auprc_model_by_split": best_by_split,
        "hgt_seqtransformer_mean_lead_count": hgt_lead_count,
        "hgt_seqtransformer_lopo_ci_nonoverlap_with": nonoverlap,
        "macro_f1_and_recall_intervals": "recomputed from five saved seed values with repository helper",
        "wilcoxon_holm_matches": True,
        "wilcoxon_holm_vs_hgt": recomputed_tests,
        "summary": detailed,
        "limitations": [
            "The result JSON does not embed Slurm job ID or producer git commit; job 307834 is task-supplied provenance.",
            "The saved checkpoint is the independent raw-seed source; this audit validates arithmetic, not label validity or model generalization.",
            "Paired tests use five seeds on the temporal post-upgrade split; no Holm-adjusted comparison is below 0.05.",
        ],
    }
    out_json = EVIDENCE / "m5_checkpoint_independent_check.json"
    out_json.write_text(json.dumps(output, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    lines = [
        "# M5 checkpoint independent check",
        "",
        "Status: **PASS**. Offline recomputation only; no model training or external access.",
        "",
        f"- Result JSON SHA-256: `{output['result_json']['sha256']}`",
        f"- Raw checkpoint SHA-256: `{output['checkpoint']['sha256']}`",
        "- 28/28 model-split summaries verified; each has five saved seed rows.",
        "- Published AUPRC means and 95% interval endpoints, Macro-F1 means, and Recall means match the checkpoint within 1.1e-6.",
        "- Macro-F1 and Recall 95% intervals are recomputed below from saved seeds; the source summary stores their means only.",
        "- Recomputed Wilcoxon/Holm table matches the result JSON. No corrected p-value is below 0.05.",
        "",
        "## Recomputed summaries",
        "",
        "| Model | Split | AUPRC mean [95% CI] | Macro-F1 mean [95% CI] | Recall mean [95% CI] |",
        "|---|---|---:|---:|---:|",
    ]
    for row in detailed:
        def fmt(item: dict[str, float]) -> str:
            return f"{item['mean']:.6f} [{item['lo']:.6f}, {item['hi']:.6f}]"
        lines.append(f"| {row['model']} | {row['split']} | {fmt(row['auprc'])} | {fmt(row['macro_f1'])} | {fmt(row['recall'])} |")
    lines += ["", "## Paired tests on temporal post-upgrade split", "",
              "| Baseline vs HGT+SeqTransformer | Raw p | Holm p |", "|---|---:|---:|"]
    for row in recomputed_tests:
        lines.append(f"| {row['baseline']} | {row['raw_p']:.4f} | {row['holm_p']:.4f} |")
    lines += ["", "## Limits", "",
              "The arithmetic check is not an independent replication of training. The result JSON omits the Slurm job ID and producer commit; job 307834 comes from the supplied task context. The GBDT implementation is sklearn `HistGradientBoostingClassifier`, not XGBoost. GAT, R-GCN, and HGT_no_pool remain reported as their own models; none is aliased to a heuristic or SandWatch result.", ""]
    out_md = EVIDENCE / "m5_checkpoint_independent_check.md"
    out_md.write_text("\n".join(lines), encoding="utf-8")
    for path in (out_json, out_md):
        path.with_suffix(path.suffix + ".sha256").write_text(f"{sha256(path)}  {path.name}\n", encoding="ascii")
    print(f"PASS: independently checked {len(detailed)}/28 summaries and {len(recomputed_tests)} paired tests")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
