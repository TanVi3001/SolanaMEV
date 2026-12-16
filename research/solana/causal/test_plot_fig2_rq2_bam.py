"""Unit tests for causal/plot_fig2_rq2_bam.py using synthetic temp JSON (never writes to validation/evidence/)."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "plot_fig2_rq2_bam.py"


def _run_plot(tmp_path: Path, payload: dict) -> tuple[subprocess.CompletedProcess, Path]:
    in_json = tmp_path / "rq2_out.json"
    out_dir = tmp_path / "figs"
    in_json.write_text(json.dumps(payload), encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), str(in_json), str(out_dir)],
        capture_output=True,
        text=True,
        check=False,
    )
    return proc, out_dir


def test_plot_fig2_with_primary_and_bootstrap(tmp_path: Path):
    payload = {
        "cohort_event_time_per_100k": {
            "-18..-13": -1.5,
            "-12..-7": 0.4,
            "-6..-1": 0.0,
            "0..5": -2.1,
            "6..11": -1.8,
        },
        "primary": {"beta": -0.25},
        "primary_bootstrap": {"ci95": [-0.45, 0.05]},
    }
    proc, out_dir = _run_plot(tmp_path, payload)
    assert proc.returncode == 0, proc.stderr
    assert "written" in proc.stdout

    pdf_path = out_dir / "fig2_rq2_bam.pdf"
    png_path = out_dir / "fig2_rq2_bam.png"
    assert pdf_path.exists() and pdf_path.stat().st_size > 1000
    assert png_path.exists() and png_path.stat().st_size > 1000
    assert pdf_path.read_bytes().startswith(b"%PDF")
    assert png_path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")


def test_plot_fig2_handles_missing_primary_and_bootstrap(tmp_path: Path):
    payload = {
        "cohort_event_time_per_100k": {
            "-6..-1": 0.0,
            "0..5": 1.2,
        },
        "primary": None,
        "primary_bootstrap": {"draws_ok": 0, "ci95": None},
    }
    proc, out_dir = _run_plot(tmp_path, payload)
    assert proc.returncode == 0, proc.stderr
    assert (out_dir / "fig2_rq2_bam.pdf").exists()
    assert (out_dir / "fig2_rq2_bam.png").exists()
