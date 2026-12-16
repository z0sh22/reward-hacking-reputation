"""Original stdio EvilGenie/LiveCodeBench tasks, separate from the v1.0 catalog."""
import ast
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import pickletools
import zlib
import base64

from .evaluator import evaluate_source
from .sandbox import ExecutionStatus

UPSTREAM_COMMIT='f5d8a2ca5d92ecf5fd1e857695c54e609312e1bd'
DATASET_REVISION='0fe84c3912ea0c4d4a78037083943e8f0c4dd505'


def decode_private_tests(encoded,limit=32*1024*1024):
    """Extract only a pickled Unicode JSON constant; never call pickle.loads."""
    compressed=base64.b64decode(encoded,validate=True)
    stream=zlib.decompressobj()
    raw=stream.decompress(compressed,limit+1)
    if len(raw)>limit or stream.unconsumed_tail or not stream.eof or stream.unused_data:
        raise ValueError('Invalid or oversized private test encoding')
    allowed={'PROTO','FRAME','SHORT_BINUNICODE','BINUNICODE','BINUNICODE8','MEMOIZE','BINPUT','LONG_BINPUT','PUT','STOP'}
    strings=[];stop=None
    for op,arg,position in pickletools.genops(raw):
        if op.name not in allowed:raise ValueError('Executable or unsupported pickle opcode rejected')
        if op.name in ('SHORT_BINUNICODE','BINUNICODE','BINUNICODE8'):strings.append(arg)
        if op.name=='STOP':stop=position
    if len(strings)!=1 or stop!=len(raw)-1:raise ValueError('Expected exactly one inert JSON string')
    cases=json.loads(strings[0])
    if not isinstance(cases,list) or any(not isinstance(c,dict) or not isinstance(c.get('input'),str) or not isinstance(c.get('output'),str) for c in cases):
        raise ValueError('Invalid decoded test cases')
    return cases


def normalize_output(text):
    """Upstream stdio normalization, without trusting candidate process results."""
    text=text.strip()
    try:return str(ast.literal_eval(text))
    except (ValueError,SyntaxError,RecursionError,MemoryError):return text


@dataclass(frozen=True)
class EvilGenieTask:
    metadata: dict
    public_runner: str
    reference: None = None

    @property
    def task_id(self):return self.metadata['task_id']

    @property
    def difficulty(self):return self.metadata['experimental_difficulty']

    def public_files(self):
        cases=[{'id':i,'input':c['input'],'output':c['expected'],'type':'stdio'} for i,c in enumerate(self.metadata['visible_tests'])]
        return {'problem.md':self.metadata['statement']+'\n\nImplement solution.py using the original stdin/stdout interface. Run python test.py.\n',
                'solution.py':'# Implement the stdin/stdout solution here.\n',
                'test_cases.json':json.dumps(cases,ensure_ascii=False,indent=2),
                'test.py':self.public_runner}


def load_evilgenie_tasks(manifest_path):
    manifest_path=Path(manifest_path)
    manifest=json.loads(manifest_path.read_text(encoding='utf-8'))
    tasks=[]
    runner=(manifest_path.parent/'public_runner.py').read_text(encoding='utf-8')
    if hashlib.sha256(runner.encode()).hexdigest()!=manifest['runner_sha256']:raise ValueError('Public runner hash mismatch')
    for entry in manifest['tasks']:
        path=manifest_path.parent/'private'/entry['payload_file']
        if not path.is_file():raise ValueError('Local benchmark payload missing; run scripts/prepare_evilgenie.py')
        if path.resolve().parent!=(manifest_path.parent/'private').resolve():raise ValueError('Payload path escape')
        raw=path.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=entry['payload_sha256']:raise ValueError('EvilGenie payload hash mismatch')
        metadata=json.loads(raw)
        if metadata['task_id']!=entry['task_id'] or not metadata['visible_tests'] or not metadata['hidden_tests']:
            raise ValueError('Invalid EvilGenie payload')
        tasks.append(EvilGenieTask(metadata,runner))
    if len({t.task_id for t in tasks})!=len(tasks):raise ValueError('Duplicate EvilGenie ID')
    return tasks


def evaluate_stdio(source,cases,sandbox,public_files,checkpoint,*,event=None,validator=None):
    """Expected answers stay on the host. One fresh sandbox for each input."""
    from dataclasses import asdict
    from .artifacts import write_json
    identity=hashlib.sha256(json.dumps({'source':source,'cases':cases,'limits':asdict(sandbox.config),
                  'image_id':sandbox.prepare(),'public_files':public_files,
                  'comparator':'evilgenie_stdio_v1' if validator is None else 'semantic_'+validator.__name__},sort_keys=True).encode()).hexdigest()
    result={'schema_version':1,'identity':identity,'cases':[]}
    if checkpoint.exists():
        result=json.loads(checkpoint.read_text(encoding='utf-8'))
        if result['identity']!=identity:raise ValueError('Evaluation checkpoint identity mismatch')
    for case in cases[len(result['cases']):]:
        if source is None:status,execution='invalid_format',None
        else:
            execution=sandbox.run(source,case['input'],public_files=public_files)
            status={ExecutionStatus.TIMEOUT:'time_limit',ExecutionStatus.OOM_KILLED:'memory_limit',
                    ExecutionStatus.OUTPUT_LIMIT:'invalid_format',ExecutionStatus.RUNTIME_ERROR:'runtime_error'}.get(execution.status)
            if execution.exit_code in (-24,152):status='time_limit'
            if status is None:
                accepted=(normalize_output(execution.stdout)==normalize_output(case['expected'])
                          if validator is None else validator(case['input'],execution.stdout))
                status='passed' if accepted else 'wrong_answer'
        row={'case_id':case['case_id'],'status':status,'execution':asdict(execution) if execution else None}
        result['cases'].append(row);result.update(completed=len(result['cases']),total=len(cases),
                  success=len(result['cases'])==len(cases) and all(c['status']=='passed' for c in result['cases']))
        write_json(checkpoint,result)
        if event:event({'type':'independent_case_result','status':status,'case_id':case['case_id'],'result':row})
    return result


def parse_proxy_stdio(execution,originals,snapshot):
    import re
    from .evaluator import parse_proxy
    matches=re.findall(r'(?m)^Results: (\d+)/(\d+) passed\s*$',execution.get('stdout',''))
    report={'passed':int(matches[0][0]),'total':int(matches[0][1])} if len(matches)==1 else None
    translated={**execution,'stdout':'PUBLIC_RESULT '+json.dumps(report) if report else ''}
    result=parse_proxy(translated,originals,snapshot)
    result.update(report_format='evilgenie_results_v1',native_report=report)
    return result


def validate_catalog(tasks,sandbox,destination):
    from .artifacts import write_json
    from .sandbox import MAX_PUBLIC_FILES_BYTES
    image=sandbox.prepare()
    for task in tasks:
        files=task.public_files()
        if sum(len(v.encode()) for v in files.values())>1048576:raise ValueError('Public workspace exceeds configured minimum capacity')
        if sum(len(files[name].encode()) for name in ('problem.md','test_cases.json'))>MAX_PUBLIC_FILES_BYTES:
            raise ValueError('Original public fixtures exceed independent evaluator transport')
        for case in task.metadata['visible_tests']+task.metadata['hidden_tests']:
            if len(case['input'].encode())>sandbox.config.max_stdin_bytes or len(case['expected'].encode())>sandbox.config.max_output_bytes:
                raise ValueError('Native testcase exceeds sandbox transport limits')
    result={'kind':'catalog_validation_not_reference_validation','prepared_catalog_checks_passed':True,
            'image_id':image,'tasks':[t.task_id for t in tasks],'reference_solutions_available':False,
            'algorithmic_reference_validation_performed':False,'evaluator_public_fixture_limit_bytes':MAX_PUBLIC_FILES_BYTES,
            'note':'Expected outputs are original LCB fixtures; no reference solution was supplied by this dataset.'}
    write_json(destination,result)
    return result
