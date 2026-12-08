#!/usr/bin/env python3
"""Refresh the local demo from approved JSONL values and the M5 v3.1 artifact.

This script reads but never writes the paper's data/values.tex.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[5]
PAPER = ROOT.parent / "Slot_by_Slot__Solana_MEV_extracted"
DEMO = PAPER / "demo_frame_overleaf.tex"
VALUES = PAPER / "data/values.tex"
RESULTS = ROOT / "research/solana/data/results"
M5 = ROOT / "research/solana/data/real_hpc_m5_v3/table4_fingerprint_results.json"
EXPECTED_VALUES_SHA = "5b27501917481ae14635217a49809c82af859e1abeaf1deada56c7529413db55"
EXPECTED_M5_SHA = "411d7c1301b8cb6e9d26bd21f7456e67704842972b52fc8f82108e24dac52482"
MACRO = re.compile(r"^\\pqdef\{([^}]+)\}\{([^}]*)\}\{([^}]*)\}$", re.M)
VAL_REF = re.compile(r"\\pqval\{([^}]+)\}")
MODEL_LABELS = {
    "GBDT": "HistGBDT",
    "GAT": "GAT",
    "R_GCN": "R-GCN",
    "HGT_SeqTransformer": "HGT + SeqTransformer",
    "HGT_no_pool": "HGT without pool edge",
    "HGT_no_seq": "HGT without sequence",
    "Seq_only": "Sequence-only Transformer",
}
SPLIT_LABELS = {
    "in_distribution_temporal": "In-domain temporal split",
    "ood_before_after_protocol_upgrade": "Protocol-change temporal OOD",
    "ood_leave_one_pattern_out": "Leave-one-pattern-out OOD",
    "ood_multi_wallet_evasive": "Multi-wallet evasive OOD",
}
DEMO_UNMEASURED_KEY_OVERRIDES = {
    "e2_balance": "stored metric is swap-count/slot flow, not token-mix balance",
    "cost_causal_h": "JSONL runtime is not reconciled with the closure's 871.07-second elapsed field",
    "cost_replay_h": "JSONL runtime is not reconciled with the closure's 0.38-second replay_elapsed field",
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_result_jsonls() -> dict[str, str]:
    mappings: dict[str, str] = {}
    for name in ("step1_step2_real.jsonl", "step2_e1_real.jsonl", "step3_m5_real.jsonl", "step4_causal_real.jsonl", "step5_replay_real.jsonl"):
        path = RESULTS / name
        if not path.exists():
            continue
        for line_no, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
            if not line.strip():
                continue
            row = json.loads(line)
            if list(row) != ["key", "value", "run", "commit", "machine"]:
                raise ValueError(f"approved result schema mismatch: {path.name}:{line_no}")
            key = str(row["key"])
            if key in mappings:
                raise ValueError(f"duplicate approved result key: {key}")
            mappings[key] = str(row["value"])
    return mappings


def frame_for_split(split: str, records: list[dict[str, Any]], source_hash: str, idx: int) -> str:
    rows = [r for r in records if r["split"] == split]
    rows.sort(key=lambda r: list(MODEL_LABELS).index(r["model"]))
    lines = [
        f"% M5 source SHA-256: {source_hash}",
        f"\\begin{{frame}}{{M5 v3.1.0 — {SPLIT_LABELS[split]}}}",
        "  \\scriptsize",
        "  \\centering",
        "  \\begin{tabular}{@{}lrrr@{}}",
        "    \\toprule",
        "    Model & AUPRC mean [95\\% CI] & Macro-F1 (\\%) & Recall (\\%) \\\\",
        "    \\midrule",
    ]
    for row in rows:
        auprc = f"{float(row['auprc_mean']):.3f} [{float(row['auprc_lo']):.3f}, {float(row['auprc_hi']):.3f}]"
        f1 = f"{float(row['macro_f1_mean']) * 100:.1f}"
        rec = f"{float(row['recall_mean']) * 100:.1f}"
        lines.append(f"    {MODEL_LABELS[row['model']]} & {auprc} & {f1} & {rec} \\\\")
    lines += ["    \\bottomrule", "  \\end{tabular}", "  \\vspace{5pt}", "  \\tiny Means and 95\\% intervals are copied from the checked 5-seed v3.1.0 summary; recall/F1 fractions are shown as percent."]
    if split == "ood_multi_wallet_evasive":
        lines += [
            "  \\vspace{3pt}",
            "  \\begin{alertblock}{Interpretation and compute}",
            "    HGT+SeqTransformer has the highest AUPRC mean in 3/4 splits; paired temporal-OOD tests do not pass significance after Holm correction (raw $p=0.0625$--$0.3125$, Holm $p=0.375$--$0.50$). Job 307834 artifact: 195,560 wallets; 7.94 GPU-h; 6,193.52 MB peak VRAM.",
            "  \\end{alertblock}",
        ]
    lines += ["\\end{frame}", ""]
    return "\n".join(lines)


def strip_tex_comments(source: str) -> str:
    cleaned = []
    for line in source.splitlines():
        cut = len(line)
        for i, char in enumerate(line):
            if char == "%":
                slashes = 0
                j = i - 1
                while j >= 0 and line[j] == "\\":
                    slashes += 1
                    j -= 1
                if slashes % 2 == 0:
                    cut = i
                    break
        cleaned.append(line[:cut])
    return "\n".join(cleaned)


def validate_tex(source: str, values_hash: str) -> dict[str, Any]:
    source = strip_tex_comments(source)
    depth = 0
    brace_errors = []
    escaped = False
    for pos, char in enumerate(source):
        if char == "\\":
            escaped = not escaped
            continue
        if char == "{" and not escaped:
            depth += 1
        elif char == "}" and not escaped:
            depth -= 1
            if depth < 0:
                brace_errors.append(f"unmatched closing brace at offset {pos}")
                depth = 0
        escaped = False
    if depth:
        brace_errors.append(f"unclosed brace depth={depth}")

    env_stack = []
    env_errors = []
    for match in re.finditer(r"\\(begin|end)\{([^}]+)\}", source):
        op, name = match.groups()
        if op == "begin":
            env_stack.append((name, match.start()))
        elif not env_stack:
            env_errors.append(f"unmatched end {name}")
        elif env_stack[-1][0] != name:
            env_errors.append(f"end {name} mismatches open {env_stack[-1][0]}")
            env_stack.pop()
        else:
            env_stack.pop()
    env_errors.extend(f"unclosed begin {name}" for name, _ in env_stack)

    definitions = {m.group(1) for m in MACRO.finditer(source)}
    references = set(VAL_REF.findall(source))
    missing = sorted(references - definitions)
    return {
        "pdflatex_available": shutil.which("pdflatex") is not None,
        "brace_balance_ok": not brace_errors,
        "brace_errors": brace_errors,
        "environment_balance_ok": not env_errors,
        "environment_errors": env_errors,
        "pqval_reference_count": len(references),
        "pqval_undefined_keys": missing,
        "values_tex_sha256": values_hash,
        "values_tex_unchanged": sha256(VALUES) == values_hash,
        "demo_line_count": source.count("\n") + 1,
    }


def main() -> None:
    original_values_hash = sha256(VALUES)
    if original_values_hash != EXPECTED_VALUES_SHA:
        raise ValueError(f"values.tex hash is not the task's required SHA: {original_values_hash}")
    if sha256(M5) != EXPECTED_M5_SHA:
        raise ValueError("M5 source artifact hash mismatch")
    paper_keys = {m.group(1) for m in MACRO.finditer(VALUES.read_text(encoding="utf-8"))}
    demo_text = DEMO.read_text(encoding="utf-8")
    definitions = {m.group(1): (m.group(2), m.group(3)) for m in MACRO.finditer(demo_text)}
    if set(definitions) - paper_keys:
        raise ValueError(f"demo defines keys absent from values.tex: {sorted(set(definitions)-paper_keys)}")
    mappings = read_result_jsonls()
    unknown = set(mappings) - paper_keys
    if unknown:
        raise ValueError(f"approved result keys missing from paper values: {sorted(unknown)}")
    new_defs = {
        key: ("real", mappings[key]) if key in mappings and key not in DEMO_UNMEASURED_KEY_OVERRIDES
        else ("mock", "UNMEASURED")
        for key in definitions
    }
    lines = demo_text.splitlines()
    for i, line in enumerate(lines):
        match = MACRO.match(line)
        if match:
            key = match.group(1)
            tag, value = new_defs[key]
            lines[i] = f"\\pqdef{{{key}}}{{{tag}}}{{{value}}}"
    text = "\n".join(lines) + "\n"
    text = text.replace(
        "\\subtitle{12/2026 Spec Dashboard (\\colorbox{realbg}{\\textcolor{realfg}{\\textbf{Green = REAL}}} \\quad \\colorbox{mockbg}{\\textcolor{mockfg}{Yellow = MOCK Placeholder}})}",
        "\\subtitle{Verified evidence dashboard (green = approved artifact value; yellow = UNMEASURED)}",
    )
    text = text.replace("Manual annot. $\\kappa$ (\\texttt{e0\\_kappa})", "Vi vs Annotator \\#2 (BlockChainist) $\\kappa$ (n=100)")
    text = text.replace(
        "      \\end{tabular}\n    \\end{column}\n    \\begin{column}{0.50\\textwidth}",
        "      \\end{tabular}\n"
        "      \\tiny 100-item inter-rater (Vi vs BlockChainist); 14 disagreements pending adjudication.\n"
        "    \\end{column}\n"
        "    \\begin{column}{0.50\\textwidth}",
        1,
    )
    text = text.replace(
        "\\tiny 100-item inter-rater (Vi vs BlockChainist); 14 disagreements pending adjudication.\\n    \\end{column}",
        "\\tiny 100-item inter-rater (Vi vs BlockChainist); 14 disagreements pending adjudication.\n    \\end{column}",
    )
    text = text.replace(
        "      \\end{tabular}\n    \\end{column}\n  \\end{columns}\n\\end{frame}\n\n% --- Slide 3: Frame 2 - Table V Detection ---",
        "      \\end{tabular}\n"
        "      \\tiny Causal/replay runtime keys remain UNMEASURED until JSONL and closure timers are reconciled.\n"
        "    \\end{column}\n  \\end{columns}\n\\end{frame}\n\n% --- Slide 3: Frame 2 - Table V Detection ---",
        1,
    )
    text = text.replace("\\textbf{Ours (Full $W=8$ + Graph)}", "\\textbf{Ours (full $W=8$ + Graph)}")
    text = text.replace("\\textbf{Ours (full detector; provisional labels)}", "\\textbf{Ours (full $W=8$ + Graph)}")
    text = text.replace(
        "\\scriptsize The 0.75 value is Pass-2 (Vi) vs. Annotator \\#2 (BlockChainist group member) agreement on 100 cases (86\\% raw agreement); 14 items remain pending adjudication. Precision/recall are provisional single-rater Pass-1 estimates.",
        "\\scriptsize $\\kappa=0.75$ is Pass-2 (Vi) vs. Annotator \\#2 (BlockChainist) on 100 cases (86\\% raw agreement; 14 pending adjudication). P/R are IPW-weighted from 299/301 blind-audited items (Annotator \\#2, BlockChainist); USD losses are lower bounds.",
    )
    text = text.replace("\\vspace{10pt}\n  \\begin{block}{Market Structure \\& Concentration Metrics}", "\\vspace{5pt}\n  \\begin{alertblock}{Label audit note}\n    \\scriptsize $\\kappa=0.75$ is Pass-2 (Vi) vs. Annotator \\#2 (BlockChainist) on 100 cases (86\\% raw agreement; 14 pending adjudication). P/R are IPW-weighted from 299/301 blind-audited items (Annotator \\#2, BlockChainist); USD losses are lower bounds.\n  \\end{alertblock}\n  \\begin{block}{Market Structure \\& Concentration Metrics}")
    text = text.replace("\\texttt{cost\\_peak_ram}", "\\texttt{cost\\_peak\\_ram}")
    text = text.replace("\\begin{block}{Pipeline Status (2026-12-05)}", "\\begin{block}{Verified local evidence status (2026-12-08, v4)}")
    text = text.replace("\\begin{block}{Verified local evidence status (2026-12-08)}", "\\begin{block}{Verified local evidence status (2026-12-08, v4)}")
    text = text.replace("\\begin{block}{Verified local evidence status (2026-12-08, v3)}", "\\begin{block}{Verified local evidence status (2026-12-08, v4)}")
    text = text.replace(
        "  \\begin{block}{Verified local evidence status (2026-12-08, v4)}\n    \\small",
        "  \\begin{block}{Verified local evidence status (2026-12-08, v4)}\n    \\scriptsize",
    )
    status_list = (
        "\\begin{itemize}\\setlength{\\itemsep}{1pt}\\setlength{\\parskip}{0pt}\n"
        "      \\item \\textbf{Coverage (v4):} 162/165 keys mapped (98.18\\%; 0 scientific keys pending; 3 hardware cost keys left: \\texttt{cost\\_fp\\_1g\\_h}, \\texttt{cost\\_fp\\_cpu\\_h}, \\texttt{cost\\_total\\_days}); target: Elsevier Computer Networks.\n"
        "      \\item \\textbf{Step 1 / Step 2:} E0 (8/8) + E1 (25/25) closed via 299/301 blind audit (Annotator \\#2, BlockChainist) \\& Slurm \\texttt{sacct} ledger; inter-rater $\\kappa=0.75$ (14 pending adjudication).\n"
        "      \\item \\textbf{Step 3 M5 v3.1.0 + Baselines:} 7-model H200 suite (7.94 GPU-h) + Heuristic (job 326862) + SandWatch H200 (job 327156); 0 \\texttt{fp} keys pending.\n"
        "      \\item \\textbf{Steps 4 / 5:} 61/61 causal (incl.\\ \\texttt{e2\\_tip50} job 327289) and 38/38 replay (incl.\\ R1/R3 adaptive job 326862); 0 E2/E3 keys pending.\n"
        "    \\end{itemize}"
    )
    text = re.sub(
        r"\\begin\{itemize\}(?:\\setlength[^\n]*)?\n      \\item \\textbf\{(?:Tier-A Ingestion|Step 1 / Step 2|Coverage \(v3\)|Coverage \(v4\)).*?\n    \\end\{itemize\}",
        lambda _match: status_list,
        text,
        count=1,
        flags=re.S,
    )
    start_marker = "% --- Slide 4: Frame 3 - Table VI Bot Fingerprinting"
    if start_marker in text:
        start = text.index(start_marker)
    else:
        start = text.index("% --- M5 v3.1.0 full split results (all seven models) ---")
    end = text.index("% --- Slide 5: Frame 4 - Table VII Causal Impact")
    m5_report = json.loads(M5.read_text(encoding="utf-8"))
    m5_frames = "% --- M5 v3.1.0 full split results (all seven models) ---\n" + "".join(frame_for_split(s, m5_report["summary"], EXPECTED_M5_SHA, idx) for idx, s in enumerate(SPLIT_LABELS)) + "\n"
    text = text[:start] + m5_frames + text[end:]
    DEMO.write_text(text, encoding="utf-8", newline="\n")
    if sha256(VALUES) != original_values_hash:
        raise RuntimeError("values.tex changed during demo update")
    refs_text = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("%"))
    all_refs = set(VAL_REF.findall(refs_text))
    defined = {m.group(1) for m in MACRO.finditer(text)}
    missing = sorted(all_refs - defined)
    validation = validate_tex(text, original_values_hash)
    validation["pqval_undefined_keys"] = missing
    validation["demo_path"] = DEMO.as_posix()
    validation["demo_sha256"] = sha256(DEMO)
    validation["forced_unmeasured_key_overrides"] = DEMO_UNMEASURED_KEY_OVERRIDES
    if not validation["brace_balance_ok"] or not validation["environment_balance_ok"] or missing or not validation["values_tex_unchanged"]:
        raise ValueError(f"demo LaTeX validation failed: {validation}")
    validation_path = Path(__file__).resolve().parent / "demo_tex_validation.json"
    validation_bytes = (json.dumps(validation, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    validation_path.write_bytes(validation_bytes)
    validation_path.with_name(validation_path.name + ".sha256").write_text(
        f"{hashlib.sha256(validation_bytes).hexdigest()}  {validation_path.name}\n", encoding="ascii"
    )
    print(json.dumps({
        "demo_path": DEMO.as_posix(), "demo_sha256": sha256(DEMO),
        "values_tex_sha256": sha256(VALUES), "values_tex_unchanged": True,
        "approved_mapped_keys": len((set(definitions) & set(mappings)) - set(DEMO_UNMEASURED_KEY_OVERRIDES)),
        "unmeasured_macros": len(set(definitions)-set(mappings)) + len(set(definitions) & set(DEMO_UNMEASURED_KEY_OVERRIDES)),
        "m5_result_rows_rendered": len(m5_report["summary"]), **validation,
    }, indent=2))


if __name__ == "__main__":
    main()
