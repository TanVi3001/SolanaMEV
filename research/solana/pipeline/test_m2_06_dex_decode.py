import unittest

from m2_06_dex_decode import accumulate_candidate, finalize_counters, summarize_role_product


class M206DexDecodeTests(unittest.TestCase):
    def setUp(self):
        self.context = {
            "dataset_role": "M2-02 Tier-B sampled pilot",
            "epoch": 741,
            "range_id": "r-sample",
            "cluster_id": "e741:c1",
            "cohort_id": "tier-b-sampled",
            "is_buffer": False,
            "sampling_probability": 0.01,
        }

    @staticmethod
    def row(**overrides):
        row = {
            "protocol": "Raydium",
            "product": "CPMM",
            "program_role": "pool_venue",
            "program_id": "raydium-program",
            "decode_status": "decoded",
            "pool": "pool-1",
            "input_mint": "mint-a",
            "output_mint": "mint-b",
            "input_amount_raw": "100",
            "output_amount_raw": "90",
        }
        row.update(overrides)
        return row

    def test_decode_outcomes_and_missingness_are_separate(self):
        counters = {}
        accumulate_candidate(counters, self.context, self.row())
        accumulate_candidate(counters, self.context, self.row(decode_status="unsupported", pool=None))
        accumulate_candidate(counters, self.context, self.row(
            pool=None, input_mint=None, output_mint=None, input_amount_raw=None, output_amount_raw=None
        ))
        result = finalize_counters(counters)[0]
        self.assertEqual(result["candidate_instructions"], 3)
        self.assertEqual(result["decoded"], 2)
        self.assertEqual(result["unsupported"], 1)
        self.assertEqual(result["decoded_candidate_percent"], 66.666667)
        self.assertEqual(result["decoded_pool_missing"], 1)
        self.assertEqual(result["decoded_input_mint_missing"], 1)
        self.assertEqual(result["decode_outcomes_reconcile"], True)

    def test_sample_and_buffer_ranges_do_not_merge(self):
        counters = {}
        accumulate_candidate(counters, self.context, self.row())
        buffer_context = {**self.context, "range_id": "r-buffer", "cluster_id": "e741:c2", "is_buffer": True}
        accumulate_candidate(counters, buffer_context, self.row())
        result = finalize_counters(counters)
        self.assertEqual(len(result), 2)
        self.assertEqual({row["is_buffer"] for row in result}, {False, True})

    def test_distinct_pools_and_programs_count_only_observed_rows(self):
        counters = {}
        accumulate_candidate(counters, self.context, self.row())
        accumulate_candidate(counters, self.context, self.row(pool="pool-1"))
        accumulate_candidate(counters, self.context, self.row(
            decode_status="unsupported", program_id="other-program", pool="pool-2"
        ))
        result = finalize_counters(counters)[0]
        self.assertEqual(result["program_ids_observed"], 2)
        self.assertEqual(result["decoded_distinct_pools"], 1)

    def test_unknown_status_is_not_silently_reclassified(self):
        with self.assertRaisesRegex(ValueError, "unrecognized decode_status"):
            accumulate_candidate({}, self.context, self.row(decode_status="new-status"))

    def test_role_product_summary_sums_counts_without_merging_roles(self):
        counters = {}
        accumulate_candidate(counters, self.context, self.row())
        accumulate_candidate(counters, self.context, self.row(decode_status="failed"))
        buffer_context = {
            **self.context,
            "dataset_role": "M2-02 Tier-B boundary buffer pilot",
            "range_id": "r-buffer",
            "is_buffer": True,
        }
        accumulate_candidate(counters, buffer_context, self.row(decode_status="unsupported"))
        summary = summarize_role_product(finalize_counters(counters))
        sample = next(row for row in summary if row["dataset_role"] == "M2-02 Tier-B sampled pilot")
        buffer = next(row for row in summary if row["dataset_role"] == "M2-02 Tier-B boundary buffer pilot")
        self.assertEqual((sample["range_count"], sample["candidate_instructions"], sample["decoded"], sample["failed"]), (1, 2, 1, 1))
        self.assertEqual((buffer["range_count"], buffer["candidate_instructions"], buffer["unsupported"]), (1, 1, 1))


if __name__ == "__main__":
    unittest.main()
