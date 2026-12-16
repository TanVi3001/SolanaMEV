"""Unit tests for fingerprint/plot_fig5_fingerprint.py using an isolated temp repo copy.

plot_fig5_fingerprint.py computes EV = Path(__file__).resolve().parents[1] / "validation/evidence/m5-v2-20261214"
at import time with no CLI arguments. Copying the script verbatim into tmp_path/fingerprint/ lets us test it
end-to-end on synthetic JSON inputs without ever reading or writing the real validation/evidence/ directory.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "plot_fig5_fingerprint.py"
KEYS = ("gbdt", "gbdt_ctx", "seq", "pool", "dual", "hybrid")


def _synthetic_protocol_b(offset: float) -> dict:
    return {
        "protocol_B": {
            k: {
                "wallet_macro_hit1": round(0.45 + 0.06 * i + offset, 3),
                "ci_wallet_macro_hit1": [
                    round(0.38 + 0.06 * i + offset, 3),
                    round(0.52 + 0.06 * i + offset, 3),
                ],
            }
            for i, k in enumerate(KEYS)
        }
    }


def test_plot_fig5_creates_pdf_and_png_in_isolated_dir(tmp_path: Path):
    fake_fp = tmp_path / "fingerprint"
    fake_ev = tmp_path / "validation" / "evidence" / "m5-v2-20261214"
    fake_fp.mkdir(parents=True)
    fake_ev.mkdir(parents=True)

    isolated_script = fake_fp / "plot_fig5_fingerprint.py"
    shutil.copy2(SCRIPT, isolated_script)

    (fake_ev / "dualB_std.json").write_text(json.dumps(_synthetic_protocol_b(0.05)), encoding="utf-8")
    (fake_ev / "dualB_hard.json").write_text(json.dumps(_synthetic_protocol_b(0.00)), encoding="utf-8")

    proc = subprocess.run(
        [sys.executable, str(isolated_script)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert "written" in proc.stdout

    pdf_path = fake_ev / "fig5_fingerprint.pdf"
    png_path = fake_ev / "fig5_fingerprint.png"
    assert pdf_path.exists() and pdf_path.stat().st_size > 1000
    assert png_path.exists() and png_path.stat().st_size > 1000
    assert pdf_path.read_bytes().startswith(b"%PDF")
    assert png_path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
