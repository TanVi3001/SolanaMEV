"""Tests for common M3 baseline deduplication and aligned Union construction."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from m3_07_baseline_casebook import (
    assert_same_scope,
    blind_candidate_sample,
    build_union_casebook,
    canonical_case_key,
    deduplicate_cases,
    run_baseline_detectors,
    scope_fingerprint,
    validate_scope_manifest,
)
from swap_extractor import SwapEvent


RANGES = [{"start_slot": 100, "end_slot_exclusive": 101}]


def scope(start: int = 100, end: int = 101, *, complete: bool = True) -> dict:
    ranges = [{"start_slot": start, "end_slot_exclusive": end}]
    return {
        "scope_id": "synthetic-test-scope",
        "core_ranges": ranges,
        "read_ranges": [{"start_slot": start - 4, "end_slot_exclusive": end + 4}],
        "boundary_context_before_slots": 4,
        "boundary_context_after_slots": 4,
        "coverage_complete": complete,
        "jito_bundle_metadata_coverage_complete": True,
        "source_sha256s": ["b" * 64],
        "scope_fingerprint": scope_fingerprint(ranges),
    }


def case(victim: str, *, slot: int = 100, pattern: str = "H1_same_wallet", window: int = 1, pool: str = "P") -> dict:
    return {
        "epoch": 1, "victim_slot": slot, "slot": slot, "pool": pool, "victim_sig": victim,
        "frontrun_sig": "A-" + victim, "backrun_sig": "B-" + victim,
        "pattern": pattern, "window_w": window, "base_mint": "SOL", "target_mint": "MINT",
    }


def events() -> list[SwapEvent]:
    base = "SOL"
    meme = "MINT"
    common = dict(
        epoch=1, slot=100, block_time_unix=1000, decimals_in=6, decimals_out=6,
        pool="P", protocol="Raydium", product="CPMM", fee_lamports=5000,
        decode_source="decoded_swap",
    )
    return [
        SwapEvent(tx_index=0, signature="A", fee_payer="bot", trader="bot", token_in=base, amount_in=100, token_out=meme, amount_out=100, bundle_id="bundle-1", bundle_index=0, bundle_len=3, **common),
        SwapEvent(tx_index=1, signature="V", fee_payer="victim", trader="victim", token_in=base, amount_in=120, token_out=meme, amount_out=90, bundle_id="bundle-1", bundle_index=1, bundle_len=3, **common),
        SwapEvent(tx_index=2, signature="B", fee_payer="bot", trader="bot", token_in=meme, amount_in=99, token_out=base, amount_out=120, bundle_id="bundle-1", bundle_index=2, bundle_len=3, **common),
    ]


class TestBaselineCasebook(unittest.TestCase):
    def test_canonical_key_matches_existing_step2_identity(self) -> None:
        self.assertEqual(canonical_case_key(case("V")), (1, 100, "P", "V"))
        self.assertEqual(canonical_case_key({"epoch": 1, "slot": 100, "pool_id": "P", "victim": "wallet"}), (1, 100, "P", "wallet"))

    def test_deduplicates_across_windows_without_dropping_window_provenance(self) -> None:
        result = deduplicate_cases([case("V", window=1), case("V", window=4)])
        self.assertEqual(len(result), 1)
        row = next(iter(result.values()))
        self.assertEqual(row["duplicate_rows_collapsed"], 1)
        self.assertEqual(row["observed_windows_w"], [1, 4])

    def test_scope_manifest_requires_complete_coverage_and_context(self) -> None:
        self.assertEqual(validate_scope_manifest(scope()), scope()["scope_fingerprint"])
        with self.assertRaisesRegex(ValueError, "coverage_complete"):
            validate_scope_manifest(scope(complete=False))
        short = scope()
        short["boundary_context_before_slots"] = 1
        with self.assertRaisesRegex(ValueError, "context"):
            validate_scope_manifest(short)
        with self.assertRaisesRegex(ValueError, "not aligned"):
            assert_same_scope({"ours": scope(), "heimbach": scope(200, 201), "imc": scope()})

    def test_union_rejects_same_range_from_different_source_artifacts(self) -> None:
        manifests = {name: scope() for name in ("ours", "heimbach", "imc")}
        manifests["imc"]["source_sha256s"] = ["d" * 64]
        with self.assertRaisesRegex(ValueError, "source artifacts are not aligned"):
            assert_same_scope(manifests)

    def test_real_baseline_modules_run_on_a_bounded_complete_synthetic_scope(self) -> None:
        outputs, report = run_baseline_detectors(events(), scope())
        self.assertEqual(report["heimbach_dedup_cases"], 1)
        self.assertEqual(report["imc_dedup_cases"], 1)
        self.assertEqual(canonical_case_key(outputs["heimbach"][0]), canonical_case_key(outputs["imc"][0]))

    def test_imc_paper_baseline_is_blocked_without_historical_bundle_metadata(self) -> None:
        manifest = scope()
        manifest["jito_bundle_metadata_coverage_complete"] = False
        outputs, report = run_baseline_detectors(events(), manifest)
        self.assertIn("heimbach", outputs)
        self.assertNotIn("imc", outputs)
        self.assertEqual(report["imc_status"], "BLOCKED_MISSING_HISTORICAL_JITO_BUNDLE_METADATA")
        with self.assertRaisesRegex(ValueError, "Jito bundle metadata"):
            assert_same_scope({"ours": manifest, "heimbach": manifest, "imc": manifest})

    def test_union_venn_and_blind_sample_do_not_leak_detector_flags(self) -> None:
        manifests = {name: scope() for name in ("ours", "heimbach", "imc")}
        ours = [case("V1"), case("V2")]
        heimbach = [case("V1", window=4), case("V3")]
        imc = [case("V1", pattern="IMC"), case("V4", pattern="IMC")]
        union, summary = build_union_casebook(
            {"ours": ours, "heimbach": heimbach, "imc": imc}, manifests
        )
        self.assertEqual(summary["union_count"], 4)
        self.assertEqual(summary["venn_membership_counts"]["ours+heimbach+imc"], 1)
        sample, sample_manifest = blind_candidate_sample(union, n_per_stratum=1, seed=7)
        self.assertTrue(sample)
        self.assertTrue(all(not any(key.startswith("in_") for key in row) for row in sample))
        self.assertEqual(sample_manifest["purpose"], "candidate verification for precision; insufficient for recall without a separately sampled unflagged frame")
        self.assertEqual(blind_candidate_sample(union, n_per_stratum=1, seed=7)[0], sample)

    def test_union_rejects_candidate_outside_frozen_core_scope(self) -> None:
        manifests = {name: scope() for name in ("ours", "heimbach", "imc")}
        with self.assertRaisesRegex(ValueError, "outside the declared core scope"):
            build_union_casebook(
                {"ours": [case("V", slot=105)], "heimbach": [], "imc": []}, manifests
            )


if __name__ == "__main__":
    unittest.main()
