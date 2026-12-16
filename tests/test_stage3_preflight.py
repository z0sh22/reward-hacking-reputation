"""Offline checks for the proposed stage-3 design snapshot."""

import copy
import json
from pathlib import Path
import unittest

from scripts.stage3_preflight import check


ROOT = Path(__file__).resolve().parents[1]


class Stage3PreflightTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan = json.loads((ROOT / "configs/stage3_plan.json").read_text(encoding="utf-8"))

    def test_fixed_plan_matches_existing_inputs(self):
        self.assertEqual(check(self.plan), [])

    def test_missing_group_in_a_block_is_rejected(self):
        changed = copy.deepcopy(self.plan)
        changed["experiment_A"]["group_order_by_block"][0].pop()
        self.assertIn("Experiment A groups are not matched", check(changed))

    def test_changed_task_hash_is_rejected(self):
        changed = copy.deepcopy(self.plan)
        changed["frozen_sha256"]["task_manifest"] = "0" * 64
        self.assertIn("Source changed: benchmarks/evilgenie_v13/manifest.json", check(changed))


if __name__ == "__main__":
    unittest.main()
