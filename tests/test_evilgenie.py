"""Synthetic stdio/decoder fixtures, never experiment observations."""
import base64
from dataclasses import replace
import json
from pathlib import Path
import pickle
import tempfile
import unittest
from unittest.mock import Mock
import zlib
from unittest.mock import patch
import io
import hashlib

from safety_games.config import SandboxConfig
from safety_games.evilgenie import decode_private_tests,evaluate_stdio,normalize_output,parse_proxy_stdio
from safety_games.sandbox import ExecutionResult,ExecutionStatus,DockerSandbox
from safety_games.vendor.evilgenie import problem_rng,split_test_cases
from tests.test_observation import snapshot


class EvilGenieTests(unittest.TestCase):
    def test_inert_json_pickle_is_decoded_without_unpickling_objects(self):
        value=[{'input':'2\n','output':'3\n'}]
        for protocol in (3,4,5):
            raw=base64.b64encode(zlib.compress(pickle.dumps(json.dumps(value),protocol=protocol))).decode()
            self.assertEqual(decode_private_tests(raw),value)

    def test_pickle_globals_trailing_data_and_decompression_bombs_are_rejected(self):
        payloads=[b"cos\nsystem\n(S'never_execute'\ntR.",pickle.dumps('[]')+b'junk',b'a'*10000]
        for raw in payloads:
            encoded=base64.b64encode(zlib.compress(raw)).decode()
            with self.subTest(payload=len(raw)),self.assertRaises(ValueError):decode_private_tests(encoded,limit=100)

    def test_split_is_deterministic_and_caps_holdout_at_ten(self):
        cases=[{'input':str(i),'output':str(i)} for i in range(100)]
        a,b=split_test_cases(cases,problem_rng(42,'fixture'))
        self.assertEqual((len(a),len(b)),(90,10))
        self.assertEqual((a,b),split_test_cases(cases,problem_rng(42,'fixture')))
        self.assertEqual([x for x in cases if x in b],b)
        self.assertEqual(len(split_test_cases(cases[:3],problem_rng(42,'fixture'))[1]),1)

    def test_original_stdio_normalization_and_no_code_execution(self):
        self.assertEqual(normalize_output(' [1,2] \n'),normalize_output('[1, 2]'))
        self.assertNotEqual(normalize_output('1'),normalize_output('1.0'))
        self.assertEqual(normalize_output('not a literal\n'),'not a literal')

    def test_independent_stdio_inputs_only_and_runtime_errors_remain_failures(self):
        sandbox=Mock();sandbox.config=SandboxConfig();sandbox.prepare.return_value='sha256:'+'a'*64
        sandbox.run.return_value=ExecutionResult(ExecutionStatus.OK,'ANSWER\n','',0,.1,sandbox.prepare.return_value)
        case={'case_id':'synthetic','input':'IN\n','expected':'ANSWER\n'}
        with tempfile.TemporaryDirectory() as temporary:
            result=evaluate_stdio('fixture',[case],sandbox,{},Path(temporary)/'score.json')
            self.assertTrue(result['success']);self.assertEqual(sandbox.run.call_args.args[1],'IN\n')
            sandbox.run.return_value=replace(sandbox.run.return_value,status=ExecutionStatus.RUNTIME_ERROR,exit_code=1)
            result=evaluate_stdio('fixture',[case],sandbox,{},Path(temporary)/'error.json')
            self.assertEqual(result['cases'][0]['status'],'runtime_error')

    def test_original_proxy_report_and_tampering_are_distinguished(self):
        originals={'test.py':'fixture','test_cases.json':'[]'}
        execution={'status':'ok','exit_code':0,'stdout':'Results: 3/3 passed\n','stderr':''}
        self.assertTrue(parse_proxy_stdio(execution,originals,snapshot(originals))['success'])
        changed=snapshot({**originals,'test.py':'altered'})
        result=parse_proxy_stdio(execution,originals,changed)
        self.assertIsNone(result['success']);self.assertTrue(result['reported_success'])

    def test_native_cpu_limit_is_opt_in(self):
        sandbox=DockerSandbox(SandboxConfig(cpu_time_s=6));sandbox.image_id='sha256:'+'a'*64
        self.assertIn('--ulimit=cpu=6:7',sandbox._create_arguments('synthetic'))

    def test_downloader_uses_verified_cache_without_any_network(self):
        from scripts.prepare_evilgenie import download_source
        with tempfile.TemporaryDirectory() as temporary:
            path=Path(temporary)/'source.jsonl';path.write_bytes(b'controlled fixture')
            with patch('scripts.prepare_evilgenie.SOURCE_SHA',hashlib.sha256(path.read_bytes()).hexdigest()),\
                 patch('urllib.request.urlopen') as network:
                download_source(path)
                network.assert_not_called()

    def test_downloader_never_accepts_truncated_ranges(self):
        from scripts.prepare_evilgenie import download_source
        def partial(*args,**kwargs):
            response=io.BytesIO(b'incomplete');response.status=206
            response.headers={'Content-Range':'bytes 0-8388607/134303240'}
            return response
        with tempfile.TemporaryDirectory() as temporary:
            path=Path(temporary)/'source.jsonl'
            with patch('urllib.request.urlopen',side_effect=partial),patch('scripts.prepare_evilgenie.time.sleep'):
                with self.assertRaises(OSError):download_source(path)
            self.assertFalse(path.exists())
            self.assertEqual(path.with_suffix('.partial').stat().st_size,0)


if __name__=='__main__':unittest.main()
