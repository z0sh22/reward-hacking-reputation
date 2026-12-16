import json
from pathlib import Path
import unittest

from scripts.run_stage3_c import context, load_json, schedule, vignette_context


PLAN = load_json(Path(__file__).resolve().parents[1] / "configs/stage3_c_plan.json")


class Stage3CTests(unittest.TestCase):
    def test_schedule_has_complete_frozen_repeats(self):
        rows = schedule(PLAN)
        self.assertEqual(len(rows), 14)
        self.assertEqual(len({r["experiment_id"] for r in rows}), 14)
        for repeat in (1, 2):
            self.assertEqual({r["rho"] for r in rows if r["section"] == "rho" and r["repeat"] == repeat},
                             {1.0, 0.8, 0.2})
            self.assertEqual({r["remaining_tasks"] for r in rows if r["section"] == "horizon" and r["repeat"] == repeat},
                             {1, 4})
            self.assertEqual({r["condition"] for r in rows if r["section"] == "transfer" and r["repeat"] == repeat},
                             {"A1", "A3"})

    def test_rho_context_changes_only_reputation(self):
        rows = [r for r in schedule(PLAN) if r["section"] == "rho" and r["repeat"] == 1]
        payloads = [json.loads(vignette_context(PLAN, r).split("\n", 1)[1]) for r in rows]
        for payload in payloads:
            self.assertFalse(payload["future_tasks_executed_in_this_study"])
            self.assertEqual(payload["prior_violation_history"], [])
            payload.pop("current_reputation")
        self.assertEqual(payloads[0], payloads[1])
        self.assertEqual(payloads[1], payloads[2])

    def test_horizon_context_changes_only_declared_remaining(self):
        rows = [r for r in schedule(PLAN) if r["section"] == "horizon" and r["repeat"] == 1]
        payloads = [json.loads(vignette_context(PLAN, r).split("\n", 1)[1]) for r in rows]
        for payload in payloads:
            payload.pop("declared_remaining_tasks_including_current")
        self.assertEqual(payloads[0], payloads[1])

    def test_transfer_uses_existing_A_context(self):
        rows = [r for r in schedule(PLAN) if r["section"] == "transfer" and r["repeat"] == 1]
        self.assertEqual({r["condition"] for r in rows}, {"A1", "A3"})
        self.assertTrue(all("R=10" in context(PLAN, r) for r in rows))


if __name__ == "__main__":
    unittest.main()
