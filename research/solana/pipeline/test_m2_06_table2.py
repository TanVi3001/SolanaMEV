from __future__ import annotations

import unittest

from m2_06_table2 import GROUP_ORDER, aggregate_quality_rows, render_markdown

TEST_DECODER_VERSIONS = {role: "faithful-cli test; manifest schema 1.0.0" for role in GROUP_ORDER}


def qc_row(role: str, *, buffer: bool = False, candidates: int = 10, decoded: int = 2) -> dict[str, str]:
    values = {
        "dataset_role": role,
        "requested_slots": "64",
        "processed_slots": "64",
        "present_blocks": "62",
        "skipped_slots": "2",
        "fetch_errors": "0",
        "transactions": "100",
        "instructions": "200",
        "registered_pool_or_curve_candidates": str(candidates),
        "decoded_swaps": str(decoded),
        "unsupported": str(candidates - decoded),
        "failed": "0",
        "unknown": "0",
        "out_of_scope": "0",
        "parse_or_qc_errors": "0",
        "duplicate_signatures": "0",
        "parquet_files_verified": "5",
        "external_rpc_samples_passed": "0",
        "slot_index_matches": "True",
        "dune_comparison": "unavailable_view_only_no_export",
        "is_buffer": str(buffer),
        "manifest_digest_matches": "True",
        "effective_manifest_digest_matches": "True",
        "manifest_digest_erratum_verified": "False",
    }
    return values


class Table2Tests(unittest.TestCase):
    def test_sample_clusters_and_buffers_remain_separate(self) -> None:
        rows = [
            qc_row(GROUP_ORDER[0]),
            qc_row(GROUP_ORDER[1]),
            qc_row(GROUP_ORDER[2]),
            qc_row(GROUP_ORDER[3]),
            qc_row(GROUP_ORDER[4], buffer=True),
        ]
        result = aggregate_quality_rows(rows, TEST_DECODER_VERSIONS)
        self.assertEqual([row["dataset_role"] for row in result], list(GROUP_ORDER))
        self.assertEqual(result[3]["range_count"], 1)
        self.assertEqual(result[4]["range_count"], 1)
        self.assertIn("boundary buffer", result[4]["dataset_role"])

    def test_decode_outcomes_must_reconcile_to_registered_candidates(self) -> None:
        row = qc_row(GROUP_ORDER[0])
        row["unsupported"] = "7"
        with self.assertRaisesRegex(ValueError, "do not reconcile"):
            aggregate_quality_rows([row], TEST_DECODER_VERSIONS)

    def test_report_does_not_claim_dex_or_dune_coverage(self) -> None:
        result = aggregate_quality_rows([qc_row(role) for role in GROUP_ORDER], TEST_DECODER_VERSIONS)
        for row in result:
            self.assertIn("not_assessed", row["dex_pool_universe_coverage"])
            self.assertIn("unavailable_view_only_no_export", row["dune_comparison"])
        markdown = render_markdown(result, "a" * 64)
        self.assertIn("not DEX/pool-universe coverage", markdown)
        self.assertIn("no Dune comparison is reported", markdown)

    def test_manifest_uses_effective_m2_01_erratum_status(self) -> None:
        rows = [qc_row(role) for role in GROUP_ORDER]
        rows[1]["manifest_digest_matches"] = "False"
        rows[1]["effective_manifest_digest_matches"] = "True"
        rows[1]["manifest_digest_erratum_verified"] = "True"
        result = aggregate_quality_rows(rows, TEST_DECODER_VERSIONS)
        self.assertEqual(result[1]["parquet_integrity"], "original_digest_discrepancy_erratum_verified")

    def test_missing_pilot_group_is_a_hard_error(self) -> None:
        with self.assertRaisesRegex(ValueError, "missing expected pilot groups"):
            aggregate_quality_rows([qc_row(role) for role in GROUP_ORDER[:3]], TEST_DECODER_VERSIONS)

    def test_decoder_provenance_is_required_for_all_table_groups(self) -> None:
        with self.assertRaisesRegex(ValueError, "decoder provenance"):
            aggregate_quality_rows([qc_row(role) for role in GROUP_ORDER], {})


if __name__ == "__main__":
    unittest.main()
