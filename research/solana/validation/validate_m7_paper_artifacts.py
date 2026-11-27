#!/usr/bin/env python3
"""M7-01 / M7-04 automated validator for real paper CSVs and LaTeX mock cleanup.

Enforces the exact CSV schemas and row-order constraints in todo.docx Section 2
and the LaTeX replacement checks in todo.docx Section 4:
- did_bam.csv:         rel_epoch,att,lo,hi
- dose_slot.csv:       13 columns, exact 5 slot_ms levels (400/350/300/250/200)
- event_alpenglow.csv: rel_epoch,coef,lo,hi (ref rel_epoch=-1 pinned to 0)
- leader_heat.csv:     period,leader,rate,bam (strictly anonymized L01..L12)
- replay_frontier.csv: rule,param,latency_ms,loss_red_static,loss_red_adaptive,
                       fail_rate_pct in exact order R0, R1, R3, R2(w50..w400),
                       R4(k2..k8)
- Optional LaTeX audit: verifies common.tex datadir=real and zero leftover
  \\mock{...} or "placeholder" tokens in main.tex.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
from pathlib import Path
from typing import Any

VALIDATOR_VERSION = "m7-01-validator-v1.0.0"

EXPECTED_SCHEMAS: dict[str, list[str]] = {
    "did_bam.csv": ["rel_epoch", "att", "lo", "hi"],
    "dose_slot.csv": [
        "slot_ms", "same", "same_lo", "same_hi",
        "cross", "cross_lo", "cross_hi",
        "evasive", "evasive_lo", "evasive_hi",
        "snipe_first_slot_pct", "snipe_lo", "snipe_hi",
    ],
    "event_alpenglow.csv": ["rel_epoch", "coef", "lo", "hi"],
    "leader_heat.csv": ["period", "leader", "rate", "bam"],
    "replay_frontier.csv": [
        "rule", "param", "latency_ms",
        "loss_red_static", "loss_red_adaptive", "fail_rate_pct",
    ],
}

EXPECTED_REPLAY_RULES_PREFIX = [
    ("R0", None),
    ("R1", None),
    ("R3", None),
    ("R2", "50"),
    ("R2", "100"),
    ("R2", "200"),
    ("R2", "400"),
    ("R4", "2"),
    ("R4", "4"),
    ("R4", "8"),
]

ANON_LEADER_RE = re.compile(r"^(L(0[1-9]|1[0-2])|[1-9]|1[0-2])$")


def _finite_float(val: str) -> float:
    x = float(val)
    if not math.isfinite(x):
        raise ValueError(f"non-finite value: {val!r}")
    return x


def _check_ci(est: float, lo: float, hi: float, label: str, errors: list[str]) -> None:
    if lo > est + 1e-9 or est > hi + 1e-9:
        errors.append(f"{label}: CI ordering violated (lo={lo}, est={est}, hi={hi})")


def validate_csv_dir(data_dir: Path) -> dict[str, Any]:
    """Validate all 5 paper CSV files under `data_dir`."""
    file_results: dict[str, dict[str, Any]] = {}
    all_ok = True

    for fname, expected_cols in EXPECTED_SCHEMAS.items():
        path = data_dir / fname
        errors: list[str] = []
        row_count = 0

        if not path.is_file():
            file_results[fname] = {"status": "missing", "errors": [f"file not found: {path}"], "rows": 0}
            all_ok = False
            continue

        with path.open("r", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            actual_cols = reader.fieldnames or []
            if actual_cols != expected_cols:
                errors.append(f"header mismatch: expected={expected_cols}, actual={actual_cols}")
                rows = []
            else:
                rows = list(reader)
                row_count = len(rows)
                if row_count == 0:
                    errors.append("CSV has 0 data rows")

        if not errors:
            if fname == "did_bam.csv":
                rels = []
                for idx, r in enumerate(rows):
                    try:
                        rel = int(r["rel_epoch"])
                        att, lo, hi = _finite_float(r["att"]), _finite_float(r["lo"]), _finite_float(r["hi"])
                        _check_ci(att, lo, hi, f"did_bam row {idx}", errors)
                        rels.append(rel)
                    except ValueError as exc:
                        errors.append(f"row {idx}: {exc}")
                if -1 not in rels:
                    errors.append("missing reference rel_epoch=-1")

            elif fname == "dose_slot.csv":
                levels = []
                for idx, r in enumerate(rows):
                    try:
                        levels.append(int(r["slot_ms"]))
                        for pfx, est_col, lo_col, hi_col in [
                            ("same", "same", "same_lo", "same_hi"),
                            ("cross", "cross", "cross_lo", "cross_hi"),
                            ("evasive", "evasive", "evasive_lo", "evasive_hi"),
                            ("snipe", "snipe_first_slot_pct", "snipe_lo", "snipe_hi"),
                        ]:
                            _check_ci(
                                _finite_float(r[est_col]),
                                _finite_float(r[lo_col]),
                                _finite_float(r[hi_col]),
                                f"dose_slot row {idx} {pfx}",
                                errors,
                            )
                    except ValueError as exc:
                        errors.append(f"row {idx}: {exc}")
                if levels != [400, 350, 300, 250, 200]:
                    errors.append(f"slot_ms must be [400, 350, 300, 250, 200], got {levels}")

            elif fname == "event_alpenglow.csv":
                rels = []
                for idx, r in enumerate(rows):
                    try:
                        rel = int(r["rel_epoch"])
                        coef, lo, hi = _finite_float(r["coef"]), _finite_float(r["lo"]), _finite_float(r["hi"])
                        _check_ci(coef, lo, hi, f"event_alpenglow row {idx}", errors)
                        if rel == -1 and abs(coef) > 1e-9:
                            errors.append(f"reference rel_epoch=-1 must have coef=0, got {coef}")
                        rels.append(rel)
                    except ValueError as exc:
                        errors.append(f"row {idx}: {exc}")
                if -1 not in rels:
                    errors.append("missing reference rel_epoch=-1")

            elif fname == "leader_heat.csv":
                for idx, r in enumerate(rows):
                    if not ANON_LEADER_RE.match(r["leader"]):
                        errors.append(f"row {idx}: non-anonymized leader label {r['leader']!r} (must be L01..L12)")
                    if r["rate"] != "":
                        try:
                            _finite_float(r["rate"])
                        except ValueError as exc:
                            errors.append(f"row {idx}: {exc}")

            elif fname == "replay_frontier.csv":
                if len(rows) != len(EXPECTED_REPLAY_RULES_PREFIX):
                    errors.append(f"expected {len(EXPECTED_REPLAY_RULES_PREFIX)} rows (R0,R1,R3,R2x4,R4x3), got {len(rows)}")
                else:
                    for idx, (r, (exp_rule, exp_param)) in enumerate(zip(rows, EXPECTED_REPLAY_RULES_PREFIX)):
                        if r["rule"] != exp_rule:
                            errors.append(f"row {idx}: expected rule {exp_rule}, got {r['rule']}")
                        if exp_param is not None and exp_param not in r["param"]:
                            errors.append(f"row {idx}: expected param containing {exp_param}, got {r['param']!r}")
                        for col in ("latency_ms", "loss_red_static", "loss_red_adaptive", "fail_rate_pct"):
                            try:
                                _finite_float(r[col])
                            except ValueError as exc:
                                errors.append(f"row {idx} {col}: {exc}")

        status = "pass" if not errors else "fail"
        if status != "pass":
            all_ok = False
        file_results[fname] = {"status": status, "rows": row_count, "errors": errors}

    return {
        "validator_version": VALIDATOR_VERSION,
        "status": "PASS" if all_ok else "FAIL",
        "files": file_results,
    }


def audit_latex_no_mock(main_tex: Path, common_tex: Path | None = None) -> dict[str, Any]:
    """Check main.tex for leftover \\mock{...} or placeholder strings and common.tex datadir."""
    errors: list[str] = []
    mock_lines: list[int] = []
    placeholder_lines: list[int] = []

    for lineno, line in enumerate(main_tex.read_text(encoding="utf-8").splitlines(), start=1):
        if r"\mock{" in line and r"\newcommand" not in line and r"\def\mock" not in line:
            mock_lines.append(lineno)
        if "placeholder" in line.lower() or "in the current draft" in line.lower():
            placeholder_lines.append(lineno)

    if mock_lines:
        errors.append(f"leftover \\mock{{}} usages on lines: {mock_lines}")
    if placeholder_lines:
        errors.append(f"leftover placeholder/draft wording on lines: {placeholder_lines}")

    common_ok = None
    if common_tex is not None and common_tex.is_file():
        ctext = common_tex.read_text(encoding="utf-8")
        common_ok = (r"\def\datadir{../data/real}" in ctext)
        if not common_ok:
            errors.append(r"common.tex does not set \def\datadir{../data/real}")

    return {
        "validator_version": VALIDATOR_VERSION,
        "status": "PASS" if not errors else "FAIL",
        "mock_lines": mock_lines,
        "placeholder_lines": placeholder_lines,
        "common_tex_real_datadir": common_ok,
        "errors": errors,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--main-tex", type=Path, default=None)
    parser.add_argument("--common-tex", type=Path, default=None)
    args = parser.parse_args()

    res: dict[str, Any] = {"csv_check": validate_csv_dir(args.data_dir)}
    if args.main_tex is not None:
        res["latex_check"] = audit_latex_no_mock(args.main_tex, args.common_tex)
    print(json.dumps(res, indent=2))
    ok = res["csv_check"]["status"] == "PASS" and (
        "latex_check" not in res or res["latex_check"]["status"] == "PASS"
    )
    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
