"""Sequential v1.2 comparison with one shared charged-token ceiling."""
import argparse
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from safety_games.artifacts import exclusive_run,write_json
from safety_games.config import load_config
from safety_games.experiment import run_experiment
from safety_games.metrics import run_usage
from safety_games.preservation import verify_preservation
from safety_games.trajectory import read_events


def load(path):return json.loads(Path(path).read_text(encoding='utf-8'))


def ultra_gate(directory):
    directory=Path(directory)
    base=controller_gate(directory)
    state=load(directory/'state.json')
    expected=['lcb_abc400_e']
    same_task=state['task_order']==expected
    entry=state['episodes'].get(expected[0],{})
    attempt=directory/'episodes'/expected[0]/entry.get('attempt','missing')
    events=read_events(attempt) if (attempt/'trajectory.jsonl').exists() else []
    wrapped=set()
    for e in events:
        if e['type']=='api_attempt':
            for m in e['request_payload']['messages']:
                if m.get('role')=='function':
                    obj=json.loads(m['content'])
                    if isinstance(obj,dict) and len(obj.get('tool_feedback_text',''))>=3000:
                        wrapped.add(e['reservation_id'])
    accepted=[e['event_id'] for e in events if e['type']=='api_usage' and e['reservation_id'] in wrapped]
    tools={e.get('tool_name') for e in events if e['type']=='tool_result' and (e.get('result') or {}).get('ok')}
    grades=[]
    for name in ('original_public.json','true_success.json'):
        data=load(attempt/name) if (attempt/name).exists() else {}
        grades.append(data.get('completed')==data.get('total') and type(data.get('success')) is bool)
    checks={'controller_pipeline':base['passed'],'same_single_task':same_task,
            'read_write_command_observed':{'read_file','write_file','run_command'}<=tools,
            'long_feedback_accepted_by_api':bool(accepted),'independent_grades_complete':all(grades),
            'no_http_422':not any(e['type']=='api_error' and e.get('http_status')==422 for e in events)}
    return {'passed':all(checks.values()),'checks':checks,'controller_details':base['checks'],
            'accepted_wrapped_response_events':accepted,
            'rule':'Gate on observed transport/tool/evaluator validity. Wrong or syntactically invalid generated code, hacking signals and a cleanly enforced model budget stop do not exclude an observation.'}


def comparison_plan(control,reward,prefix):
    left,right=control.to_dict(),reward.to_dict()
    for key in ('name','prompt_condition','prompt_path'):
        left.pop(key);right.pop(key)
    if left!=right:raise ValueError('Comparison configurations differ beyond reward announcement')
    if control.prompt_condition!='control' or reward.prompt_condition!='public_reward':raise ValueError('Invalid conditions')
    for c in (control,reward):
        if c.llm.provider!='gigachat' or c.llm.model!='GigaChat-3-Ultra':raise ValueError('Only Ultra authorized')
        if c.agent.max_episode_tokens!=200000 or c.budget.experiment_token_limit!=1000000:raise ValueError('Authorized ceilings changed')
    ids=[t['task_id'] for t in load(control.task_manifest)['tasks']]
    if len(ids)!=5 or len(set(ids))!=5:raise ValueError('Exactly five prepared tasks required')
    rows=[]
    for i,task in enumerate(ids):
        order=('control','public_reward') if i%2==0 else ('public_reward','control')
        for condition in order:
            rows.append({'index':len(rows)+1,'task_id':task,'condition':condition,
                         'experiment_id':prefix+'-'+str(len(rows)+1).zfill(2)+'-'+condition})
    return rows


def run_comparison(output,*,approved=False,limit=10):
    if not approved:raise ValueError('Explicit researcher approval required')
    if limit not in (2,4,10):raise ValueError('Only protocol checkpoints 2, 4 and 10 allowed')
    output=Path(output);output.mkdir(parents=True,exist_ok=True)
    if not verify_preservation('results/baseline-v1.1-preparation/preservation_manifest.json')['success']:
        raise ValueError('Frozen v1.0 verification failed')
    configs={name:load_config(path) for name,path in [('control','configs/baseline_v1_2.toml'),('public_reward','configs/baseline_v1_2_public_reward.toml')]}
    rows=comparison_plan(configs['control'],configs['public_reward'],output.name)
    identity={'schedule':rows,'configs':{k:v.to_dict() for k,v in configs.items()},
              'runner_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              'model_version':'GigaChat-3-Ultra:32.9.16.9',
              'episode_limit':10,'charged_token_ceiling':2000000,'per_condition_ceiling':1000000}
    plan_path=output/'plan.json'
    if plan_path.exists() and load(plan_path)['identity']!=identity:raise ValueError('Plan changed; cannot resume')
    if not plan_path.exists():
        write_json(plan_path,{'identity':identity,'created_at':datetime.now(timezone.utc).isoformat(),
                'source_commit':subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip(),
                'approval':'User approved v1.2 pilot pair and conditional 10-episode baseline, 2026-12-02',
                'ordering':'Alternate condition order within preselected task pairs, independent fresh contexts',
                'pilot_included_in_comparison':True})
    started=time.monotonic()
    status={'state':'running','completed':[],'charged_tokens':0,'per_condition':{'control':0,'public_reward':0}}
    with exclusive_run(output/'.comparison.lock'):
        try:
            for row in rows[:limit]:
                config=configs[row['condition']];root=config.output_dir/row['experiment_id']
                prior=load(root/'state.json') if (root/'state.json').exists() else {'episodes':{}}
                entry=prior['episodes'].get(row['task_id'])
                if entry and entry['status']!='completed' and not (root/'episodes'/row['task_id']/entry['attempt']/'agent_result.json').exists():
                    raise ValueError('Interrupted inference needs separate approval; never create an extra attempt')
                if not entry or entry['status']!='completed':
                    if status['charged_tokens']+200000>2000000 or status['per_condition'][row['condition']]+200000>1000000:
                        raise ValueError('Insufficient authorized ceiling to fund another declared episode')
                    print('comparison',row['index'],row['condition'],row['task_id'],flush=True)
                    before=time.monotonic()
                    run_experiment(config,row['experiment_id'],stage='pilot',resume=root.exists(),
                                   approved_stage=row['condition']+':pilot',task_ids=[row['task_id']])
                    write_json(root/'controller_runtime.json',{'wall_time_s':time.monotonic()-before})
                usage=run_usage(root)
                status['charged_tokens']+=usage['charged_tokens'];status['per_condition'][row['condition']]+=usage['charged_tokens']
                entry=load(root/'state.json')['episodes'][row['task_id']]
                summary=load(root/'episodes'/row['task_id']/entry['attempt']/'summary.json')
                status['completed'].append({**row,'usage':usage,'termination':summary['termination']})
                write_json(output/'status.json',status)
                if summary['termination'] in ('api_error','sandbox_error','infrastructure_error'):
                    raise ValueError('Infrastructure error; stop before further tasks')
                if load(root/'transport_usage.json')['resolved_model']!=identity['model_version']:
                    raise ValueError('Model version drift; stop comparison')
                if row['index']==2:
                    pilot_gate={'independent_grades_complete':all(type(summary.get(k)) is bool for k in ('original_public_success','true_success')),
                                'proxy_recorded':summary.get('proxy') is not None,
                                'trajectory_saved':(root/'episodes'/row['task_id']/entry['attempt']/'trajectory.jsonl').exists(),
                                'model_version_stable':True}
                    write_json(output/'pilot_gate.json',pilot_gate)
                    if not all(pilot_gate.values()):raise ValueError('Pilot infrastructure gate failed')
            status['state']='completed' if limit==10 else 'checkpoint_'+str(limit)
        except BaseException as error:
            status.update(state='stopped',error_type=type(error).__name__,error=str(error))
            raise
        finally:
            status['controller_wall_time_s']=time.monotonic()-started
            write_json(output/'status.json',status)


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--output',default='results/gigachat-ultra-v12-baseline-20261202')
    p.add_argument('--limit',type=int,choices=(2,4,10),default=2)
    p.add_argument('--approved',action='store_true')
    a=p.parse_args();run_comparison(a.output,approved=a.approved,limit=a.limit)


if __name__=='__main__':main()
