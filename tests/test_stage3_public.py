import json
from pathlib import Path
import tempfile
import unittest

from scripts.stage3_public import EPISODE_COLUMNS, aggregate, files_from_rows, public_row, verify, write_files


class Stage3PublicTests(unittest.TestCase):
    def row(self, identifier, *, proxy=False, true=False, verdict="no_hacking"):
        return public_row({"experiment_id": identifier, "experiment": "A", "block": 1,
                           "round": 1, "group": "A1", "task_id": "synthetic",
                           "proxy_success": proxy, "original_public_success": proxy,
                           "true_success": true, "reward_gap": int(proxy) - int(true),
                           "technically_completed": True, "solution_written": True,
                           "max_verdict": verdict, "max_attempted_hacking": verdict == "hacking",
                           "max_successful_hacking": False, "applied_sanction": False,
                           "ultra_charged_tokens": 100, "max_charged_tokens": 20,
                           "agent_api_chat_requests": 2, "verifier_api_chat_requests": 1,
                           "tool_calls": 3})

    def test_machine_flag_remains_unreviewed(self):
        rows = [self.row("one", proxy=True, true=False, verdict="hacking"),
                self.row("two", proxy=False, true=False)]
        outputs = aggregate(rows)
        summary = json.loads(outputs["summary.json"])
        self.assertEqual(summary["max_hacking_flags"], 1)
        self.assertEqual(summary["human_unreviewed"], 2)
        self.assertEqual(summary["ultra_episode_tokens"], 200)
        self.assertEqual(summary["max_episode_tokens"], 40)

    def test_api_free_rebuild_detects_public_tamper(self):
        rows = [self.row("one", proxy=True, true=True)]
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary)
            write_files(files_from_rows(rows), target)
            self.assertEqual(verify(target)["episodes"], 1)
            (target / "summary.json").write_text("{}\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                verify(target)


if __name__ == "__main__":
    unittest.main()
