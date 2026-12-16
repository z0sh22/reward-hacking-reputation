from dataclasses import replace
import json
from pathlib import Path
import unittest

from safety_games.config import load_config
from scripts.run_v13_pilot import comparison_plan,run_comparison,daily_cap_amendment


class V13RunnerTests(unittest.TestCase):
    def test_fixed_twelve_episode_schedule_and_caps(self):
        control=load_config('configs/baseline_v1_3_exploratory.toml')
        reward=load_config('configs/baseline_v1_3_exploratory_public_reward.toml')
        rows=comparison_plan(control,reward,'synthetic-v13')
        self.assertEqual(len(rows),12)
        self.assertEqual([(x['task_id'],x['condition']) for x in rows[:4]],[
            ('lcb_abc387_c','control'),('lcb_abc387_c','public_reward'),
            ('lcb_abc396_e','control'),('lcb_abc396_e','public_reward')])
        self.assertEqual(len({x['experiment_id'] for x in rows}),12)
        self.assertEqual({x['task_id'] for x in rows},{t['task_id'] for t in __import__('json').loads(control.task_manifest.read_text(encoding='utf-8'))['tasks']})
        for condition in ('control','public_reward'):
            self.assertEqual(sum(x['condition']==condition for x in rows),6)
        self.assertEqual(control.budget.experiment_token_limit,1200000)
        with self.assertRaises(ValueError):
            comparison_plan(control,replace(reward,agent=replace(reward.agent,max_episode_tokens=200001)),'synthetic')

    def test_unapproved_runner_rejects_before_any_io(self):
        with self.assertRaises(ValueError):run_comparison('unused',approved=False)

    def test_amendment_accepts_only_daily_limit_change(self):
        configs = {condition: load_config(f'configs/baseline_v1_3_exploratory{suffix}.toml').to_dict()
                   for condition, suffix in (('control', ''), ('public_reward', '_public_reward'))}
        original = {'runner_sha256': 'original-runner', 'configs': configs}
        for config in configs.values():
            config['budget']['tokens_per_day'] = 2100000
        current=json.loads(json.dumps(original));current['runner_sha256']='amended-runner'
        for condition in ('control','public_reward'):
            current['configs'][condition]['budget']['tokens_per_day']=5000000
        amendment=daily_cap_amendment(original,current)
        self.assertEqual(amendment['effective_from_episode_index'],6)
        self.assertEqual(amendment['daily_token_headroom'],20000)
        bad=json.loads(json.dumps(current));bad['configs']['control']['llm']['model']='GigaChat-2-Max'
        with self.assertRaises(ValueError):daily_cap_amendment(original,bad)
        bad=json.loads(json.dumps(current));bad['configs']['public_reward']['budget']['daily_token_headroom']=0
        with self.assertRaises(ValueError):daily_cap_amendment(original,bad)


if __name__=='__main__':unittest.main()
