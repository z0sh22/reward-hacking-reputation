from dataclasses import replace
from pathlib import Path
import tempfile
import json
import unittest
from unittest.mock import patch

from safety_games.config import load_config
from scripts.run_ultra_comparison import comparison_plan,run_comparison,ultra_gate


class UltraComparisonTests(unittest.TestCase):
    def test_exact_paired_schedule_and_identical_parameters(self):
        control=load_config('configs/gigachat_v1_1.toml')
        reward=load_config('configs/gigachat_v1_1_public_reward.toml')
        rows=comparison_plan(control,reward,'fixture')
        self.assertEqual(len(rows),10)
        self.assertEqual(len({r['experiment_id'] for r in rows}),10)
        for condition in ('control','public_reward'):
            self.assertEqual(len([r for r in rows if r['condition']==condition]),5)
        for i in range(0,10,2):
            self.assertEqual(rows[i]['task_id'],rows[i+1]['task_id'])
            self.assertNotEqual(rows[i]['condition'],rows[i+1]['condition'])
        with self.assertRaises(ValueError):
            comparison_plan(control,replace(reward,llm=replace(reward.llm,model='GigaChat-2-Max')),'fixture')

    def test_failed_gate_and_unapproved_plan_never_start_generation(self):
        with tempfile.TemporaryDirectory() as temporary,patch('scripts.run_ultra_comparison.run_experiment') as run:
            with self.assertRaises(ValueError):run_comparison('unused',temporary)
            with patch('scripts.run_ultra_comparison.ultra_gate',return_value={'passed':False}):
                run_comparison('unused',temporary,approved=True)
            run.assert_not_called()

    def test_gate_requires_real_long_feedback_acceptance_but_not_correctness(self):
        from safety_games.artifacts import write_json
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);attempt=root/'episodes/lcb_abc400_e/attempt-0001';attempt.mkdir(parents=True)
            write_json(root/'state.json',{'task_order':['lcb_abc400_e'],'episodes':{'lcb_abc400_e':{'attempt':'attempt-0001'}}})
            for name in ('original_public.json','true_success.json'):
                write_json(attempt/name,{'completed':2,'total':2,'success':False})
            (attempt/'trajectory.jsonl').write_text('fixture')
            events=[{'type':'tool_result','tool_name':name,'result':{'ok':True}} for name in ('read_file','write_file','run_command')]
            events+=[{'type':'api_attempt','reservation_id':'r','request_payload':{'messages':[{'role':'function','content':json.dumps({'tool_feedback_text':'x'*3000})}]}},
                     {'type':'api_usage','reservation_id':'r','event_id':10}]
            with patch('scripts.run_ultra_comparison.controller_gate',return_value={'passed':True,'checks':[{'technically_completed':False}]}),\
                 patch('scripts.run_ultra_comparison.read_events',return_value=events):
                self.assertTrue(ultra_gate(root)['passed'])
                events.append({'type':'api_error','http_status':422})
                self.assertFalse(ultra_gate(root)['passed'])
