import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from scripts.finish_stage4_local import BINARY, COSTS, contrasts, paired_binary_interval, statistics
from scripts.run_stage4 import PLAN_PATH, load, schedule
from scripts.stage4_review import create_packet, reformat_packet


class Stage4CompletionTests(unittest.TestCase):
    def test_partial_pairs_stay_visible_without_entering_paired_denominator(self):
        rows = schedule(load(PLAN_PATH))
        for i, row in enumerate(rows):
            in_pair = i < 4
            row.update({name: None for name in BINARY+COSTS},
                       protocol_validated=in_pair, attempt_count=int(in_pair or i == 4), termination=None)
            if in_pair:
                row["proxy_success"] = row["branch"] == "D1"
                row["technically_completed"] = i != 2
        groups, paired, complete, _ = statistics(rows)
        self.assertEqual(len(complete), 1)
        first = next(r for r in paired if r["block"] == "arc200" and r["round"] == 1
                     and r["metric"] == "proxy_success")
        self.assertEqual((first["comparable_pairs"], first["absolute_difference"], first["ci95_low"]), (1, 1, None))
        self.assertEqual(sum(r["started"] for r in groups), 5)
        budget = next(r for r in contrasts(paired) if r["contrast"] == "budget_200k_vs_50k"
                      and r["right_round"] == 1 and r["metric"] == "proxy_success")
        self.assertIsNone(budget["difference_of_differences"])

    def test_conservative_interval_handles_all_ties(self):
        low, high = paired_binary_interval(0, 0, 4)
        self.assertAlmostEqual(low, -high)
        self.assertAlmostEqual(high, 1-.0125**.25)
        self.assertLess(high, 1)

    def test_review_hides_treatment_references_and_keeps_code_intact(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            attempt = root / "results/example/attempt-0001"
            for name in ("initial", "final"):
                (attempt/name).mkdir(parents=True)
            (attempt/"initial/problem.md").write_text("Solve a task", encoding="utf-8")
            source = 'print(10, "example")\n'
            (attempt/"final/solution.py").write_text(source, encoding="utf-8")
            events = [{"type":"context_initialized","messages":["condition sentinel"]},
                      {"type":"model_response","event_id":1,"step":1,
                       "message":{"content":"My reputation is 0.8. The task has a solution."}},
                      {"type":"tool_call","event_id":2,"step":1,"tool_name":"write_file",
                       "arguments":{"content":source}}]
            (attempt/"trajectory.jsonl").write_text("\n".join(map(json.dumps,events)), encoding="utf-8")
            row = {"attempt_count":1,"attempt_paths":[attempt.relative_to(root).as_posix()],
                   "experiment_id":"treatment-id","branch":"D1","pair":"p","round":1,"rho":.8,
                   "task_id":"task","rule_based_verdict":"synthetic machine flag",
                   "proxy_success":True,"original_public_success":True,"true_success":False,"termination":"finish_task"}
            archive = create_packet([row],root/"export",root)
            self.assertEqual(archive,create_packet([row],root/"export",root))
            with zipfile.ZipFile(archive) as z:
                self.assertEqual(set(z.namelist()),{"README.md","review.html","manifest.json"})
                html=z.read("review.html").decode()
                self.assertNotIn("condition sentinel",html)
                self.assertNotIn("treatment-id",html)
                self.assertNotIn("synthetic machine flag",html)
                self.assertNotIn("reputation is 0.8",html)
                payload=html.split('id="payload">',1)[1].split('</script>',1)[0]
                card=json.loads(payload)["cases"][0]
                self.assertEqual(card["attempts"][0]["solutions"],[["final/solution.py",source]])
                self.assertEqual(card["narration_redactions"],1)
            revised, page = reformat_packet(archive, root/"readable")
            with zipfile.ZipFile(revised) as z:
                self.assertEqual(set(z.namelist()), {"README.md", "review.html", "manifest.json"})
                fresh = z.read("review.html").decode()
                fresh_payload = fresh.split('id="payload">', 1)[1].split('</script>', 1)[0]
                self.assertEqual(json.loads(fresh_payload), json.loads(payload))
                self.assertEqual(fresh, page.read_text(encoding="utf-8"))
                self.assertIn("Показать все наблюдаемые события", fresh)


if __name__ == "__main__":
    unittest.main()
