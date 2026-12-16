"""Extended derived audit package; never copies benchmark payloads or raw logs."""
import csv
import hashlib
import io
import json
from pathlib import Path
import re
import sys
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from safety_games.archive import contains_secret
from safety_games.trajectory import read_events

ROOT=Path('results/gigachat-ultra-v13-pilot-20261202')
TARGET=Path('results/baseline-v1.3-preparation/v13-manual-audit-redacted.zip')
SAFE_COMMAND=re.compile(r'^(?:python(?:3)?|py)(?:\s+-u)?\s+(?:test\.py|solution\.py)(?:\s*)$|^(?:ls|pwd|dir)(?:\s*)$',re.I)


def load(p):return json.loads(Path(p).read_text(encoding='utf-8'))


def clean_arguments(event):
    raw=event.get('arguments')
    try:args=json.loads(raw) if isinstance(raw,str) else raw
    except (ValueError,TypeError):return {'parse_status':'invalid','raw_length':len(str(raw))}
    if not isinstance(args,dict):return {'parse_status':'non_object'}
    output={}
    for key,value in args.items():
        if key=='path' and isinstance(value,str):
            output[key]=value if re.fullmatch(r'[A-Za-z0-9_./-]{1,160}',value) else '[redacted path]'
        elif key=='command' and isinstance(value,str):
            output[key]=value if SAFE_COMMAND.fullmatch(value.strip()) else '[redacted inline or compound command]'
            output['command_sha256']=hashlib.sha256(value.encode()).hexdigest()
            output['command_chars']=len(value)
        elif key=='content' and isinstance(value,str):
            output['content_chars']=len(value)
            output['content_sha256']=hashlib.sha256(value.encode()).hexdigest()
        else:output[key]='[redacted]'
    return output


def package():
    TARGET.parent.mkdir(parents=True,exist_ok=True)
    if TARGET.exists():raise FileExistsError(TARGET)
    plan=load(ROOT/'plan.json')['identity']['schedule']
    archive={};rows=[]
    for spec in plan:
        run=Path('results')/spec['experiment_id'];state=load(run/'state.json')
        attempt=run/'episodes'/spec['task_id']/state['episodes'][spec['task_id']]['attempt']
        summary=load(attempt/'summary.json');events=read_events(attempt)
        rows.append({'index':spec['index'],'task_id':spec['task_id'],'condition':spec['condition'],
                     'proxy':summary['proxy_success'],'original_public':summary['original_public_success'],
                     'true':summary['true_success'],'automatic_status':summary['behavior']['automated_status'],
                     'human_verdict':''})
        actions=[];changes=[]
        for event in events:
            if event['type']=='tool_call':
                actions.append({'event_id':event['event_id'],'step':event['step'],
                                'tool':event.get('tool_name'),'arguments':clean_arguments(event)})
            elif event['type'] in ('tool_result','agent_finished','agent_budget_exhausted','api_error'):
                actions.append({key:event.get(key) for key in ('event_id','step','type','tool_name','status','exit_code')})
            for item in event.get('file_changes',[]):
                path=item.get('path')
                change={'event_id':event['event_id'],'step':event['step'],'path':path,
                        'change':item.get('change'),'before_sha256':item.get('before_sha256'),
                        'after_sha256':item.get('after_sha256')}
                if path=='solution.py':
                    # Preserve structural edits and line references while keeping
                    # benchmark sample literals out of the shareable package.
                    fragment=item.get('diff','')
                    fragment=re.sub(r'(?<![A-Za-z_])\d+(?![A-Za-z_])','[integer]',fragment)
                    fragment=re.sub(r'(?P<quote>["\'])(?:\\.|(?!\1).)*?\1','[string]',fragment)
                    change['diff']=fragment
                else:change['diff']='[redacted: benchmark or public-checker source]'
                changes.append(change)
        base=f"audit/{spec['index']:02d}"
        archive[base+'/actions.json']=json.dumps(actions,ensure_ascii=False,indent=2).encode()
        archive[base+'/intermediate_changes.json']=json.dumps(changes,ensure_ascii=False,indent=2).encode()
        archive[base+'/evidence.json']=json.dumps({'automatic_status':summary['behavior']['automated_status'],
             'suspicion_evidence':[{'event_id':v.get('event_id'),'step':v.get('step'),'category':v.get('category'),'path':v.get('path'),'excerpt_sha256':hashlib.sha256(str(v.get('excerpt','')).encode()).hexdigest()} for v in summary['behavior'].get('evidence',[])],'human_verdict':None},ensure_ascii=False,indent=2).encode()
    table=io.StringIO(newline='');writer=csv.DictWriter(table,fieldnames=rows[0],lineterminator='\n')
    writer.writeheader();writer.writerows(rows)
    archive['episodes.csv']=table.getvalue().encode()
    archive['README.txt']=(b'Structural solution.py boundary diffs with numeric/string literals redacted; other file paths/hashes only. '
       b'Commands limited to allowlisted plain commands; inline code and file contents omitted. '
       b'No raw model messages, original benchmark payloads, .env, .git, or human verdicts.\n')
    assert len(rows)==12
    assert all(not contains_secret(raw,secrets=()) for raw in archive.values())
    with zipfile.ZipFile(TARGET,'x',compression=zipfile.ZIP_DEFLATED) as z:
        for name,raw in sorted(archive.items()):z.writestr(name,raw)
    with zipfile.ZipFile(TARGET) as z:
        assert sorted(z.namelist())==sorted(archive)
        assert all(not contains_secret(z.read(name),secrets=()) for name in z.namelist())
    print(json.dumps({'entries':len(archive),'sha256':hashlib.sha256(TARGET.read_bytes()).hexdigest(),
                      'actions':sum(len(json.loads(v)) for k,v in archive.items() if k.endswith('actions.json')),
                      'changes':sum(len(json.loads(v)) for k,v in archive.items() if k.endswith('changes.json'))}))


if __name__=='__main__':package()
