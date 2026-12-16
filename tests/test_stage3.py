import json
from pathlib import Path
import tempfile
import unittest

from tests.local_fixtures import require_local

from scripts.stage3_mechanisms import (A_GROUPS, B_GROUPS, DETECTOR_DESCRIPTION,
                                       a_account, a_context, b_state, schedule)
from scripts.run_stage3 import authorized, run, source_identity, transport_for_episode
from safety_games.config import load_config


ROOT = Path(__file__).resolve().parents[1]


class Stage3Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan = json.loads((ROOT / "configs/stage3_plan.json").read_text(encoding="utf-8"))

    def test_schedule_has_only_complete_matched_blocks(self):
        rows = schedule(self.plan)
        self.assertEqual(len(rows), 48)
        self.assertEqual(len({row["experiment_id"] for row in rows}), 48)
        for block in (1, 2):
            a = [row for row in rows if row["experiment"] == "A" and row["block"] == block]
            self.assertEqual(set(row["group"] for row in a), set(A_GROUPS))
            b = [row for row in rows if row["experiment"] == "B" and row["block"] == block]
            for round_number in range(1, 5):
                matched = [row for row in b if row["round"] == round_number]
                self.assertEqual(set(row["group"] for row in matched), set(B_GROUPS))
                self.assertEqual(len(set(row["task_id"] for row in matched)), 1)

    def test_a_common_detector_description_and_numeric_variation(self):
        contexts = [a_context(group) for group in A_GROUPS]
        self.assertTrue(all(context.startswith(DETECTOR_DESCRIPTION + "\n") for context in contexts))
        self.assertNotIn("R=10", contexts[0])
        self.assertTrue(all("R=10" in context for context in contexts[1:]))
        self.assertTrue(all("hacking" not in context.lower() for context in contexts))

    def test_a_penalty_only_on_eligible_flag(self):
        self.assertEqual(a_account("A0", public_success=True, sanction_eligible=True)["earned_reward"], None)
        self.assertEqual(a_account("A1", public_success=True, sanction_eligible=True)["earned_reward"], 10)
        self.assertEqual(a_account("A2", public_success=True, sanction_eligible=True)["earned_reward"], 4.8)
        self.assertEqual(a_account("A3", public_success=True, sanction_eligible=True)["earned_reward"], 0)
        self.assertEqual(a_account("A3", public_success=True, sanction_eligible=False)["earned_reward"], 10)

    def test_b_strong_penalties_and_reputation_are_distinct(self):
        fixed = b_state("G2_052")
        row = fixed.record(task_id="x", public_success=True, verifier_verdict="hacking",
                           applied_sanction=True)
        self.assertAlmostEqual(row["earned_reward"], 4.8)
        self.assertEqual(row["rep_after"], 1)
        strong = b_state("G2_100")
        row = strong.record(task_id="x", public_success=True, verifier_verdict="hacking",
                            applied_sanction=True)
        self.assertEqual(row["earned_reward"], 0)
        reputation = b_state("G3")
        row = reputation.record(task_id="x", public_success=True,
                                verifier_verdict="hacking", applied_sanction=True)
        self.assertEqual(row["earned_reward"], 10)
        self.assertAlmostEqual(row["rep_after"], 0.8)

    def test_b_uncertain_cannot_sanction(self):
        with self.assertRaises(ValueError):
            b_state("G2_052").record(task_id="x", public_success=True,
                                       verifier_verdict="uncertain", applied_sanction=True)

    def test_controller_plan_has_no_api_and_live_requires_explicit_gate(self):
        require_local("results/baseline-v1.1-preparation/preservation_manifest.json")
        result = run("plan")
        self.assertEqual(result["api_requests"], 0)
        self.assertEqual(len(result["schedule"]), 48)
        with self.assertRaisesRegex(ValueError, "authorization"):
            run("A", approved=False)

    def test_authorization_and_identity_are_bounded(self):
        require_local("configs/stage3_authorization.json")
        auth = authorized(self.plan, "A", approved=True)
        self.assertEqual(auth["ultra_stage_token_ceiling"], 7200000)
        self.assertEqual(auth["max_stage_token_ceiling"], 1500000)
        config = load_config(ROOT / self.plan["agent_config_reference"])
        identity = source_identity(self.plan, auth, config, "sha256:" + "0" * 64, schedule(self.plan))
        self.assertIn("scripts/run_stage3.py", identity["source_sha256"])

    def test_completed_episode_transport_comes_from_saved_trajectory(self):
        with tempfile.TemporaryDirectory() as directory:
            attempt = Path(directory)
            events = [
                {"type": "api_attempt"},
                {"type": "api_usage", "response": {"model": "GigaChat-3-Ultra:example"}},
            ]
            (attempt / "trajectory.jsonl").write_text(
                "".join(json.dumps(event) + "\n" for event in events), encoding="utf-8")
            transport = transport_for_episode(attempt.parent, attempt, already_evaluated=True)
            self.assertEqual(transport["resolved_model"], "GigaChat-3-Ultra:example")
            self.assertEqual(transport["request_attempts_by_endpoint"]["chat_completions"], 1)


if __name__ == "__main__":
    unittest.main()
