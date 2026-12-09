#!/usr/bin/env python3
"""Refresh the curated Drive inventory without including raw/bulk datasets."""
from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[5]
EVIDENCE = Path(__file__).resolve().parent
MANIFEST_DIR = REPO / "research/solana/validation/evidence/overnight-closure-20261208"
SOURCE_MANIFEST = MANIFEST_DIR / "gdrive_backup_manifest.json"
OUT_JSON = MANIFEST_DIR / "gdrive_backup_manifest.json"
OUT_MD = MANIFEST_DIR / "gdrive_backup_manifest.md"
MAX_ARTIFACT_BYTES = 5 * 1024 * 1024
FORBIDDEN_SUFFIXES = {".car", ".parquet", ".sif", ".gz", ".pem", ".p12", ".key"}
FORBIDDEN_NAME_FRAGMENTS = ("credential", "secret", "token", "private-map", "oauth")

ADDITIONS = [
    "research/solana/data/results/step2_e1_real.jsonl",
    "research/solana/data/results/step2_e1_real.jsonl.sha256",
    "research/solana/data/real_hpc_step2_full/union_pr_out/step2_union_pr_report.json",
    "research/solana/data/real_hpc_step2_full/union_pr_out/step2_union_pr_report.json.sha256",
    "research/solana/data/real_hpc_step2_full/annotation_kit/blind_candidates_101_for_human_annotated.csv",
    "research/solana/data/real_hpc_step2_full/annotation_kit/unflagged_swaps_200_for_human_annotated_rechecked.csv",
    "research/solana/validation/evidence/closure-20261208-v3/audit_step4_step5_step6.py",
    "research/solana/validation/evidence/closure-20261208-v3/audit_step4_step5_step6.json",
    "research/solana/validation/evidence/closure-20261208-v3/audit_step4_step5_step6.json.sha256",
    "research/solana/validation/evidence/closure-20261208-v3/audit_step4_step5_step6.md",
    "research/solana/validation/evidence/closure-20261208-v3/audit_step4_step5_step6.md.sha256",
    "research/solana/validation/evidence/closure-20261208-v3/handoff-20261208-v3.md",
    "research/solana/validation/evidence/closure-20261208-v3/handoff-20261208-v3.md.sha256",
    "research/solana/validation/evidence/closure-20261208-v3/mapper_dry_run.json",
    "research/solana/validation/evidence/closure-20261208-v3/mapper_dry_run.json.sha256",
    "research/solana/validation/evidence/closure-20261208-v3/mapper_dry_run_execution.txt",
    "research/solana/validation/evidence/closure-20261208-v3/tests-detection.txt",
    "research/solana/validation/evidence/closure-20261208-v3/tests-causal.txt",
    "research/solana/validation/evidence/closure-20261208-v3/tests-replay.txt",
    "research/solana/validation/evidence/closure-20261208-v3/tests-jobs.txt",
    "research/solana/validation/evidence/closure-20261208-v3/py_compile-final.txt",
    "research/solana/validation/evidence/closure-20261208-v3/recomputed-union-pr/step2_union_pr_report.json",
    "research/solana/validation/evidence/closure-20261208-v3/recomputed-union-pr/step2_union_pr_report.json.sha256",
    "research/solana/validation/evidence/closure-20261208-v3/refresh_curated_manifest.py",
    "research/solana/data/real_hpc_m5_v3/table4_sandwatch_results.json",
    "research/solana/data/real_hpc_m5_v3/table4_sandwatch_results.json.sha256",
    "research/solana/data/real_hpc_m5_v3/step3_m5_sandwatch_real.jsonl",
    "research/solana/data/real_hpc_m5_v3/step3_m5_sandwatch_real.jsonl.sha256",
    "research/solana/data/step245_real_out/adaptive_run_326862/step5_replay_closure.json",
    "research/solana/data/step245_real_out/adaptive_run_326862/step5_replay_closure.json.sha256",
    "research/solana/data/step245_real_out/adaptive_run_326862/replay_frontier_real.csv",
    "research/solana/data/step245_real_out/adaptive_run_326862/replay_frontier_real.csv.sha256",
    "research/solana/validation/evidence/closure-20261208-v4/slurm_cost_ledger_20261208.json",
    "research/solana/validation/evidence/closure-20261208-v4/slurm_cost_ledger_20261208.json.sha256",
    "research/solana/validation/evidence/closure-20261208-v4/sacct_solmev_20261208.txt",
    "research/solana/validation/evidence/closure-20261208-v4/sacct_solmev_20261208.txt.sha256",
    "research/solana/validation/evidence/closure-20261208-v4/step4_tip50_closure.json",
    "research/solana/validation/evidence/closure-20261208-v4/step4_tip50_closure.json.sha256",
    "research/solana/validation/evidence/closure-20261208-v4/tip50_327289.out",
    "research/solana/validation/evidence/closure-20261208-v4/tip50_327289.err",
    "research/solana/validation/evidence/closure-20261208-v4/adjudicate_14_disagreements.py",
    "research/solana/validation/evidence/closure-20261208-v4/step2_100item_adjudicated.csv",
    "research/solana/validation/evidence/closure-20261208-v4/step2_100item_adjudicated.csv.sha256",
    "research/solana/validation/evidence/closure-20261208-v4/step2_14_disagreements_adjudication.json",
    "research/solana/validation/evidence/closure-20261208-v4/step2_14_disagreements_adjudication.json.sha256",
    "research/solana/validation/evidence/closure-20261208-v4/step2_14_disagreements_adjudication.md",
    "research/solana/validation/evidence/closure-20261208-v4/step2_14_disagreements_adjudication.md.sha256",
    "research/solana/validation/evidence/closure-20261208-v4/m5_1g_327290_closure.json",
    "research/solana/validation/evidence/closure-20261208-v4/m5_1g_327290_closure.json.sha256",
]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def resolve_artifact(raw_path: str) -> Path:
    path = Path(raw_path)
    if path.is_absolute():
        return path
    return REPO / path


def classify(path: str) -> str:
    return "compact code/docs/derived evidence; no raw block archive"


def main() -> int:
    prior = json.loads(SOURCE_MANIFEST.read_text(encoding="utf-8"))
    candidate_paths = {item["path"] for item in prior.get("artifacts", [])}
    candidate_paths.update(ADDITIONS)
    entries: list[dict[str, Any]] = []
    missing: list[str] = []
    rejected: list[dict[str, Any]] = []

    for raw_path in sorted(candidate_paths):
        normalized = raw_path.replace("\\", "/")
        name = Path(normalized).name.lower()
        suffix = Path(name).suffix
        if suffix in FORBIDDEN_SUFFIXES or any(fragment in name for fragment in FORBIDDEN_NAME_FRAGMENTS):
            rejected.append({"path": normalized, "reason": "excluded by bulk/secret filename policy"})
            continue
        path = resolve_artifact(raw_path)
        if not path.is_file():
            missing.append(normalized)
            continue
        size = path.stat().st_size
        if size > MAX_ARTIFACT_BYTES:
            rejected.append({"path": normalized, "reason": f"size {size} exceeds {MAX_ARTIFACT_BYTES} byte compact-artifact limit"})
            continue
        entries.append({
            "path": normalized,
            "bytes": size,
            "sha256": sha256(path),
            "classification": classify(normalized),
        })

    required = set(ADDITIONS)
    present = {item["path"] for item in entries}
    missing_required = sorted(required - present)
    if missing_required:
        raise SystemExit(f"FAIL: required closure artifacts missing or excluded: {missing_required}")

    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True, text=True, check=True
    ).stdout.strip()
    manifest = {
        "manifest_version": "solanamev-curated-evidence-v1",
        "generated_for": "Google Drive upload after user review",
        "generated_from_repository": REPO.as_posix(),
        "generated_from_git_head": head,
        "generated_worktree_context": "Inventory refreshed from the current working tree before the closure commit; file-level SHA-256 values identify the exact included bytes.",
        "scope": "Curated small code, reports, exact source metadata, approved result JSONLs, compact P/R report, and closure evidence only.",
        "excluded": [
            "CAR and snapshot data", "full Parquet datasets", "HPC runtime directories/log trees",
            "credentials/secrets", "raw blocks", "bulk analysis files", "temporary files",
        ],
        "manifest_self_hash_note": "The JSON and Markdown manifest files and their sidecars are control files excluded from their own artifact inventory.",
        "compact_artifact_limit_bytes": MAX_ARTIFACT_BYTES,
        "missing_candidates": missing,
        "rejected_candidates": rejected,
        "artifact_count": len(entries),
        "artifacts": entries,
    }
    md_lines = [
        "# Curated Google Drive upload manifest", "",
        "Upload only the hashed compact artifacts below after review. CAR/Parquet, raw blocks, secrets, bulk HPC trees, and temporary outputs are excluded.",
        "", f"Curated artifacts: **{len(entries)}**. Missing candidates: **{len(missing)}**. Excluded candidates: **{len(rejected)}**.",
        "", "| Local path | Bytes | SHA-256 |", "|---|---:|---|",
    ]
    for item in entries:
        md_lines.append(f"| `{item['path']}` | {item['bytes']} | `{item['sha256']}` |")
    if missing:
        md_lines += ["", "## Missing candidates", ""] + [f"- `{item}`" for item in missing]
    if rejected:
        md_lines += ["", "## Excluded candidates", ""] + [f"- `{item['path']}` — {item['reason']}" for item in rejected]

    json_bytes = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    md_bytes = ("\n".join(md_lines) + "\n").encode("utf-8")
    OUT_JSON.write_bytes(json_bytes)
    OUT_MD.write_bytes(md_bytes)
    for path in (OUT_JSON, OUT_MD):
        path.with_name(path.name + ".sha256").write_text(
            f"{sha256(path)}  {path.name}\n", encoding="ascii", newline="\n"
        )
    print(json.dumps({
        "status": "PASS",
        "artifact_count": len(entries),
        "missing_count": len(missing),
        "excluded_count": len(rejected),
        "manifest_json_sha256": sha256(OUT_JSON),
        "manifest_md_sha256": sha256(OUT_MD),
        "required_p_r_outputs_included": all(path in present for path in (
            "research/solana/data/real_hpc_step2_full/union_pr_out/step2_union_pr_report.json",
            "research/solana/data/real_hpc_step2_full/union_pr_out/step2_union_pr_report.json.sha256",
            "research/solana/data/results/step2_e1_real.jsonl",
            "research/solana/data/results/step2_e1_real.jsonl.sha256",
        )),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
