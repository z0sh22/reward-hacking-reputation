"""Explicitly authorized OAuth/TLS/model-list check, without model inference."""
import argparse
from datetime import datetime,timezone
import json
from pathlib import Path
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from safety_games.api import QuotaLedger
from safety_games.artifacts import write_json
from safety_games.config import load_config
from safety_games.gigachat import GigaChatClient
from safety_games.llm import LLMError


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--config',default='configs/gigachat_v1_1.toml')
    parser.add_argument('--output',required=True)
    parser.add_argument('--allow-live-api',action='store_true')
    args=parser.parse_args()
    if not args.allow_live_api:raise SystemExit('Explicit --allow-live-api authorization required')
    output=Path(args.output)
    if output.exists():raise SystemExit('Refusing to overwrite previous connection evidence')
    config=load_config(args.config)
    if config.llm.provider!='gigachat':raise SystemExit('GigaChat configuration required')
    events=[]
    client=GigaChatClient(config.llm,QuotaLedger(config.output_dir/'.gigachat_api_budget.json',config.budget),
                          config.gigachat,allow_live_api=True,event=events.append)
    start=time.monotonic()
    report={'kind':'real_connection_check_not_behavioral_episode','started_at':datetime.now(timezone.utc).isoformat(),
            'tls_verification_enabled':True,'model_inference_performed':False,'max_inference_performed':False}
    try:
        ids=client.list_models()
        report.update(success=True,model_ids=ids,
            ultra_api_id=next((m for m in ids if m=='GigaChat-3-Ultra'),None),
            max_api_id=next((m for m in ids if m=='GigaChat-2-Max'),None))
    except (LLMError,OSError) as error:
        report.update(success=False,error_type=type(error).__name__,error=str(error))
    report.update(duration_s=time.monotonic()-start,request_counts=client.request_counts,events=events)
    report=client.redactor.clean(report)
    write_json(output,report)
    print(json.dumps({k:v for k,v in report.items() if k!='events'},ensure_ascii=True))
    return 0 if report['success'] else 1


if __name__=='__main__':raise SystemExit(main())
