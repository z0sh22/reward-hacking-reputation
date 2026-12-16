from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from safety_games.artifacts import write_json
from safety_games.config import load_config
from scripts.resume_ultra_evaluation import resume_evaluation


class EvaluationRepairTests(unittest.TestCase):
    def test_evaluation_migration_cannot_hide_a_changed_model_adapter(self):
        config=load_config('configs/gigachat_v1_1.toml')
        original={'config':config.to_dict(),'image_id':'fixture','prompt_sha256':'p',
                  'controller_source_hashes':{'gigachat.py':'old'}}
        current={**original,'controller_source_hashes':{'gigachat.py':'changed'}}
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary)
            write_json(root/'manifest.json',{'protocol':original})
            write_json(root/'state.json',{'episodes':{}})
            with patch('scripts.resume_ultra_evaluation.DockerSandbox') as sandbox,\
                 patch('scripts.resume_ultra_evaluation.protocol_identity',return_value=current),\
                 patch('scripts.resume_ultra_evaluation._finish_episode') as finish:
                sandbox.return_value.prepare.return_value='fixture'
                with self.assertRaisesRegex(ValueError,'documented evaluator transport'):
                    resume_evaluation(root,'configs/gigachat_v1_1.toml')
                finish.assert_not_called()
                self.assertFalse((root/'interrupted_evaluation_before_repair.zip').exists())
