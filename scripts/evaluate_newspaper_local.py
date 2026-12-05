"""Offline by default. Real inference requires explicit --run-local consent.

Reads only synthetic held-out cases and already installed model weights. Never
collects news, switches models, downloads weights, reads credentials or sends
Telegram messages. A new owned no-cloud server never alters an existing one.
"""
import argparse
import json
import tempfile
import time
from pathlib import Path

from radar.core import Item
from radar.inference import (OwnedOllamaServer, _call_provider, _inference_prompt,
                             build_evidence_bundle, validate_grounded_output,
                             verify_local_ollama_model)

ROOT=Path(__file__).resolve().parents[1]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-local',action='store_true')
    parser.add_argument('--models-dir',type=Path)
    parser.add_argument('--max-cases',type=int,default=2)
    parser.add_argument('--output',type=Path)
    args=parser.parse_args()
    cases=json.loads((ROOT/'evals/newspaper_heldout.json').read_text())['cases']
    if not 1<=args.max_cases<=9:parser.error('max-cases must be 1..9')
    if not args.run_local:
        print(json.dumps({'mode':'offline_inventory_only','cases':len(cases),'planned_generations':args.max_cases*2,'models_started':0}))
        return
    if not args.models_dir or not args.output:parser.error('explicit models-dir and output required for local evaluation')
    results=[]
    with tempfile.TemporaryDirectory(prefix='openradar-evaluation-') as tmp:
        store=Path(tmp)
        for name in ('manifests','blobs'):
            target=args.models_dir/name
            if not target.is_dir():parser.error('existing local model store required')
            (store/name).symlink_to(target.resolve(),target_is_directory=True)
        with OwnedOllamaServer(store,port=11436) as server:
            verified=verify_local_ollama_model(server.endpoint,'qwen3.5:4b',owned_no_cloud=True)
            for case in cases[:args.max_cases]:
                item=Item('synthetic-heldout','https://example.org/'+case['id'],case['title'],description=case['text'])
                evidence=build_evidence_bundle([item])
                for profile in ('baseline','editorial'):
                    baseline='Summarize this source in Russian. Return JSON with executive_summary and claims containing evidence_id, quote, kind and text. Do not invent facts.\n'+json.dumps(evidence)
                    prompt=_inference_prompt(evidence,language='ru') if profile=='editorial' else baseline
                    began=time.monotonic()
                    try:
                        raw=_call_provider('local','qwen3.5:4b',prompt,ollama_endpoint=server.endpoint)
                        try:parsed=validate_grounded_output(raw,evidence,language='ru');error=None
                        except (ValueError,KeyError,TypeError):parsed=None;error='grounding_or_language_validation_failed'
                        result={'case':case['id'],'profile':profile,'raw':raw,'parsed':parsed,'validated':parsed is not None,'error':error}
                    except (ValueError,OSError):result={'case':case['id'],'profile':profile,'validated':False,'error':'local_generation_failed'}
                    result['duration_seconds']=round(time.monotonic()-began,3)
                    results.append(result)
                    args.output.write_text(json.dumps({'model':verified,'synthetic':True,'results':results,'human_review_required':True,
                        'limits':'Small held-out comparison, not newspaper quality or semantic-entailment certification. Baseline is a minimal prompt, not historical Qwen output.'},ensure_ascii=False,indent=2)+'\n')
                    print(json.dumps({k:v for k,v in result.items() if k not in ('raw','parsed')}),flush=True)


if __name__=='__main__':main()
