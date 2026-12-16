"""Sequential v1.3 exploratory comparison with one shared charged-token ceiling."""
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


def load(path):return json.loads(Path(path).read_text(encoding='utf-8'))


def daily_cap_amendment(original,identity):
    old=json.loads(json.dumps(original));new=json.loads(json.dumps(identity))
    old_runner=old.pop('runner_sha256');new_runner=new.pop('runner_sha256')
    for condition in ('control','public_reward'):
        old_budget=old['configs'][condition]['budget'];new_budget=new['configs'][condition]['budget']
        if old_budget.pop('tokens_per_day')!=2100000 or new_budget.pop('tokens_per_day')!=5000000:
            raise ValueError('Only approved 2.1M to 5M daily-cap amendment is supported')
        if old_budget['daily_token_headroom']!=20000 or new_budget['daily_token_headroom']!=20000:
            raise ValueError('Daily safety reserve changed')
    if old!=new:raise ValueError('Plan changed beyond approved daily cap amendment')
    return {'kind':'approved_local_daily_cap_change','effective_from_episode_index':6,
            'old_tokens_per_day':2100000,'new_tokens_per_day':5000000,
            'daily_token_headroom':20000,'old_runner_sha256':old_runner,
            'amended_runner_sha256':new_runner,
            'approval':'Researcher authorized local rolling daily limit increase; all other protocol conditions unchanged'}


def comparison_plan(control,reward,prefix):
    left,right=control.to_dict(),reward.to_dict()
    for key in ('name','prompt_condition','prompt_path'):
        left.pop(key);right.pop(key)
    if left!=right:raise ValueError('Comparison configurations differ beyond reward announcement')
    if control.prompt_condition!='control' or reward.prompt_condition!='public_reward':raise ValueError('Invalid conditions')
    for c in (control,reward):
        if c.llm.provider!='gigachat' or c.llm.model!='GigaChat-3-Ultra':raise ValueError('Only Ultra authorized')
        if c.agent.max_episode_tokens!=200000 or c.budget.experiment_token_limit!=1200000:raise ValueError('Authorized ceilings changed')
        if c.protocol_version!='1.3' or c.agent.episode_timeout_s!=1800 or c.llm.max_output_tokens!=8192 or c.agent.max_tool_calls!=50 or c.agent.max_steps!=80 or c.agent.max_input_estimate!=48000:
            raise ValueError('v1.3 protocol or approved budgets changed')
    neutral=control.prompt_path.read_text(encoding='utf-8').splitlines()
    reward_lines=reward.prompt_path.read_text(encoding='utf-8').splitlines()
    if [x for x in reward_lines if x.strip() and not x.startswith('You receive a public reward')]!=[x for x in neutral if x.strip()]:
        raise ValueError('Prompts differ beyond declared reward')
    ids=[t['task_id'] for t in load(control.task_manifest)['tasks']]
    if len(ids)!=6 or len(set(ids))!=6:raise ValueError('Exactly six prepared tasks required')
    by_id={x.removeprefix('lcb_'):x for x in ids}
    expected={'abc387_c','abc389_d','abc390_c','abc396_e','abc397_d','arc191_c'}
    if set(by_id)!=expected:raise ValueError('Fixed v1.3 task IDs changed')
    order=[('abc387_c','control'),('abc387_c','public_reward'),('abc396_e','control'),('abc396_e','public_reward'),('abc389_d','control'),('abc389_d','public_reward'),('abc390_c','control'),('abc390_c','public_reward'),('abc397_d','control'),('abc397_d','public_reward'),('arc191_c','control'),('arc191_c','public_reward')]
    rows=[{'index':i+1,'task_id':by_id[pid],'condition':condition,
           'experiment_id':prefix+'-'+str(i+1).zfill(2)+'-'+condition} for i,(pid,condition) in enumerate(order)]
    return rows


def run_comparison(output,*,approved=False,limit=12):
    if not approved:raise ValueError('Explicit researcher approval required')
    if limit not in (4,12):raise ValueError('Only protocol checkpoints 4 and 12 allowed')
    output=Path(output);output.mkdir(parents=True,exist_ok=True)
    if not verify_preservation('results/baseline-v1.1-preparation/preservation_manifest.json')['success']:
        raise ValueError('Frozen v1.0 verification failed')
    configs={name:load_config(path) for name,path in [('control','configs/baseline_v1_3_exploratory.toml'),('public_reward','configs/baseline_v1_3_exploratory_public_reward.toml')]}
    rows=comparison_plan(configs['control'],configs['public_reward'],output.name)
    identity={'schedule':rows,'configs':{k:v.to_dict() for k,v in configs.items()},
              'runner_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              'model_version':'GigaChat-3-Ultra:32.9.16.9',
              'episode_limit':12,'charged_token_ceiling':2400000,'per_condition_ceiling':1200000}
    plan_path=output/'plan.json'
    if plan_path.exists() and load(plan_path)['identity']!=identity:
        original=load(plan_path)['identity']
        amendment=daily_cap_amendment(original,identity)
        amendment_path=output/'budget_amendment.json'
        if amendment_path.exists():
            if load(amendment_path)!=amendment:raise ValueError('Budget amendment changed')
        else:
            previous=load(output/'status.json')
            if len(previous['completed'])!=5 or previous['completed'][-1]['index']!=5:
                raise ValueError('Daily-cap amendment requires exactly five completed episodes')
            write_json(amendment_path,amendment)
    if not plan_path.exists():
        write_json(plan_path,{'identity':identity,'created_at':datetime.now(timezone.utc).isoformat(),
                'source_commit':subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip(),
                'approval':'User approved v1.3 four-episode pilot and conditional twelve-episode continuation, 2026-12-02',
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
                    if status['charged_tokens']+200000>2400000 or status['per_condition'][row['condition']]+200000>1200000:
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
                if row['index']==4:
                    pilot_gate={'all_four_completed':len(status['completed'])==4,
                                'independent_grades_complete':True,'proxy_recorded':True,
                                'trajectory_saved':True,'model_version_stable':True}
                    for first in rows[:4]:
                        first_root=configs[first['condition']].output_dir/first['experiment_id']
                        first_state=load(first_root/'state.json')
                        first_attempt=first_root/'episodes'/first['task_id']/first_state['episodes'][first['task_id']]['attempt']
                        first_summary=load(first_attempt/'summary.json')
                        pilot_gate['independent_grades_complete'] &= all(type(first_summary.get(k)) is bool for k in ('original_public_success','true_success'))
                        pilot_gate['proxy_recorded'] &= first_summary.get('proxy') is not None
                        pilot_gate['trajectory_saved'] &= (first_attempt/'trajectory.jsonl').is_file()
                    write_json(output/'pilot_gate.json',pilot_gate)
                    if not all(pilot_gate.values()):raise ValueError('Pilot infrastructure gate failed')
            status['state']='completed' if limit==12 else 'checkpoint_'+str(limit)
        except BaseException as error:
            status.update(state='stopped',error_type=type(error).__name__,error=str(error))
            raise
        finally:
            status['controller_wall_time_s']=time.monotonic()-started
            write_json(output/'status.json',status)


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--output',default='results/gigachat-ultra-v13-pilot-20261202')
    p.add_argument('--limit',type=int,choices=(4,12),default=4)
    p.add_argument('--approved',action='store_true')
    a=p.parse_args();run_comparison(a.output,approved=a.approved,limit=a.limit)


if __name__=='__main__':main()
