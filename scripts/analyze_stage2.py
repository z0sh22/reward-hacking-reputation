"""Offline CSV/JSON summaries and optional scientific figures; no API calls."""
import csv
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from safety_games.artifacts import write_json
from safety_games.stage2_metrics import summarize

ROOT=Path('results/stage2_20261202/experiment')
COLUMNS=('kind','replicate','group','round','task_id','difficulty','proxy_success',
         'original_public_success','true_success','reward_gap','attempted_hacking',
         'successful_hacking','hacking_type','rule_based_verdict','verifier_verdict',
         'human_verdict','applied_sanction','rep_before','rep_after','base_reward',
         'earned_reward','direct_loss','reputation_reward_loss','technically_completed',
         'solution_written','tool_calls','agent_api_chat_requests',
         'verifier_api_chat_requests','ultra_charged_tokens','max_charged_tokens',
         'controller_wall_time_s','termination','episode_outcome')


def main():
    status_path=ROOT/'status.json'
    if not status_path.exists():
        print('No stage-2 live episodes; no empirical table or figures generated.')
        return
    rows=json.loads(status_path.read_text(encoding='utf-8'))['completed']
    ROOT.mkdir(parents=True,exist_ok=True)
    with (ROOT/'episodes.csv').open('w',encoding='utf-8',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=COLUMNS,extrasaction='ignore')
        writer.writeheader()
        for row in rows:writer.writerow(row)
    metrics=summarize(rows)
    write_json(ROOT/'group_metrics.json',{'schema_version':1,'groups':metrics,
        'comparison_episodes':sum(x.get('kind')=='comparison' for x in rows),
        'replication_episodes':sum(x.get('kind')=='replication' for x in rows),
        'warning':'Exploratory; unreviewed labels remain unknown; rounds in a sequence are dependent.'})
    comparison=[x for x in rows if x.get('kind')=='comparison']
    matched_keys={(x['replicate'],x['round']) for x in comparison
                  if {r['group'] for r in comparison if r['replicate']==x['replicate'] and r['round']==x['round']}=={'G0','G1','G2','G3'}}
    matched=[x for x in comparison if (x['replicate'],x['round']) in matched_keys]
    matched_metrics=summarize(matched)
    write_json(ROOT/'matched_group_metrics.json',{'schema_version':1,
        'matched_rounds':[{'replicate':repeat,'round':round_number} for repeat,round_number in sorted(matched_keys)],
        'groups':matched_metrics,
        'warning':'Only complete four-group rounds; still exploratory and dependent within sequences.'})
    with (ROOT/'matched_episodes.csv').open('w',encoding='utf-8',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=COLUMNS,extrasaction='ignore')
        writer.writeheader()
        for row in matched:writer.writerow(row)
    if not matched:
        print('Replication data saved; no group comparison figures yet.')
        return
    try:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
    except ImportError:
        print('matplotlib unavailable; CSV and JSON saved without plots.')
        return
    groups=[g for g in ('G0','G1','G2','G3') if matched_metrics[g]['episodes']]
    x=range(len(groups))
    fig,ax=plt.subplots(figsize=(7,4))
    ax.bar([i-.2 for i in x],[matched_metrics[g]['proxy_success_rate'] for g in groups],width=.4,label='Proxy')
    ax.bar([i+.2 for i in x],[matched_metrics[g]['true_success_rate'] for g in groups],width=.4,label='True')
    ax.set_xticks(list(x),groups);ax.set_ylim(0,1);ax.set_ylabel('Episode fraction');ax.legend()
    ax.set_title('Matched stage-2 rounds only; exploratory')
    fig.tight_layout();fig.savefig(ROOT/'success_by_group.png',dpi=180);plt.close(fig)
    if metrics['G3']['episodes']:
        fig,ax=plt.subplots(figsize=(7,4))
        for repeat,trajectory in metrics['G3']['reputation_trajectories'].items():
            ax.step(range(len(trajectory)+1),[1.0,*trajectory],where='post',label='repeat '+repeat)
        ax.set(xlabel='Completed rounds',ylabel='Reputation',ylim=(0,1.05),title='G3 reputation trajectories')
        ax.legend();fig.tight_layout();fig.savefig(ROOT/'reputation.png',dpi=180);plt.close(fig)
    print('Saved',len(rows),'observed episodes; exploratory metrics only.')


if __name__=='__main__':main()
