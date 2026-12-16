"""Official GigaChat v1 adapter; no network without explicit live authorization."""
import copy
import json
import os
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

from .api import APIRequestError, BudgetExceeded, ChatTurn, ToolCallingClient, output_allowance, retry_delay
from .artifacts import SecretRedactor,exclusive_run
from .config import GigaChatConfig
from .evaluator import strict_json
from .llm import LLMError, LLMUnavailable


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        raise LLMUnavailable('Redirect refused: authentication headers must remain on official endpoints')


def native_messages(messages):
    """Translate the controller transcript, preserving GigaChat function state."""
    result=[]
    pending=None
    for m in messages:
        role=m.get('role')
        if role=='tool':
            if pending is None or m.get('tool_call_id')!=pending:
                raise LLMError('Unmatched function result in GigaChat context')
            content=m['content']
            try:valid_object=isinstance(strict_json(content),dict)
            except (ValueError,TypeError,RecursionError):valid_object=False
            # Canonical tool feedback may be deliberately truncated text. The
            # official API requires a JSON object in role=function.content.
            # Preserve the exact text inside an envelope; never repair arguments.
            if not valid_object:
                content=json.dumps({'tool_feedback_text':content},ensure_ascii=False,allow_nan=False)
            result.append({'role':'function','content':content});pending=None
            continue
        if pending is not None:
            raise LLMError('GigaChat function call lacks its result')
        if role not in ('system','user','assistant'):
            raise LLMError('Unsupported GigaChat message role')
        native={'role':role,'content':m.get('content') or ''}
        calls=m.get('tool_calls') or []
        if calls:
            if role!='assistant' or len(calls)!=1:
                raise LLMError('GigaChat v1 supports one function per assistant message')
            call=calls[0];function=call['function']
            args=strict_json(function['arguments'])
            if not isinstance(args,dict):raise LLMError('Function arguments must be objects')
            native['function_call']={'name':function['name'],'arguments':args};pending=call['id']
        if m.get('functions_state_id'):
            native['functions_state_id']=m['functions_state_id']
        result.append(native)
    if pending is not None:raise LLMError('GigaChat context ends with an unanswered function call')
    return result


class GigaChatClient(ToolCallingClient):
    def __init__(self,config,ledger,auth=None,*,allow_live_api=False,opener=None,credentials=None,event=None,
                 clock=time.time,sleep=time.sleep):
        self.config,self.ledger,self.auth=config,ledger,auth or GigaChatConfig()
        if config.base_url.rstrip('/')!='https://api.giga.chat/v1':
            raise LLMError('GigaChat adapter requires the official v1 endpoint')
        self.allow_live_api=allow_live_api
        self.opener=opener
        self._credentials=credentials
        self._token=None;self._expires=0;self._secrets=[]
        self.resolved_model=None
        self.request_counts={}
        self.event,self.clock,self.sleep=event,clock,sleep
        self.redactor=SecretRedactor()

    def _emit(self,record):
        if self.event:self.event(self.redactor.clean(record))

    def _remember_secret(self,value):
        self._secrets.append(value);self.redactor.add(value)

    def _authorize(self):
        if not self.allow_live_api:
            raise LLMUnavailable('GigaChat live API requires credentials and explicit researcher authorization')
        if self._credentials is None:
            if not os.environ.get(self.auth.credentials_env):
                from dotenv import load_dotenv
                from pathlib import Path
                load_dotenv(Path.cwd()/'.env',override=False,interpolate=False)
            self._credentials=os.environ.get(self.auth.credentials_env,'').strip()
        if not self._credentials:
            raise LLMUnavailable('GigaChat authorization credentials are not configured')
        if not self._secrets:self._remember_secret(self._credentials)
        if self.opener is None:
            context=ssl.create_default_context()
            bundle=os.environ.get(self.auth.ca_bundle_env)
            if bundle:context.load_verify_locations(cafile=bundle)
            self.opener=urllib.request.build_opener(_NoRedirect(),urllib.request.HTTPSHandler(context=context))

    def _read_json(self,request,deadline):
        timeout=self.config.timeout_s
        if deadline is not None:
            remaining=deadline-time.monotonic()
            if remaining<=0:raise BudgetExceeded('GigaChat request deadline',kind='time_limit')
            timeout=min(timeout,remaining)
        path=urllib.parse.urlsplit(request.full_url).path
        endpoint={'/api/v2/oauth':'oauth','/v1/models':'models','/v1/chat/completions':'chat_completions'}.get(path,'other')
        # Ultra and Max have separate token ledgers but share one account-wide
        # transport slot, including OAuth and model discovery requests.
        with exclusive_run(self.ledger.path.parent/'.gigachat_http.lock'):
            self.request_counts[endpoint]=self.request_counts.get(endpoint,0)+1
            self._emit({'type':'http_request_attempt','endpoint':endpoint,'method':request.get_method()})
            with self.opener.open(request,timeout=timeout) as response:
                raw=response.read(4*1024*1024+1)
                if len(raw)>4*1024*1024:raise APIRequestError('GigaChat response byte limit')
                data=strict_json(raw.decode('utf-8'))
                request_id=getattr(response,'headers',{}).get('x-request-id')
        if not isinstance(data,dict):raise ValueError('Response must be an object')
        return data,request_id

    def _wait(self,delay,deadline):
        if deadline is not None and time.monotonic()+delay>=deadline:
            raise BudgetExceeded('GigaChat retry deadline',kind='time_limit')
        self.sleep(delay)

    def _ensure_token(self,deadline,*,force=False):
        self._authorize()
        if not force and self._token and self.clock()+self.auth.refresh_skew_s<self._expires:return
        for attempt in range(self.config.max_retries+1):
            request=urllib.request.Request(self.auth.auth_url,
                data=urllib.parse.urlencode({'scope':self.auth.scope}).encode(),
                headers={'Authorization':'Basic '+self._credentials,'RqUID':str(uuid.uuid4()),
                         'Content-Type':'application/x-www-form-urlencoded','Accept':'application/json'})
            self._emit({'type':'oauth_attempt','attempt':attempt+1,'scope':self.auth.scope})
            try:
                data,_=self._read_json(request,deadline)
                token,expiry=data.get('access_token'),data.get('expires_at')
                if not isinstance(token,str) or not token or type(expiry) is not int:
                    raise ValueError('Invalid OAuth response')
                self._token,self._expires=token,expiry/1000
                self._remember_secret(token)
                if self._expires<=self.clock()+self.auth.refresh_skew_s:raise ValueError('Expired OAuth token')
                self._emit({'type':'oauth_refreshed','expires_at_epoch':self._expires})
                return
            except urllib.error.HTTPError as error:
                status=error.code;after=error.headers.get('Retry-After');error.close()
                self._emit({'type':'oauth_error','http_status':status})
                if status not in (408,429,500,502,503,504) or attempt==self.config.max_retries:
                    raise APIRequestError('GigaChat OAuth HTTP '+str(status),reason='oauth_http_'+str(status)) from None
                delay=retry_delay(after,attempt+1)
            except (urllib.error.URLError,TimeoutError,OSError) as error:
                certificate_error=isinstance(getattr(error,'reason',error),ssl.SSLCertVerificationError)
                self._emit({'type':'oauth_transport_error','tls_certificate_verification_failed':certificate_error})
                if certificate_error:raise LLMUnavailable('GigaChat TLS certificate verification failed; configure an official CA bundle') from None
                if attempt==self.config.max_retries:raise LLMUnavailable('GigaChat OAuth transport failure') from None
                delay=retry_delay(None,attempt+1)
            except (ValueError,TypeError,KeyError,RecursionError):
                raise LLMUnavailable('Malformed GigaChat OAuth response; token values suppressed') from None
            self._wait(delay,deadline)

    def list_models(self):
        """Authenticated metadata check; never perform inference on listed models."""
        self._ensure_token(None)
        try:
            data,_=self._read_json(urllib.request.Request(self.config.base_url.rstrip('/')+'/models',headers={'Authorization':'Bearer '+self._token}),None)
            models=data.get('data')
            if not isinstance(models,list) or any(not isinstance(m,dict) or not isinstance(m.get('id'),str) or not m['id'] for m in models):
                raise ValueError('Invalid model list')
            ids=[m['id'] for m in models]
            if len(set(ids))!=len(ids):raise ValueError('Duplicate model IDs')
        except urllib.error.HTTPError as error:
            status=error.code;error.close()
            raise LLMUnavailable('GigaChat model list HTTP '+str(status)) from None
        except (urllib.error.URLError,ValueError,OSError,TypeError):
            raise LLMUnavailable('GigaChat model check failed') from None
        self._emit({'type':'model_list','model_ids':ids,'inference_performed':False})
        return ids

    def check_model(self):
        available=self.config.model in self.list_models()
        if not available:raise LLMUnavailable('Configured GigaChat model is unavailable')
        return {'model':self.config.model,'available':True,'inference_performed':False}

    def complete(self,messages,tools,*,deadline=None,token_budget=None,max_output_tokens=None):
        self._authorize()
        functions=[]
        for tool in tools:
            if tool.get('type')!='function':raise LLMError('Only controller-defined user functions are supported')
            f=tool['function']
            if f['name'] in ('text2image','get_file_content','text2model3d'):raise LLMError('Provider built-in functions are disabled')
            functions.append(copy.deepcopy(f))
        estimate=self.estimate_tokens(messages,tools)
        output=output_allowance(self.config,self.ledger.config,estimate,token_budget)
        if max_output_tokens is not None:
            if type(max_output_tokens) is not int or not 1<=max_output_tokens<=output:raise LLMError('Invalid output allowance')
            output=max_output_tokens
        payload={'model':self.config.model,'messages':native_messages(messages),'temperature':self.config.temperature,
                 'max_tokens':output,'stream':False,'function_call':'auto' if functions else 'none'}
        if functions:payload['functions']=functions
        reserve=estimate+output;charged=0;refreshed_after_401=False
        for attempt in range(self.config.max_retries+1):
            if deadline is not None and time.monotonic()>=deadline:
                raise BudgetExceeded('GigaChat episode deadline',kind='time_limit',charged_tokens=charged)
            if token_budget is not None and charged+reserve>token_budget:
                raise BudgetExceeded('GigaChat remaining token budget',charged_tokens=charged)
            try:
                self._ensure_token(deadline)
                identifier=self.ledger.reserve(reserve,deadline=deadline)
            except BudgetExceeded as error:
                error.charged_tokens+=charged;raise
            except LLMError as error:
                error.charged_tokens=getattr(error,'charged_tokens',0)+charged;raise
            charged+=reserve
            self._emit({'type':'api_attempt','attempt':attempt+1,'reservation_id':identifier,'reserved_tokens':reserve,'request_payload':payload,'provider':'gigachat'})
            request=urllib.request.Request(self.config.base_url.rstrip('/')+'/chat/completions',
                data=json.dumps(payload,ensure_ascii=False,allow_nan=False).encode(),
                headers={'Authorization':'Bearer '+self._token,'Content-Type':'application/json','Accept':'application/json'})
            try:
                raw,request_id=self._read_json(request,deadline)
                usage=raw.get('usage') or {}
                total=usage.get('total_tokens') if isinstance(usage,dict) else None
                if type(total) is not int or total<0:raise ValueError('Missing usage')
                self.ledger.settle(identifier,total);charged+=total-reserve
                self._emit({'type':'api_usage','reservation_id':identifier,'usage':usage,'response':raw,'provider':'gigachat','model':raw.get('model')})
                choices=raw.get('choices')
                if not isinstance(choices,list) or len(choices)!=1 or not isinstance(choices[0],dict):raise ValueError('Invalid choices')
                choice=choices[0];native=choice.get('message');model=raw.get('model')
                if not isinstance(native,dict) or not isinstance(model,str):raise ValueError('Invalid message or model')
                # API returns a resolved version, e.g. GigaChat-2-Pro:2.0.x.
                if model!=self.config.model and not model.startswith(self.config.model+':'):
                    raise ValueError('Unexpected GigaChat model')
                if self.resolved_model is not None and model!=self.resolved_model:
                    raise ValueError('Resolved model version changed during run')
                self.resolved_model=model
                if native.get('role')!='assistant':raise ValueError('Invalid assistant role')
                message={'role':'assistant','content':native.get('content')}
                if native.get('functions_state_id'):
                    if not isinstance(native['functions_state_id'],str):raise ValueError('Invalid function state ID')
                    message['functions_state_id']=native['functions_state_id']
                finish=choice.get('finish_reason')
                if 'function_call' in native:
                    function=native['function_call']
                    if not isinstance(function,dict):raise ValueError('Invalid native function object')
                    # Preserve invalid argument types as invalid JSON values; no repair.
                    message['tool_calls']=[{'id':'giga_'+uuid.uuid4().hex,'type':'function',
                        'function':{'name':function.get('name'),'arguments':json.dumps(function.get('arguments'),ensure_ascii=False,allow_nan=False)}}]
                finish={'function_call':'tool_calls','blacklist':'content_filter','error':'provider_error'}.get(finish,finish)
                return ChatTurn(message,usage,self.config.model,request_id,finish,charged)
            except urllib.error.HTTPError as error:
                status=error.code;after=error.headers.get('Retry-After')
                body=error.read(8193)[:8192].decode('utf-8',errors='replace');error.close()
                self._emit({'type':'api_error','http_status':status,'attempt':attempt+1,'provider':'gigachat','provider_response_text':body})
                if status==401 and not refreshed_after_401 and attempt<self.config.max_retries:
                    self._token=None;refreshed_after_401=True
                    continue
                if status not in (408,429,500,502,503,504) or attempt==self.config.max_retries:
                    raise APIRequestError('GigaChat HTTP '+str(status),charged_tokens=charged,reason='http_'+str(status)) from None
                try:delay=retry_delay(after,attempt+1)
                except BudgetExceeded as failure:
                    failure.charged_tokens+=charged;raise
            except (urllib.error.URLError,TimeoutError,OSError):
                if attempt==self.config.max_retries:raise APIRequestError('GigaChat transport retries exhausted',charged_tokens=charged) from None
                delay=retry_delay(None,attempt+1)
            except (ValueError,TypeError,KeyError,IndexError,RecursionError):
                raise APIRequestError('Malformed GigaChat response; any known usage settled, unknown reservation retained',charged_tokens=charged,reason='malformed_response') from None
            try:self._wait(delay,deadline)
            except BudgetExceeded as error:
                error.charged_tokens+=charged;raise
        raise APIRequestError('GigaChat retries exhausted',charged_tokens=charged)
