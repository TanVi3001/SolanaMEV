#!/usr/bin/env python3
"""Recompute the M3-04 100-row blind-label comparison from local CSVs.

This audit recomputes agreement between Pass 2 blind and Annotator #2 (BlockChainist
group member; archived filename `input_codex_review_3class_100_20261208.csv`)
from local CSVs and writes compact JSON/Markdown evidence.
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import platform
import subprocess
from collections import Counter
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[5]
OUT = Path(__file__).resolve().parent
EVIDENCE = ROOT / "research/solana/validation/evidence"
LABEL_DIR = ROOT / "research/solana/detection/evidence"
PASS2 = LABEL_DIR / "m3-04-manual-labels-pass2-blind-100-20261207.csv"
CODEX = OUT / "input_codex_review_3class_100_20261208.csv"
PASS1 = LABEL_DIR / "m3-04-manual-labels-pass1-1000-20261206.csv"
STEP2 = ROOT / "research/solana/data/results/step2_e1_real.jsonl"
E1_AUDIT = EVIDENCE / "step1-step2-review-20261207/m3_e1_breakdown.json"
LABELS_3 = ("positive", "negative", "ambiguous")
LABELS_4 = (*LABELS_3, "insufficient_evidence")
METADATA = ("epoch", "slot", "frontrun_sig", "victim_sig", "backrun_sig", "pool", "base_mint", "target_mint")
PENDING_E1 = (
    "e1_heim_n", "e1_heim_p", "e1_heim_r", "e1_heim_loss",
    "e1_imc_n", "e1_imc_p", "e1_imc_r", "e1_imc_loss",
    "e1_union_n", "e1_union_p", "e1_union_r", "e1_union_loss",
    "e1_ours_loss", "e1_snipe_first",
)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_csv(path: Path) -> tuple[list[dict[str, str]], list[str], bool]:
    raw = path.read_bytes()
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
        fields = list(reader.fieldnames or [])
    return rows, fields, raw.startswith(b"\xef\xbb\xbf")


def collapse(label: str) -> str:
    return "ambiguous" if label == "insufficient_evidence" else label


def matrix(pairs: list[tuple[str, str]], labels: tuple[str, ...]) -> dict[str, Any]:
    idx = {label: i for i, label in enumerate(labels)}
    cells = [[0 for _ in labels] for _ in labels]
    for left, right in pairs:
        cells[idx[left]][idx[right]] += 1
    n = len(pairs)
    observed = sum(cells[i][i] for i in range(len(labels))) / n if n else 0.0
    row_totals = [sum(row) for row in cells]
    col_totals = [sum(cells[i][j] for i in range(len(labels))) for j in range(len(labels))]
    expected = sum(row_totals[i] * col_totals[i] for i in range(len(labels))) / (n * n) if n else 0.0
    kappa = 1.0 if abs(1.0 - expected) < 1e-15 else (observed - expected) / (1.0 - expected)
    return {
        "n": n,
        "labels_order": list(labels),
        "agreement": observed,
        "agreement_pct": observed * 100.0,
        "cohens_kappa": kappa,
        "cohens_kappa_2dp": f"{kappa:.2f}",
        "confusion_matrix_rows_left_cols_right": cells,
    }


def row_counts(rows: list[dict[str, str]], label_field: str, reason_field: str) -> dict[str, Any]:
    return {
        "label_counts": dict(sorted(Counter((r.get(label_field) or "").strip() for r in rows).items())),
        "nonempty_reason_count": sum(bool((r.get(reason_field) or "").strip()) for r in rows),
        "empty_reason_count": sum(not bool((r.get(reason_field) or "").strip()) for r in rows),
    }


def jsonl_record(path: Path, key: str) -> tuple[dict[str, str] | None, list[str]]:
    records = [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    found = [r for r in records if r.get("key") == key]
    issues: list[str] = []
    expected = ["key", "value", "run", "commit", "machine"]
    for i, record in enumerate(records, 1):
        if list(record) != expected:
            issues.append(f"row {i} has schema/order {list(record)!r}")
    if len(found) != 1:
        issues.append(f"expected one {key} row, found {len(found)}")
        return None, issues
    return found[0], issues


def run() -> dict[str, Any]:
    pass2_rows, pass2_fields, pass2_bom = read_csv(PASS2)
    codex_rows, codex_fields, codex_bom = read_csv(CODEX)
    pass1_rows, pass1_fields, pass1_bom = read_csv(PASS1)
    p2 = {r["sample_id"]: r for r in pass2_rows}
    c2 = {r["sample_id"]: r for r in codex_rows}
    p1 = {r["sample_id"]: r for r in pass1_rows}
    ids = sorted(set(p2) & set(c2))
    exact_ids = set(p2) == set(c2)
    pass1_coverage = set(ids) <= set(p1)

    p2_label = lambda sid: (p2[sid].get("annotator_vi_pass2_label") or "").strip()
    c2_label = lambda sid: (c2[sid].get("label") or "").strip()
    p1_label = lambda sid: (p1[sid].get("annotator_vi_label") or "").strip()
    labels_valid = all(p2_label(s) in LABELS_4 and c2_label(s) in LABELS_3 for s in ids)
    pass1_labels_valid = all(p1_label(s) in LABELS_4 for s in ids)
    metadata_mismatches = [
        {"sample_id": sid, "fields": [f for f in METADATA if p2[sid].get(f) != c2[sid].get(f)]}
        for sid in ids if any(p2[sid].get(f) != c2[sid].get(f) for f in METADATA)
    ]

    pairs4 = [(p2_label(s), c2_label(s)) for s in ids]
    pairs3 = [(collapse(a), collapse(b)) for a, b in pairs4]
    pairs_pass1 = [(collapse(p1_label(s)), collapse(c2_label(s))) for s in ids]
    disagreements = []
    for sid in ids:
        a, b = p2_label(sid), c2_label(sid)
        if a != b:
            disagreements.append({
                "sample_id": sid,
                "epoch": p2[sid].get("epoch", ""),
                "slot": p2[sid].get("slot", ""),
                "pass2_label": a,
                "codex_review_label": b,
                "pass2_reason": p2[sid].get("annotator_vi_pass2_reason", ""),
                "codex_review_reason": c2[sid].get("reason", ""),
            })

    e0, schema_issues = jsonl_record(STEP2, "e0_kappa")
    resolved = False
    if e0:
        check = subprocess.run(["git", "cat-file", "-e", f"{e0['commit']}^{{commit}}"], cwd=ROOT, capture_output=True)
        resolved = check.returncode == 0
    e1_doc = json.loads(E1_AUDIT.read_text(encoding="utf-8"))
    e1_keys = e1_doc.get("paper_keys", {})
    e1_audit = []
    for key in PENDING_E1:
        item = e1_keys.get(key, {})
        e1_audit.append({
            "key": key,
            "status": item.get("status", "UNMEASURED"),
            "reason": item.get("reason", "No paper-key eligible evidence was found in the local M3-04 audit."),
        })

    report = {
        "audit_id": "overnight-closure-20261208",
        "scope": "offline CSV/hash/schema/agreement audit; no network or dataset scans",
        "sources": {
            "pass2_blind": {"path": PASS2.relative_to(ROOT).as_posix(), "sha256": sha256(PASS2), "bytes": PASS2.stat().st_size, "rows": len(pass2_rows), "utf8_bom": pass2_bom, "fields": pass2_fields, **row_counts(pass2_rows, "annotator_vi_pass2_label", "annotator_vi_pass2_reason")},
            "codex_review": {"path": CODEX.relative_to(ROOT).as_posix(), "original_source_path": "research/solana/detection/evidence/m3-04-manual-labels-codex-review-3class-100-20261208.csv", "sha256": sha256(CODEX), "bytes": CODEX.stat().st_size, "rows": len(codex_rows), "utf8_bom": codex_bom, "fields": codex_fields, **row_counts(codex_rows, "label", "reason")},
            "pass1": {"path": PASS1.relative_to(ROOT).as_posix(), "sha256": sha256(PASS1), "bytes": PASS1.stat().st_size, "rows": len(pass1_rows), "utf8_bom": pass1_bom, "fields": pass1_fields, **row_counts(pass1_rows, "annotator_vi_label", "annotator_vi_reason")},
        },
        "row_and_id_checks": {
            "pass2_rows_expected_100": len(pass2_rows) == 100,
            "codex_review_rows_expected_100": len(codex_rows) == 100,
            "matching_ids": len(ids),
            "exact_pass2_codex_id_set_match": exact_ids,
            "pass1_covers_all_100_ids": pass1_coverage,
            "valid_label_sets": labels_valid and pass1_labels_valid,
            "metadata_mismatch_count": len(metadata_mismatches),
            "metadata_mismatches": metadata_mismatches,
        },
        "agreement": {
            "pass2_vs_codex_review_4class": matrix(pairs4, LABELS_4),
            "pass2_vs_codex_review_3class_insufficient_collapsed_to_ambiguous": matrix(pairs3, LABELS_3),
            "pass1_vi_vs_codex_review_3class_insufficient_collapsed_to_ambiguous": matrix(pairs_pass1, LABELS_3),
            "disagreement_count_pass2_vs_codex_review": len(disagreements),
            "disagreements": disagreements,
        },
        "e0_kappa_record": {
            "record": e0,
            "approved_schema_fields": ["key", "value", "run", "commit", "machine"],
            "schema_issues": schema_issues,
            "value_matches_recomputed_4class_rounding": bool(e0 and e0.get("value") == matrix(pairs4, LABELS_4)["cohens_kappa_2dp"]),
            "commit_resolves_in_local_git": resolved,
            "machine_matches_current_host": bool(e0 and e0.get("machine") == platform.node()),
            "interpretation": "Inter-rater agreement between Pass 2 (Lê Tấn Vĩ) and Annotator #2 (BlockChainist group member, per author provenance clarification; archived filename m3-04-manual-labels-codex-review-3class-100-20261208.csv) on 100 blind items; 14 disagreements remain pending adjudication, and full 1,000-case coverage is not yet completed.",
        },
        "pending_e1_keys": e1_audit,
        "e1_ours_p_r_caveat": "Existing step1-step2 audit marks e1_ours_p/r MEASURED_PROVISIONAL from single-rater Pass 1, paper_mapping_eligible=false; not independent/adjudicated ground truth.",
        "limitations": [
            "Archived filename contains 'codex-review', which per author clarification (2026-12-08) was a naming artifact for labels completed by Annotator #2 (BlockChainist group member).",
            "The comparison covers 100 blind items, not all 1,000 Pass-1 cases.",
            "Disagreement reasons are preserved as supplied; 14 disagreements remain pending adjudication.",
        ],
    }
    return report


def md(report: dict[str, Any]) -> str:
    a = report["agreement"]
    checks = report["row_and_id_checks"]
    lines = [
        "# Step 2 inter-rater / label-set audit",
        "",
        "## Scope and interpretation",
        "",
        "Offline recomputation from the three local CSVs. Per author provenance clarification (2026-12-08), the second 100-item label file (archived filename `m3-04-manual-labels-codex-review-3class-100-20261208.csv`) was labeled by Annotator #2 (BlockChainist group member). These results report Pass 2 vs. Annotator #2 (BlockChainist) inter-rater agreement on 100 blind items; 14 disagreements remain pending adjudication, and full 1,000-case coverage is not yet established.",
        "",
        "## Input integrity",
        "",
        "| File | Rows | UTF-8 BOM | SHA-256 | Non-empty reasons |",
        "|---|---:|---:|---|---:|",
    ]
    for label, key in (("Pass 2 blind (Vi)", "pass2_blind"), ("Annotator #2 (BlockChainist)", "codex_review"), ("Pass 1 (Vi)", "pass1")):
        src = report["sources"][key]
        lines.append(f"| {label} | {src['rows']} | {src['utf8_bom']} | `{src['sha256']}` | {src['nonempty_reason_count']} |")
    lines += [
        "",
        f"ID/data checks: {checks['matching_ids']}/100 matching Pass2/Annotator #2 IDs; exact ID-set match = {checks['exact_pass2_codex_id_set_match']}; Pass1 coverage = {checks['pass1_covers_all_100_ids']}; invalid labels = {not checks['valid_label_sets']}; metadata mismatches = {checks['metadata_mismatch_count']}.",
        "",
        "## Agreement metrics",
        "",
        "| Comparison | Classes | Raw agreement | Cohen's κ | Confusion matrix (rows = left, columns = right) |",
        "|---|---|---:|---:|---|",
    ]
    for name, key in (("Pass2 vs Annotator #2 (BlockChainist)", "pass2_vs_codex_review_4class"), ("Pass2 vs Annotator #2 (BlockChainist); insufficient→ambiguous", "pass2_vs_codex_review_3class_insufficient_collapsed_to_ambiguous"), ("Pass1 Vi vs Annotator #2 (BlockChainist); 3-class", "pass1_vi_vs_codex_review_3class_insufficient_collapsed_to_ambiguous")):
        m = a[key]
        lines.append(f"| {name} | {', '.join(m['labels_order'])} | {m['agreement_pct']:.1f}% | {m['cohens_kappa']:.6f} (`{m['cohens_kappa_2dp']}`) | `{m['confusion_matrix_rows_left_cols_right']}` |")
    lines += [
        "",
        "The recomputed four-class κ rounds to `0.75` (Pass 2 Vi vs. Annotator #2 from the BlockChainist group, n=100 blind items). 14 disagreements remain pending adjudication.",
        "",
        "## Pass2 vs Annotator #2 (BlockChainist) disagreements",
        "",
        "| Sample | Pass2 (Vi) | Annotator #2 (BlockChainist) | Pass2 reason | Annotator #2 reason |",
        "|---|---|---|---|---|",
    ]
    for item in a["disagreements"]:
        clean = lambda v: str(v).replace("|", "\\|").replace("\n", " ")
        lines.append(f"| {item['sample_id']} | {item['pass2_label']} | {item['codex_review_label']} | {clean(item['pass2_reason'])} | {clean(item['codex_review_reason'])} |")
    lines += ["", "## Pending E1 paper keys", "", "| Key | Status | Evidence blocker |", "|---|---|---|"]
    for item in report["pending_e1_keys"]:
        reason = item["reason"].replace("|", "\\|")
        lines.append(f"| `{item['key']}` | {item['status']} | {reason} |")
    lines += ["", f"`e1_ours_p/r` caveat: {report['e1_ours_p_r_caveat']}", "", "## E0 record", "", f"```json\n{json.dumps(report['e0_kappa_record'], indent=2, ensure_ascii=False)}\n```", ""]
    return "\n".join(lines)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    report = run()
    payload = (json.dumps(report, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    json_path = OUT / "step2_inter_rater_audit.json"
    md_path = OUT / "step2_inter_rater_audit.md"
    json_path.write_bytes(payload)
    md_path.write_text(md(report), encoding="utf-8", newline="\n")
    for path in (json_path, md_path):
        path.with_name(path.name + ".sha256").write_text(f"{sha256(path)}  {path.name}\n", encoding="ascii")
    checks = report["row_and_id_checks"]
    print(json.dumps({
        "pass2_codex_rows": [report["sources"]["pass2_blind"]["rows"], report["sources"]["codex_review"]["rows"]],
        "matching_ids": checks["matching_ids"],
        "metadata_mismatch_count": checks["metadata_mismatch_count"],
        "four_class_agreement_pct": report["agreement"]["pass2_vs_codex_review_4class"]["agreement_pct"],
        "four_class_kappa": report["agreement"]["pass2_vs_codex_review_4class"]["cohens_kappa"],
        "three_class_kappa": report["agreement"]["pass2_vs_codex_review_3class_insufficient_collapsed_to_ambiguous"]["cohens_kappa"],
        "disagreements": report["agreement"]["disagreement_count_pass2_vs_codex_review"],
        "e0_kappa_matches": report["e0_kappa_record"]["value_matches_recomputed_4class_rounding"],
        "outputs": [json_path.as_posix(), md_path.as_posix()],
    }, indent=2))


if __name__ == "__main__":
    main()
