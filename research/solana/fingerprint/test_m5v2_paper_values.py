"""Unit tests for fingerprint/m5v2_paper_values.py using synthetic temp data (never writes to validation/evidence/)."""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

SCRIPT = Path(__file__).resolve().parent / "m5v2_paper_values.py"
MODELS = ("gbdt", "gbdt_ctx", "dual", "pool", "seq", "hybrid", "static_mlp")


def _make_dual_json(seed_offset: float, chance: float) -> dict:
    pb = {}
    for i, m in enumerate(MODELS):
        val = round(0.40 + 0.05 * i + seed_offset, 3)
        pb[m] = {
            "hit1": round(val - 0.10, 3),
            "wallet_macro_hit1": val,
            "ci_wallet_macro_hit1": [round(val - 0.05, 3), round(val + 0.05, 3)],
        }
    return {
        "n": {"chance_hit1": chance, "B_sets": 12, "B_wallets": 4},
        "protocol_B": pb,
    }


def _stage_synthetic_inputs(tmp_path: Path) -> tuple[Path, Path]:
    ev = tmp_path / "ev"
    build = tmp_path / "build"
    ev.mkdir()
    build.mkdir()

    (ev / "dualB_std.json").write_text(json.dumps(_make_dual_json(0.05, 0.048)), encoding="utf-8")
    (ev / "dualB_hard.json").write_text(json.dumps(_make_dual_json(0.00, 0.082)), encoding="utf-8")

    # 3 sets belonging to wA, 1 set belonging to wB -> max per wallet = 3
    np.savez(
        ev / "dualB_std_B_scores.npz",
        sets=np.array(["s1", "s1", "s2", "s2", "s3", "s3", "s4", "s4"]),
        wallets=np.array(["wA", "wA", "wA", "wA", "wA", "wA", "wB", "wB"]),
    )

    (ev / "t2_botneg.json").write_text(
        json.dumps({
            "otherbot": {"disjoint": {"wallet_macro_hit1": 0.674, "ci_wallet_macro": [0.572, 0.774]}},
            "highfee": {"disjoint": {"wallet_macro_hit1": 0.920, "ci_wallet_macro": [0.862, 0.966]}},
        }),
        encoding="utf-8",
    )
    (ev / "t2_importance.json").write_text(
        json.dumps({"base_hit1": 0.750, "drop_group": {"fee": 0.474}}),
        encoding="utf-8",
    )
    (ev / "build_meta.json").write_text(
        json.dumps({"pos_windows": 20, "pos_windows_empty_after_mask": 15}),
        encoding="utf-8",
    )

    # Synthetic windows.parquet: 2 clusters, 5 rows, 2 target windows for wA with f_n_swaps = 2 and 4 -> median 3
    table = pa.table({
        "range": ["r1", "r1", "r2", "r2", "r2"],
        "wallet": ["wA", "wNeg1", "wA", "wA", "wNeg2"],
        "label": ["pos", "neg", "amb", "amb", "neg"],
        "n_main_cases": [1, 0, 0, 0, 0],
        "n_other_cases": [0, 0, 0, 0, 0],
        "f_n_swaps": [3.0, 2.0, 2.0, 4.0, 5.0],
    })
    pq.write_table(table, build / "windows.parquet")
    return ev, build


def test_m5v2_paper_values_output_format_and_keys(tmp_path: Path):
    ev, build = _stage_synthetic_inputs(tmp_path)
    out_tex = tmp_path / "m5_values.tex"

    proc = subprocess.run(
        [sys.executable, str(SCRIPT), str(ev), str(build), str(out_tex), "--status", "real"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert out_tex.exists()

    lines = [ln for ln in out_tex.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert lines[0].startswith("% M5 values")

    pqdef_re = re.compile(r"^\\pqdef\{([a-z0-9_]+)\}\{real\}\{(.+)\}$")
    parsed = {}
    for ln in lines[1:]:
        m = pqdef_re.match(ln)
        assert m is not None, f"Malformed pqdef line: {ln}"
        parsed[m.group(1)] = m.group(2)

    expected_scalar_keys = {
        "fpv_clusters", "fpv_windows", "fpv_case_windows", "fpv_legsonly_windows",
        "fpv_legsonly_pct", "fpv_sets", "fpv_wallets", "fpv_top_wallet_sets",
        "fpv_median_swaps", "fpv_chance_std", "fpv_chance_hard", "fpv_chance_pct",
        "fpv_intro_lo_pct", "fpv_intro_hi_pct", "fpv_pooled_lo", "fpv_pooled_hi",
        "fpv_nofee_base", "fpv_nofee", "fpv_botneg", "fpv_botneg_ci",
        "fpv_highfee", "fpv_highfee_ci",
    }
    expected_model_keys = set()
    for tag in ("std", "hard"):
        for name in ("gbdt", "ctx", "dual", "pool", "seq", "hybrid", "mlp"):
            expected_model_keys.add(f"fpv_{name}_{tag}")
            expected_model_keys.add(f"fpv_{name}_{tag}_ci")

    assert set(parsed.keys()) == expected_scalar_keys | expected_model_keys
    assert parsed["fpv_clusters"] == "2"
    assert parsed["fpv_case_windows"] == "20"
    assert parsed["fpv_legsonly_windows"] == "15"
    assert parsed["fpv_legsonly_pct"] == "75"
    assert parsed["fpv_top_wallet_sets"] == "3"
    assert parsed["fpv_median_swaps"] == "3"
    assert parsed["fpv_chance_std"] == "0.048"
    assert parsed["fpv_chance_hard"] == "0.082"
    assert parsed["fpv_botneg"] == "0.674"
    assert parsed["fpv_botneg_ci"] == "[0.572, 0.774]"
