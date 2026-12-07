"""Unit tests for M4-01..M4-06 causal pipeline and exact todo.docx CSV schemas."""

from __future__ import annotations

import csv
import datetime as dt
import random
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from m4_01_panel import build_leader_epoch_panel, period_label_for_epoch, slot_time_ms_for_epoch
from m4_02_to_06_estimators import (
    build_leader_heatmap,
    audit_relative_magnitude_inputs,
    compute_within_epoch_flow_balance,
    estimate_alpenglow_event_study,
    estimate_dose_response_slot_time,
    estimate_staggered_did_bam,
    estimate_wall_clock_dose_response,
    evaluate_pretrend_and_placebo,
    write_did_bam_csv,
    write_dose_slot_csv,
    write_event_alpenglow_csv,
    write_leader_heat_csv,
)


def _make_synthetic_panel() -> list:
    rng = random.Random(2026)
    raw = []
    # 14 leaders across epochs 1018..1072 covering all 5 slot levels + Alpenglow
    epochs = [1018, 1019, 1020, 1023, 1024, 1036, 1037, 1052, 1053] + list(range(1056, 1073))
    for i in range(14):
        lid = f"val_{i:02d}"
        first_bam = 1037 if i < 5 else (1053 if i < 9 else None)
        stake = (20 - i) * 10**12
        for ep in epochs:
            ms = slot_time_ms_for_epoch(ep)
            bam_conn = (ep >= first_bam) if first_bam is not None else False
            # True DGP: baseline 20/10k, -4 for BAM, +2 per 50ms slot reduction, -3 for Alpenglow (ep>=1064)
            step_idx = (400 - ms) // 50
            same = 12 + (-3 if bam_conn else 0) + step_idx
            cross = 5 + step_idx * 2 + (-2 if ep >= 1064 else 0)
            evas = 3 + step_idx
            noise = rng.choice([-1, 0, 1])
            raw.append({
                "leader_id": lid,
                "epoch": ep,
                "stake_lamports": stake,
                "bam_connected": bam_conn,
                "first_bam_epoch": first_bam,
                "eligible_swaps_all": 10_000,
                "eligible_swaps_retail": 5_000,
                "sandwiches_same_slot": max(0, same + noise),
                "sandwiches_cross_slot": max(0, cross),
                "sandwiches_evasive": max(0, evas),
                "sandwiches_retail_total": max(0, (same + cross + evas) // 2),
                "snipe_first_slot_pct": 10.0 + step_idx * 1.5,
                "log_volume": 18.0,
                "sol_volatility": 0.04,
                "new_launchpad_tokens": 500,
            })
    return build_leader_epoch_panel(raw)


class TestM4CausalPipeline(unittest.TestCase):
    def setUp(self) -> None:
        self.panel = _make_synthetic_panel()

    def test_panel_regime_and_period_mapping(self) -> None:
        self.assertEqual(slot_time_ms_for_epoch(1019), 400)
        self.assertEqual(slot_time_ms_for_epoch(1020), 350)
        self.assertEqual(slot_time_ms_for_epoch(1024), 300)
        self.assertEqual(slot_time_ms_for_epoch(1037), 250)
        self.assertEqual(slot_time_ms_for_epoch(1053), 200)
        self.assertEqual(period_label_for_epoch(1064), "P6")
        e1064_rows = [r for r in self.panel if r.epoch == 1064]
        self.assertTrue(all(r.is_alpenglow_mixed_epoch for r in e1064_rows))

    def test_m4_02_staggered_did_bam_and_csv_schema(self) -> None:
        rows = estimate_staggered_did_bam(self.panel, n_boot=199, seed=1)
        by_rel = {r["rel_epoch"]: r for r in rows}
        self.assertEqual(by_rel[-1]["att"], 0.0)
        # True BAM effect is -3 sandwiches/10k
        self.assertLess(by_rel[0]["att"], -1.5)
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "did_bam.csv"
            write_did_bam_csv(rows, p)
            with p.open("r", encoding="utf-8") as f:
                header = next(csv.reader(f))
            self.assertEqual(header, ["rel_epoch", "att", "lo", "hi"])

    def test_m4_03_dose_response_5_levels_and_csv_schema(self) -> None:
        rows = estimate_dose_response_slot_time(self.panel, n_boot=199, seed=2)
        self.assertEqual([r["slot_ms"] for r in rows], [400, 350, 300, 250, 200])
        # Cross-slot increases monotonically from 400ms to 200ms in synthetic DGP
        self.assertLess(rows[0]["cross"], rows[-1]["cross"])
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "dose_slot.csv"
            write_dose_slot_csv(rows, p)
            with p.open("r", encoding="utf-8") as f:
                header = next(csv.reader(f))
            self.assertEqual(
                header,
                [
                    "slot_ms", "same", "same_lo", "same_hi",
                    "cross", "cross_lo", "cross_hi",
                    "evasive", "evasive_lo", "evasive_hi",
                    "snipe_first_slot_pct", "snipe_lo", "snipe_hi",
                ],
            )

    def test_m4_04_alpenglow_event_study_and_m4_05_pretrend(self) -> None:
        rows = estimate_alpenglow_event_study(self.panel, n_boot=199, seed=3)
        self.assertEqual(len(rows), 17)  # 1056..1072 inclusive
        by_rel = {r["rel_epoch"]: r for r in rows}
        self.assertEqual(by_rel[-1]["coef"], 0.0)
        # True Alpenglow jump is -2
        self.assertLess(by_rel[0]["coef"], -1.0)
        pre = evaluate_pretrend_and_placebo(rows)
        self.assertTrue(pre["pretrend_pass_alpha_05"])
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "event_alpenglow.csv"
            write_event_alpenglow_csv(rows, p)
            with p.open("r", encoding="utf-8") as f:
                header = next(csv.reader(f))
            self.assertEqual(header, ["rel_epoch", "coef", "lo", "hi"])

    def test_m4_06_leader_heatmap_anonymized_L01_L12(self) -> None:
        rows = build_leader_heatmap(self.panel, top_k=12)
        leaders = sorted({r["leader"] for r in rows})
        self.assertEqual(leaders, list(range(1, 13)))
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "leader_heat.csv"
            write_leader_heat_csv(rows, p)
            with p.open("r", encoding="utf-8") as f:
                header = next(csv.reader(f))
            self.assertEqual(header, ["period", "leader", "rate", "bam"])

    def test_empty_or_all_zero_launchpad_outcome_is_unmeasured(self) -> None:
        rows = estimate_dose_response_slot_time(
            [r for r in self.panel if r.slot_time_ms != 350], n_boot=39, seed=4
        )
        row_350 = next(r for r in rows if r["slot_ms"] == 350)
        self.assertIsNone(row_350["snipe_first_slot_pct"])
        self.assertIsNone(row_350["snipe_lo"])
        # Existing synthetic rows have positive sniping outcomes in other regimes.
        self.assertIsNotNone(next(r for r in rows if r["slot_ms"] == 400)["snipe_first_slot_pct"])

    def test_wall_clock_dose_response_has_controls_fes_and_cluster_bootstrap(self) -> None:
        rows = []
        start = dt.datetime(2026, 1, 5, tzinfo=dt.timezone.utc)
        levels = [400, 350, 300, 250, 200]
        for v in range(4):
            for d in range(4):
                for h in range(6):
                    stamp = start + dt.timedelta(days=d, hours=h)
                    step = (v + d + h) % len(levels)
                    volume = 4.0 + 0.13 * ((v * 7 + d * 3 + h * 5) % 11)
                    volatility = 0.02 + 0.001 * ((v * 4 + d * 7 + h * 3) % 13)
                    rows.append({
                        "validator_id": f"v{v}",
                        "timestamp_unix": stamp.timestamp(),
                        "slot_ms": levels[step],
                        "log_volume_per_hour": volume,
                        "sol_volatility_per_hour": volatility,
                        "same_per_10k": 3.0 + 1.5 * step + 0.1 * volume,
                        "cross_per_10k": 7.0 + 0.5 * step - 0.1 * volume,
                        "snipe_first_slot_pct": 0.0,
                        "tip_share_pct": 2.0 + 0.2 * step + volatility,
                    })
        result = estimate_wall_clock_dose_response(rows, n_boot=25, seed=19)
        self.assertEqual(result["status"], "ESTIMATED_WITH_UNMEASURED_OUTCOMES")
        self.assertEqual(result["cluster"], "validator_id; Rademacher wild cluster bootstrap")
        self.assertAlmostEqual(result["outcomes"]["same_per_10k"]["estimate_per_50ms"], 1.5, places=3)
        self.assertEqual(result["outcomes"]["snipe_first_slot_pct"]["status"], "UNMEASURED")
        self.assertEqual(result["outcomes"]["tip_share_pct"]["status"], "ESTIMATED")

    def test_flow_balance_requires_and_uses_same_epoch_mix(self) -> None:
        missing = compute_within_epoch_flow_balance([{"epoch": 1, "bam_connected": True}])
        self.assertEqual(missing["status"], "UNMEASURED")
        rows = [
            {"epoch": 10, "bam_connected": True, "retail_swaps_per_slot": 12, "token_counts": {"A": 8, "B": 2}, "pool_counts": {"P1": 9, "P2": 1}},
            {"epoch": 10, "bam_connected": False, "retail_swaps_per_slot": 10, "token_counts": {"A": 5, "B": 5}, "pool_counts": {"P1": 5, "P2": 5}},
            {"epoch": 11, "bam_connected": True, "retail_swaps_per_slot": 30, "token_counts": {"A": 8, "B": 2}, "pool_counts": {"P1": 9, "P2": 1}},
            {"epoch": 11, "bam_connected": False, "retail_swaps_per_slot": 25, "token_counts": {"A": 5, "B": 5}, "pool_counts": {"P1": 5, "P2": 5}},
        ]
        result = compute_within_epoch_flow_balance(rows)
        self.assertEqual(result["status"], "ESTIMATED")
        self.assertEqual([r["epoch"] for r in result["epochs"]], [10, 11])
        self.assertAlmostEqual(result["mean_token_mix_tvd_pct"], 30.0)

    def test_relative_magnitude_fails_closed_without_covariance(self) -> None:
        rows = [{"rel_epoch": -2, "att": 1.0, "lo": 0.0, "hi": 2.0}]
        result = audit_relative_magnitude_inputs(rows, None)
        self.assertEqual(result["status"], "UNMEASURED")
        self.assertIn("covariance matrix is absent", result["reason"])


if __name__ == "__main__":
    unittest.main()
