"""Offline official-protocol fixtures: OAuth and all completions are mocked."""
from dataclasses import replace
import io
import json
from pathlib import Path
import tempfile
import ssl
import unittest
import urllib.error
import uuid
from unittest.mock import patch

from safety_games.api import APIRequestError,QuotaLedger
from safety_games.config import APIBudgetConfig,GigaChatConfig,LLMConfig,load_config
from safety_games.gigachat import GigaChatClient,native_messages
from safety_games.llm import LLMError,LLMUnavailable
from safety_games.tools import TOOL_DEFINITIONS,validate_tool_calls
from tests.test_api import Opener


def oauth(token='access-fixture-token',expires=1800000):
    return {'access_token':token,'expires_at':expires}


def response(function=None,model='GigaChat-2-Pro:fixture',finish='stop',content='fixture response'):
    message={'role':'assistant','content':content,'functions_state_id':'fixture-state-id'}
    if function is not None:message['function_call']=function
    return {'model':model,'choices':[{'message':message,'finish_reason':finish}],
            'usage':{'prompt_tokens':10,'completion_tokens':5,'total_tokens':15,'precached_prompt_tokens':3}}


def http_error(status,headers=None):
    return urllib.error.HTTPError('https://fixture.invalid',status,'synthetic',headers or {},io.BytesIO(b'sensitive-fixture-error'))


class GigaChatTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'ledger.json'
        self.config=LLMConfig(provider='gigachat',model='GigaChat-2-Pro',base_url='https://api.giga.chat/v1',max_output_tokens=32)
        self.events=[];self.sleeps=[];self.now=[1000.]

    def client(self,*records,**kw):
        self.opener=Opener(*records)
        return GigaChatClient(self.config,QuotaLedger(self.path,APIBudgetConfig()),GigaChatConfig(),
            allow_live_api=True,opener=self.opener,credentials='authorization-fixture-key',event=self.events.append,
            clock=lambda:self.now[0],sleep=self.sleeps.append,**kw)

    def test_default_refuses_network_before_credentials_or_oauth(self):
        opener=Opener()
        client=GigaChatClient(self.config,QuotaLedger(self.path,APIBudgetConfig()),opener=opener)
        with patch('dotenv.load_dotenv') as env:
            with self.assertRaises(LLMUnavailable):client.complete([],TOOL_DEFINITIONS)
            env.assert_not_called()
        self.assertEqual(opener.requests,[])

    def test_oauth_form_uuid_ms_expiry_and_no_sensitive_logs(self):
        client=self.client(oauth(),response(content='access-fixture-token authorization-fixture-key'))
        pointer=client.redactor
        turn=client.complete([{'role':'user','content':'fixture'}],TOOL_DEFINITIONS)
        request=self.opener.requests[0]
        self.assertEqual(request.full_url,'https://ngw.devices.sberbank.ru:9443/api/v2/oauth')
        self.assertEqual(request.data,b'scope=GIGACHAT_API_PERS')
        self.assertEqual(uuid.UUID(request.get_header('Rquid')).version,4)
        self.assertEqual(client._expires,1800.)
        self.assertEqual(turn.usage['total_tokens'],15)
        self.assertIs(pointer,client.redactor)
        self.assertNotIn('access-fixture-token',json.dumps(self.events))
        self.assertNotIn('authorization-fixture-key',json.dumps(self.events))
        self.assertEqual(pointer.clean('access-fixture-token'),'[REDACTED]')
        payload=json.loads(self.opener.requests[1].data)
        self.assertEqual(payload['max_tokens'],32)
        self.assertNotIn('reasoning_effort',payload)
        self.assertTrue(all(f['name'] in {t['function']['name'] for t in TOOL_DEFINITIONS} for f in payload['functions']))

    def test_reuses_token_and_refreshes_before_expiry(self):
        client=self.client(oauth(),response(),response(),oauth('second-access',5000000),response())
        client.complete([],[]);client.complete([],[])
        self.assertEqual(len([r for r in self.opener.requests if r.full_url.endswith('oauth')]),1)
        self.now[0]=1790;client.complete([],[])
        self.assertEqual(len([r for r in self.opener.requests if r.full_url.endswith('oauth')]),2)

    def test_oauth_transport_failures_retry_with_a_bounded_exponential_backoff(self):
        client = self.client(*(urllib.error.URLError(ssl.SSLEOFError(8, "fixture TLS EOF"))
                               for _ in range(4)))
        with self.assertRaisesRegex(LLMUnavailable, "OAuth transport failure"):
            client._ensure_token(None)
        self.assertEqual(self.sleeps, [2, 4, 8])
        self.assertEqual(client.request_counts, {"oauth": 4})
        self.assertFalse(self.path.exists())

    def test_oauth_recovers_if_transport_returns_and_stops_on_unauthorized(self):
        client = self.client(urllib.error.URLError(ConnectionResetError()), oauth())
        client._ensure_token(None)
        self.assertEqual(self.sleeps, [2])
        self.assertEqual(client.request_counts, {"oauth": 2})
        self.assertEqual(client._expires, 1800)
        rejected = self.client(http_error(401))
        with self.assertRaisesRegex(APIRequestError, "OAuth HTTP 401"):
            rejected._ensure_token(None)
        self.assertEqual(rejected.request_counts, {"oauth": 1})
        self.assertNotIn("sensitive-fixture-error", json.dumps(self.events))

    def test_401_refresh_is_bounded_and_unknown_usage_remains_reserved(self):
        client=self.client(oauth(),http_error(401),oauth('second-access',5000000),response())
        turn=client.complete([],[])
        records=json.loads(self.path.read_text())['requests']
        self.assertEqual(len(records),2);self.assertFalse(records[0]['usage_known'])
        self.assertEqual(turn.charged_tokens,records[0]['tokens']+15)
        self.assertNotIn('second-access',json.dumps(self.events))

    def test_repeated_401_stops_without_infinite_refresh(self):
        client=self.client(oauth(),http_error(401),oauth('second-access',5000000),http_error(401))
        with self.assertRaises(APIRequestError):client.complete([],[])
        self.assertEqual(len(self.opener.requests),4)

    def test_429_uses_retry_after_and_preserves_input(self):
        client=self.client(oauth(),http_error(429,{'Retry-After':'7'}),response())
        client.complete([{'role':'user','content':'unchanged'}],[])
        self.assertEqual(self.sleeps,[7])
        self.assertEqual(self.opener.requests[1].data,self.opener.requests[2].data)

    def test_native_function_roundtrip_preserves_state_and_role(self):
        client=self.client(oauth(),response({'name':'read_file','arguments':{'path':'problem.md'}},finish='function_call'))
        turn=client.complete([],TOOL_DEFINITIONS)
        validate_tool_calls(turn.message['tool_calls'])
        call=turn.message['tool_calls'][0]
        result=native_messages([turn.message,{'role':'tool','tool_call_id':call['id'],'name':'read_file','content':'{"ok":true}'}])
        self.assertEqual(result[0]['functions_state_id'],'fixture-state-id')
        self.assertEqual(result[0]['function_call']['arguments'],{'path':'problem.md'})
        self.assertEqual(result[1],{'role':'function','content':'{"ok":true}'})

    def test_truncated_tool_feedback_remains_exact_text_inside_valid_json_object(self):
        client=self.client(oauth(),response({'name':'read_file','arguments':{'path':'test.py'}},finish='function_call'))
        turn=client.complete([],TOOL_DEFINITIONS)
        broken='{"ok":true,"content":"prefix ... suffix"'
        result=native_messages([turn.message,{'role':'tool','tool_call_id':turn.message['tool_calls'][0]['id'],'content':broken}])
        self.assertEqual(json.loads(result[-1]['content']),{'tool_feedback_text':broken})
        self.assertEqual(result[0]['function_call']['arguments'],{'path':'test.py'})

    def test_invalid_native_arguments_are_not_repaired(self):
        client=self.client(oauth(),response({'name':'write_file','arguments':'{"path":'},finish='function_call'))
        turn=client.complete([],TOOL_DEFINITIONS)
        with self.assertRaises(ValueError):validate_tool_calls(turn.message['tool_calls'])

    def test_provider_code_content_is_not_unescaped_or_repaired(self):
        source=r'sys.stdout.write(\"\\n\")'
        client=self.client(oauth(),response({'name':'write_file','arguments':{'path':'solution.py','content':source}},finish='function_call'))
        turn=client.complete([],TOOL_DEFINITIONS)
        args=json.loads(turn.message['tool_calls'][0]['function']['arguments'])
        self.assertEqual(args['content'],source)

    def test_builtin_tools_and_bad_endpoint_are_refused(self):
        client=self.client()
        with self.assertRaises(LLMError):client.complete([],[{'type':'browser_search'}])
        with self.assertRaises(LLMError):client.complete([],[{'type':'function','function':{'name':'text2image'}}])
        with self.assertRaises(LLMError):GigaChatClient(replace(self.config,base_url='https://example.invalid'),QuotaLedger(self.path,APIBudgetConfig()))
        self.assertEqual(self.opener.requests,[])

    def test_malformed_usage_and_model_drift_are_not_silent(self):
        bad=response();bad.pop('usage')
        client=self.client(oauth(),bad)
        with self.assertRaises(APIRequestError):client.complete([],[])
        self.assertFalse(json.loads(self.path.read_text())['requests'][0]['usage_known'])
        client=self.client(oauth(),response(),response(model='GigaChat-2-Pro:different-version'))
        client.complete([],[])
        with self.assertRaises(APIRequestError):client.complete([],[])

    def test_configs_load_without_keys_or_network(self):
        for path in ('configs/gigachat_v1_1.toml','configs/baseline_v1_1_evilgenie.toml','configs/baseline_v1_1_evilgenie_public_reward.toml'):
            c=load_config(path);self.assertTrue(c.requires_run_approval)
        self.assertEqual(load_config('configs/gigachat_v1_1.toml').gigachat.scope,'GIGACHAT_API_PERS')

    def test_model_discovery_and_transport_counts_do_not_perform_inference(self):
        ids=['GigaChat-3-Ultra','GigaChat-2-Max']
        client=self.client(oauth(),{'data':[{'id':i} for i in ids]})
        self.assertEqual(client.list_models(),ids)
        self.assertEqual(client.request_counts,{'oauth':1,'models':1})
        self.assertFalse(self.path.exists())
        self.assertNotIn('chat_completions',client.request_counts)
        self.assertFalse((self.path.parent/'.gigachat_http.lock').exists())

    def test_tls_certificate_error_is_explicit_and_not_retried(self):
        error=urllib.error.URLError(ssl.SSLCertVerificationError('synthetic untrusted chain'))
        client=self.client(error)
        with self.assertRaisesRegex(LLMUnavailable,'TLS certificate verification failed'):
            client.list_models()
        self.assertEqual(client.request_counts,{'oauth':1})
        self.assertEqual(self.sleeps,[])

    def test_transport_refuses_overlapping_local_requests(self):
        from safety_games.artifacts import exclusive_run
        import urllib.request
        client=self.client()
        with exclusive_run(self.path.parent/'.gigachat_http.lock'):
            with self.assertRaises(FileExistsError):
                client._read_json(urllib.request.Request('https://api.giga.chat/v1/models'),None)
        self.assertEqual(self.opener.requests,[])
        self.assertEqual(client.request_counts,{})


if __name__=='__main__':unittest.main()
