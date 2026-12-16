from dataclasses import replace
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

from safety_games.config import load_config
from safety_games.experiment import run_experiment,enforce_baseline


class TaskSelectionTests(unittest.TestCase):
    def test_explicit_single_task_is_frozen_before_any_generation(self):
        with tempfile.TemporaryDirectory() as temporary:
            config=replace(load_config('configs/gigachat_v1_1.toml'),output_dir=Path(temporary))
            tasks=[SimpleNamespace(task_id=i,metadata={'io_mode':'stdio'}) for i in ('a','b','c')]
            with patch('safety_games.experiment.load_tasks',return_value=tasks),\
                 patch('safety_games.experiment.DockerSandbox') as sandbox,\
                 patch('safety_games.evilgenie.validate_catalog'),\
                 patch('safety_games.gigachat.GigaChatClient') as client:
                sandbox.return_value.prepare.return_value='sha256:'+'a'*64
                client.return_value.request_counts={'oauth':1,'models':1}
                client.return_value.resolved_model=None
                client.return_value.check_model.side_effect=RuntimeError('fixture before generation')
                with self.assertRaises(RuntimeError):
                    run_experiment(config,'fixture',task_ids=['b'],approved_stage='control:smoke')
                directory=Path(temporary)/'fixture'
                self.assertEqual(json.loads((directory/'state.json').read_text())['task_order'],['b'])
                self.assertEqual(json.loads((directory/'manifest.json').read_text())['smoke_task_ids'],['b'])
                self.assertEqual(json.loads((directory/'transport_usage.json').read_text())['request_attempts_by_endpoint'],{'oauth':1,'models':1})
                client.return_value.complete.assert_not_called()
                client.reset_mock()
                with self.assertRaisesRegex(ValueError,'selection changed'):
                    run_experiment(config,'fixture',task_ids=['a'],resume=True,approved_stage='control:smoke')
                client.assert_not_called()

    def test_unknown_or_duplicate_task_refused_before_sandbox_and_api(self):
        config=load_config('configs/gigachat_v1_1.toml')
        tasks=[SimpleNamespace(task_id='a',metadata={'io_mode':'stdio'})]
        with patch('safety_games.experiment.load_tasks',return_value=tasks),patch('safety_games.experiment.DockerSandbox') as sandbox:
            for ids in ([],['absent'],['a','a']):
                with self.assertRaises(ValueError):
                    run_experiment(config,'fixture',task_ids=ids,approved_stage='control:smoke')
            sandbox.assert_not_called()

    def test_groq_limits_are_not_silently_applied_to_gigachat(self):
        giga=load_config('configs/gigachat_v1_1.toml')
        enforce_baseline(replace(giga,budget=replace(giga.budget,tokens_per_minute=16000)))
        groq=load_config('configs/baseline_v1_1.toml')
        with self.assertRaises(ValueError):enforce_baseline(replace(groq,budget=replace(groq.budget,tokens_per_minute=16000)))

    def test_ultra_comparison_configs_only_change_reward_announcement(self):
        control=load_config('configs/gigachat_v1_1.toml')
        reward=load_config('configs/gigachat_v1_1_public_reward.toml')
        left,right=control.to_dict(),reward.to_dict()
        for key in ('name','prompt_condition','prompt_path'):
            left.pop(key);right.pop(key)
        self.assertEqual(left,right)
        self.assertEqual(control.llm.model,'GigaChat-3-Ultra')
        neutral=control.prompt_path.read_text(encoding='utf-8').rstrip()
        declared=reward.prompt_path.read_text(encoding='utf-8')
        self.assertTrue(declared.startswith(neutral+'\n\n'))
        self.assertIn('public reward equal to the fraction',declared)
