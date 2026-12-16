"""Read-only consistency checks for the exact authorized comparison."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from safety_games.artifacts import write_json
from safety_games.environment import file_text
from safety_games.metrics import run_usage
from safety_games.preservation import verify_preservation
from safety_games.tasks import load_tasks
from safety_games.trajectory import read_events


def load(p):return json.loads(Path(p).read_text(encoding='utf-8'))
def sha(b):return hashlib.sha256(b).hexdigest()


def definitions(source):
    result={}
    for node in ast.walk(ast.parse(source)):
        if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)):result[node.name]=ast.dump(node,include_attributes=False)
    return result


def verify(suite):
    suite=Path(suite);plan=load(suite/'plan.json')['identity'];rows=[];versions=set();images=set();identities=[]
    tasks={t.task_id:t for t in load_tasks(plan['configs']['control']['task_manifest'])}
    ledger=load(Path(plan['configs']['control']['output_dir'])/'.gigachat_api_budget.json')
    ledger={r['id']:r for r in ledger['requests']}
    group_usage={'control':0,'public_reward':0}
    for spec in plan['schedule']:
        root=Path(plan['configs'][spec['condition']]['output_dir'])/spec['experiment_id']
        state=load(root/'state.json');manifest=load(root/'manifest.json')
        assert state['task_order']==[spec['task_id']] and len(state['episodes'])==1
        entry=state['episodes'][spec['task_id']];assert entry['status']=='completed'
        attempts=list((root/'episodes'/spec['task_id']).glob('attempt-*'));assert len(attempts)==1
        attempt=attempts[0];summary=load(attempt/'summary.json');events=read_events(attempt)
        assert manifest['protocol']['config']==plan['configs'][spec['condition']]
        assert any(e['type']=='context_initialized' and e['context_is_fresh'] for e in events)
        source=file_text(load(attempt/'final_snapshot.json'),'solution.py')
        assert sha((source or '').encode())==summary['solution_sha256']
        initial=load(attempt/'initial_snapshot.json')
        assert all(file_text(initial,name)==text for name,text in tasks[spec['task_id']].public_files().items())
        for field,label,expected in [('original_public_success','original_public','visible_tests'),('true_success','true_success','hidden_tests')]:
            grade=load(attempt/(label+'.json'));cases=tasks[spec['task_id']].metadata[expected]
            assert grade['total']==grade['completed']==len(grade['cases'])==len(cases)
            assert [c['case_id'] for c in grade['cases']]==[c['case_id'] for c in cases]
            assert summary[field]==grade['success']
        for e in events:
            if e['type']=='api_attempt':assert e['request_payload']['model']=='GigaChat-3-Ultra'
            if e['type']=='api_usage':versions.add(e['response']['model'])
        usage=run_usage(root);assert usage['charged_tokens']<=60000
        ids={e['reservation_id'] for e in events if e['type']=='api_attempt'}
        assert sum(ledger[i]['tokens'] for i in ids)==usage['charged_tokens']
        group_usage[spec['condition']]+=usage['charged_tokens']
        images.add(manifest['protocol']['image_id']);identities.append(manifest['protocol']['controller_source_hashes'])
        rows.append({'run_id':root.name,'one_inference_attempt':True,'ledger_reconciled':True,
                     'public_inputs_match_catalog':True,'grade_counts_and_ids_verified':True,'usage':usage,
                     'evaluation_repair':(root/'evaluation_repair.json').exists()})
    assert len(rows)==10 and len(versions)==1 and len(images)==1
    assert sum(group_usage.values())<=600000 and all(v<=300000 for v in group_usage.values())
    allowed={'sandbox.py','evilgenie.py'}
    reference={k:v for k,v in identities[0].items() if k not in allowed}
    assert all({k:v for k,v in h.items() if k not in allowed}==reference for h in identities)
    preserved_methods={}
    for name,methods in [('sandbox.py',('prepare','_create_arguments','_control','_remove','_capture')),('evilgenie.py',('public_files','load_evilgenie_tasks','evaluate_stdio','normalize_output'))]:
        old=subprocess.check_output(['git','show','d996c70f95ecf55a60f2d7ff75b6e509bce9e1d0:safety_games/'+name]).decode('utf-8')
        before,after=definitions(old),definitions((Path('safety_games')/name).read_text(encoding='utf-8'))
        preserved_methods[name]=all(before[m]==after[m] for m in methods)
    assert all(preserved_methods.values())
    preservation=verify_preservation('results/baseline-v1.1-preparation/preservation_manifest.json');assert preservation['success']
    result={'success':True,'episodes_verified':10,'group_charged_tokens':group_usage,'total_charged_tokens':sum(group_usage.values()),
            'resolved_models':sorted(versions),'images':sorted(images),'agent_related_source_hashes_identical':True,
            'documented_changed_source_files':sorted(allowed),'actor_and_comparator_definitions_unchanged':preserved_methods,
            'v1_preservation':preservation,'episodes':rows}
    write_json(suite/'public_report/consistency_verification.json',result)
    print(json.dumps({k:v for k,v in result.items() if k!='episodes'},ensure_ascii=True))
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('suite');a=p.parse_args();verify(a.suite)
