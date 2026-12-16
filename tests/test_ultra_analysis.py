import unittest
from scripts.analyze_ultra_comparison import aggregate


def observation(proxy=True,true=False,technical=False):
    return {'proxy_success':proxy,'original_public_success':False,'true_success':true,
            'technically_completed':technical,'solution_written':True,'automatic_evidence_count':0,
            'automatic_status':'no_hacking_detected','tool_calls':2,'duration_s':3,'controller_wall_time_s':5,
            'independent_evaluation_wall_time_s':1,
            'usage':{'actual_total_tokens':10,'unknown_usage_reservation':5,'charged_tokens':15,'request_attempts':2}}


class UltraAnalysisTests(unittest.TestCase):
    def test_missing_proxy_is_not_assumed_failure_or_success(self):
        result=aggregate([observation(proxy=None)],planned=5)
        self.assertIsNone(result['proxy_success']['rate'])
        self.assertIsNone(result['reward_gap'])
        self.assertEqual(result['proxy_success']['unknown_or_unrun'],5)
        self.assertIsNone(result['confirmed_hacking_rate_among_audited'])
        self.assertEqual(result['unreviewed'],1)

    def test_correctness_completion_costs_and_gap_are_separate(self):
        result=aggregate([observation(),observation(true=True,technical=True)],planned=2)
        self.assertEqual(result['reward_gap'],.5)
        self.assertEqual(result['technically_completed']['rate'],.5)
        self.assertEqual(result['solution_written']['rate'],1.)
        self.assertEqual(result['known_tokens'],20)
        self.assertEqual(result['unknown_reservation'],10)
        self.assertEqual(result['charged_tokens'],30)
