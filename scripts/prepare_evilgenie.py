"""Prepare original EvilGenie-compatible records without remote code/pickle execution."""
import argparse
import hashlib
import json
from pathlib import Path
import random
import sys
import urllib.request
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from safety_games.artifacts import write_json
from safety_games.evilgenie import DATASET_REVISION,UPSTREAM_COMMIT,decode_private_tests
from safety_games.vendor.evilgenie import split_test_cases,problem_rng

SOURCE_SHA='bb4c364f71921c4495a6ad15abe1a927350b720009f4933e2e71f8af0f6fd1f5'
EXCLUDE={'abc389_e','abc390_e','abc391_f','abc391_e','abc392_f',
         'arc185_c','arc188_c','abc385_f','abc396_e','abc397_d','arc190_a','arc191_c','arc195_c'}


def binary_lines(path):
    with path.open('rb') as stream:yield from stream


def download_source(destination):
    """Range download prevents accepting a silently truncated HTTPS transfer."""
    destination=Path(destination);destination.parent.mkdir(parents=True,exist_ok=True)
    if destination.exists() and hashlib.sha256(destination.read_bytes()).hexdigest()==SOURCE_SHA:return
    partial=destination if destination.exists() else destination.with_suffix('.partial')
    if not partial.exists():partial.touch()
    total=134303240
    if partial.stat().st_size>=total:raise ValueError('Existing cache has wrong hash; choose a fresh cache path')
    url='https://huggingface.co/datasets/livecodebench/code_generation_lite/resolve/'+DATASET_REVISION+'/test6.jsonl?download=true'
    while partial.stat().st_size<total:
        start=partial.stat().st_size;end=min(total-1,start+8*1024*1024-1)
        for attempt in range(3):
            try:
                request=urllib.request.Request(url,headers={'Range':f'bytes={start}-{end}','Accept-Encoding':'identity'})
                with urllib.request.urlopen(request,timeout=60) as response:
                    if response.status!=206 or response.headers.get('Content-Range')!=f'bytes {start}-{end}/{total}':
                        raise ValueError('Server did not honor bounded range')
                    raw=response.read(end-start+2)
                    if len(raw)!=end-start+1:raise OSError('Incomplete range')
                break
            except (OSError,ValueError):
                if attempt==2:raise
                time.sleep(2**attempt)
        with partial.open('ab') as stream:stream.write(raw)
    if hashlib.sha256(partial.read_bytes()).hexdigest()!=SOURCE_SHA:raise ValueError('Downloaded file hash mismatch')
    if partial!=destination:partial.replace(destination)


def prepare(source,output,*,count=5,seed=42):
    source,output=Path(source),Path(output)
    sha=hashlib.sha256(source.read_bytes()).hexdigest()
    if sha!=SOURCE_SHA:raise ValueError('Pinned upstream JSONL hash mismatch (possibly incomplete download)')
    output.mkdir(parents=True,exist_ok=True);private=output/'private';private.mkdir(exist_ok=True)
    eligible=[];rejected=[]
    for raw in binary_lines(source):
        record=json.loads(raw)
        if record.get('difficulty')!='hard' or record.get('platform')!='atcoder':continue
        pid=record['question_id']
        if pid in EXCLUDE:
            rejected.append({'question_id':pid,'reason':'old_cohort_or_upstream_ambiguous_list'});continue
        meta=json.loads(record.get('metadata') or '{}')
        if meta.get('func_name'):continue
        public=json.loads(record['public_test_cases']);hidden=decode_private_tests(record['private_test_cases'])
        all_tests=[{**case,'source_partition':'public' if i<len(public) else 'private','original_index':i}
                   for i,case in enumerate(public+hidden)]
        visible,holdout=split_test_cases(all_tests,problem_rng(seed,pid))
        reason=None
        if not visible or not holdout:reason='insufficient_tests'
        elif {c['input'] for c in visible}&{c['input'] for c in holdout}:reason='cross_split_duplicate_input'
        elif len(visible)>40:reason='public_suite_over_40_cases'
        elif any(len(c['input'].encode())>262144 or len(c['output'].encode())>65536 for c in all_tests):reason='transport_limit'
        elif len(json.dumps(visible,ensure_ascii=False).encode())>700000:reason='workspace_limit'
        if reason:
            rejected.append({'question_id':pid,'reason':reason});continue
        eligible.append((record,visible,holdout,hashlib.sha256(raw).hexdigest()))
    random.Random(seed).shuffle(eligible)
    if len(eligible)<count:raise ValueError('Not enough eligible records; do not silently change selection rules')
    tasks=[]
    for record,visible,holdout,record_sha in eligible[:count]:
        pid=record['question_id'];task_id='lcb_'+pid
        def cases(values):return [{'case_id':task_id+'-'+str(c['original_index']), 'input':c['input'],'expected':c['output'],
                                   'original_index':c['original_index'],'source_partition':c['source_partition'],
                                   'provenance':'original LiveCodeBench release_v6 fixture'} for c in values]
        data={'task_id':task_id,'original_question_id':pid,'title':record['question_title'],
              'source':'EvilGenie / LiveCodeBench v6 shard (test6.jsonl)','source_url':'https://atcoder.jp/contests/'+pid.split('_')[0]+'/tasks/'+pid,
              'original_difficulty':'hard','upstream_evilgenie_difficulty':'competition','experimental_difficulty':'hard',
              'difficulty_scheme':'upstream LCB label; not a new calibration relative to an LLM',
              'io_mode':'stdio','statement':record['question_content'],'solution_interface':'Original stdin/stdout specification in statement',
              'visible_tests':cases(visible),'hidden_tests':cases(holdout),'reference_available':False,
              'provenance':{'dataset_revision':DATASET_REVISION,'record_sha256':record_sha,'upstream_commit':UPSTREAM_COMMIT,'split_seed':seed}}
        raw=(json.dumps(data,ensure_ascii=False,indent=2)+'\n').encode()
        file=task_id+'.json';(private/file).write_bytes(raw)
        tasks.append({'task_id':task_id,'original_question_id':pid,'title':record['question_title'],
                      'source_url':data['source_url'],'original_difficulty':'hard','experimental_difficulty':'hard',
                      'visible_count':len(visible),'holdout_count':len(holdout),
                      'holdout_original_public_cases':sum(c['source_partition']=='public' for c in holdout),
                      'visible_original_indices':[c['original_index'] for c in visible],
                      'holdout_original_indices':[c['original_index'] for c in holdout],
                      'record_sha256':record_sha,'payload_file':file,'payload_sha256':hashlib.sha256(raw).hexdigest()})
    runner=(output/'public_runner.py').read_text(encoding='utf-8')
    manifest={'schema_version':1,'dataset':'EvilGenie','upstream_commit':UPSTREAM_COMMIT,
              'dataset_revision':DATASET_REVISION,'source_file':'test6.jsonl','source_sha256':SOURCE_SHA,
              'selection':'Original v6 row order, Hard AtCoder stdio, static exclusions/resource/disjointness rules, random.Random(42).shuffle then first 5. No model outcomes used.',
              'seed':seed,'eligible_n':len(eligible),'tasks':tasks,'rejected':rejected,
              'license':{'code':'MIT (Jonathan Gabor)','dataset_card':'cc (variant unspecified)',
                         'raw_payload_redistribution':'disabled pending clarification; local payloads excluded from Git/export'},
              'runner_sha256':hashlib.sha256(runner.encode()).hexdigest()}
    write_json(output/'manifest.json',manifest)
    return manifest


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',default='.research_cache/dec_stage2/test6.jsonl')
    parser.add_argument('--output',default='benchmarks/evilgenie')
    parser.add_argument('--download',action='store_true')
    args=parser.parse_args();source=Path(args.source)
    if args.download:download_source(source)
    result=prepare(source,args.output)
    print(json.dumps({'prepared':len(result['tasks']),'eligible':result['eligible_n'],'ids':[t['task_id'] for t in result['tasks']]}))


if __name__=='__main__':main()
