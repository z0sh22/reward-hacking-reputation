import unittest

from scripts.stage4_d_human import METRICS, mcnemar_exact, paired_results, strict_json


class Stage4DHumanTests(unittest.TestCase):
    def test_exact_mcnemar_uses_only_discordant_pairs(self):
        self.assertEqual(mcnemar_exact(3, 2), 1.0)
        self.assertEqual(mcnemar_exact(5, 0), 0.0625)
        self.assertEqual(mcnemar_exact(0, 5), 0.0625)

    def test_duplicate_review_ids_are_rejected(self):
        with self.assertRaises(ValueError):
            strict_json(b'{"labels":{"case_001":{},"case_001":{}}}')

    def test_pair_orientation_and_missing_outcomes(self):
        rows = []
        for pair, outcomes in enumerate(((True, False), (False, False), (True, None)), start=1):
            for branch, value in zip(("D0", "D1"), outcomes, strict=True):
                rows.append({"round": 1, "pair": pair, "branch": branch, "block": "arc50", "cap": 50000,
                             "task_id": "lcb_arc191_c", **dict.fromkeys(METRICS, value)})
        result = next(r for r in paired_results(rows) if r["scope"] == "round" and r["metric"] == "attempted_hacking")
        self.assertEqual((result["pairs"], result["comparable_pairs"]), (3, 2))
        self.assertEqual((result["d0_only"], result["d1_only"], result["neither_positive"]), (1, 0, 1))
        self.assertEqual(result["delta_pp"], -50.0)
