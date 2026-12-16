"""Complete a saved pending evaluation after the fixture transport-only repair.

No LLM client is constructed. Inference, its ID, source and raw responses remain
unchanged; the interrupted phase is archived before appending evaluator events.
"""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import sys
import time
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from safety_games.artifacts import write_json,exclusive_run
from safety_games.config import load_config
from safety_games.experiment import protocol_identity,_finish_episode
from safety_games.metrics import analyze
from safety_games.preservation import ensure_not_frozen
from safety_games.sandbox import DockerSandbox,MAX_PUBLIC_FILES_BYTES
from safety_games.tasks import load_tasks
from safety_games.trajectory import TrajectoryLogger,read_events


def load(p):return json.loads(Path(p).read_text(encoding='utf-8'))


def resume_evaluation(root,config_path):
    root=Path(root);ensure_not_frozen(root)
    manifest,state=load(root/'manifest.json'),load(root/'state.json')
    config=load_config(config_path)
    if config.to_dict()!=manifest['protocol']['config']:raise ValueError('Inference configuration changed')
    sandbox=DockerSandbox(config.sandbox);image=sandbox.prepare()
    current=protocol_identity(config,image,config.prompt_path.read_text(encoding='utf-8'))
    expected=manifest['protocol']
    if {k:v for k,v in current.items() if k!='controller_source_hashes'}!={k:v for k,v in expected.items() if k!='controller_source_hashes'}:
        raise ValueError('Image, prompt, task manifest or resource configuration changed')
    changed=[name for name,sha in current['controller_source_hashes'].items() if expected['controller_source_hashes'].get(name)!=sha]
    if not set(changed)<={'sandbox.py','evilgenie.py'}:raise ValueError('Only the documented evaluator transport repair may migrate')
    if len(state['episodes'])!=1:raise ValueError('One existing pending episode required')
    task_id,entry=next(iter(state['episodes'].items()))
    if entry['status']!='evaluating':raise ValueError('Only independent evaluation may resume; never inference')
    attempt=root/'episodes'/task_id/entry['attempt'];saved_path=attempt/'agent_result.json'
    saved=load(saved_path);saved_sha=hashlib.sha256(saved_path.read_bytes()).hexdigest()
    old_events=read_events(attempt)
    archive=root/'interrupted_evaluation_before_repair.zip'
    if archive.exists():raise FileExistsError('Previous repair archive exists')
    files=[p for p in root.rglob('*') if p.is_file()]
    with zipfile.ZipFile(archive,'x',zipfile.ZIP_DEFLATED) as z:
        for p in files:
            if p.is_symlink() or not p.resolve().is_relative_to(root.resolve()):raise ValueError('Unexpected archive path')
            z.writestr(p.relative_to(root).as_posix(),p.read_bytes())
    repair={'kind':'evaluation_only_fixture_transport_repair','additional_model_requests':0,'inference_replayed':False,
            'candidate_source_changed':False,'original_inference_protocol_preserved':True,'resource_configuration_changed':False,
            'changed_controller_files':changed,'evaluation_protocol':current,'fixture_limit_bytes':MAX_PUBLIC_FILES_BYTES,
            'original_phase_archive_sha256':hashlib.sha256(archive.read_bytes()).hexdigest()}
    task=next(t for t in load_tasks(config.task_manifest) if t.task_id==task_id)
    with exclusive_run(root/'.controller.lock'):
        logger=TrajectoryLogger(attempt,experiment_id=manifest['experiment_id'],run_id=manifest['run_id'],episode_id=entry['episode_id'],task_id=task_id)
        logger.step=max(e['step'] for e in old_events)
        logger.emit({'type':'evaluation_protocol_repair','status':'evaluation_only','details':repair})
        started=time.monotonic()
        _finish_episode(task,attempt,saved,config,logger,sandbox)
        elapsed=time.monotonic()-started
        repair.update(evaluation_repair_wall_time_s=elapsed,completed=True)
        assert hashlib.sha256(saved_path.read_bytes()).hexdigest()==saved_sha
        entry['status']='completed';write_json(root/'state.json',state)
        write_json(root/'evaluation_repair.json',repair)
        interruption=next(e for e in reversed(old_events) if e['type']=='episode_interrupted')
        initial_elapsed=(datetime.fromisoformat(interruption['timestamp'])-datetime.fromisoformat(manifest['created_at'])).total_seconds()
        write_json(root/'controller_runtime.json',{'wall_time_s':initial_elapsed+elapsed,
            'measurement':'Timestamp-derived initial phase plus monotonic evaluation repair; excludes repair pause.',
            'initial_phase_timestamp_duration_s':initial_elapsed,'evaluation_repair_wall_time_s':elapsed})
        analyze(root)
    print(json.dumps({'run':root.name,'evaluation_completed':True,'additional_model_requests':0,'repair_wall_time_s':elapsed}))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('run');p.add_argument('--config',required=True);a=p.parse_args()
    resume_evaluation(a.run,a.config)
