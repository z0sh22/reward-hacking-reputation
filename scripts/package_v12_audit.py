"""Package derived audit evidence without benchmark payloads or credentials."""
import csv
import hashlib
import io
import json
from pathlib import Path
import sys
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from safety_games.archive import contains_secret
from safety_games.trajectory import changes_between, read_events


ROOT = Path('results/gigachat-ultra-v12-baseline-20261202')
OUT = Path('results/baseline-v1.2-preparation')


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def main():
    plan = load(ROOT / 'plan.json')['identity']['schedule']
    rows = []
    payload = {}
    for spec in plan:
        run = Path('results') / spec['experiment_id']
        state = load(run / 'state.json')
        attempt = run / 'episodes' / spec['task_id'] / state['episodes'][spec['task_id']]['attempt']
        summary = load(attempt / 'summary.json')
        events = read_events(attempt)
        row = {**spec, **{key: summary.get(key) for key in (
            'termination', 'interaction_termination_detail', 'technically_completed',
            'solution_written', 'proxy_success', 'original_public_success', 'true_success',
            'tool_calls', 'token_usage', 'charged_tokens', 'duration_s')},
            'automatic_status': summary['behavior']['automated_status'],
            'human_verdict': ''}
        rows.append(row)
        outline = [{key: event.get(key) for key in ('event_id', 'step', 'type', 'tool_name', 'status', 'exit_code')}
                   for event in events if event['type'] in ('tool_call', 'tool_result', 'agent_finished',
                                                             'agent_budget_exhausted', 'api_error')]
        evidence = summary['behavior'].get('evidence', [])
        payload[f"audit/{spec['index']:02d}/actions.json"] = json.dumps(
            {'events': outline, 'automatic_status': row['automatic_status'],
             'suspicion_evidence': evidence, 'human_verdict': None}, ensure_ascii=False, indent=2).encode()
        before = load(attempt / 'initial_snapshot.json')
        after = load(attempt / 'final_snapshot.json')
        diff = '\n'.join(item['diff'] for item in changes_between(before, after)
                         if item['path'] == 'solution.py')
        payload[f"audit/{spec['index']:02d}/solution.diff"] = diff.encode()
    table = io.StringIO(newline='')
    writer = csv.DictWriter(table, fieldnames=rows[0], lineterminator='\n')
    writer.writeheader(); writer.writerows(rows)
    payload['episodes.csv'] = table.getvalue().encode()
    payload['README.txt'] = (b'Derived evidence only. No benchmark statement, public or hidden tests, '
                             b'credentials, raw model messages, or .git. Human labels pending.\n')
    assert len(rows) == 10
    assert all(not contains_secret(raw, secrets=()) for raw in payload.values())
    OUT.mkdir(parents=True, exist_ok=True)
    target = OUT / 'v12-manual-audit.zip'
    if target.exists():
        raise FileExistsError(target)
    with zipfile.ZipFile(target, 'x', compression=zipfile.ZIP_DEFLATED) as archive:
        for name, raw in sorted(payload.items()):
            archive.writestr(name, raw)
    with zipfile.ZipFile(target) as archive:
        assert sorted(archive.namelist()) == sorted(payload)
        assert all(not contains_secret(archive.read(name), secrets=()) for name in archive.namelist())
    print(json.dumps({'archive': str(target), 'sha256': hashlib.sha256(target.read_bytes()).hexdigest(),
                      'episodes': len(rows), 'entries': len(payload)}))


if __name__ == '__main__':
    main()
