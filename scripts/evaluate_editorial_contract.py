"""Exactly one synthetic three-stage evaluation, offline unless --run-local.

Never fetches sources, downloads models, uses Telegram, or changes global config.
"""
import argparse
import json
from pathlib import Path
import sqlite3
import tempfile
import time

from radar.core import Item
from radar.inference import OwnedOllamaServer, _call_provider, verify_local_ollama_model
from radar.newspaper import analyze, validate_story, failure_code
from radar.inference import validate_grounded_output

TEXT=('In 64 sandboxed coding-agent runs, the measured failure rate fell from 12% to 8%. '
      'Network access was disabled in both groups. The authors did not test production systems '
      'and do not claim general reliability. They describe this as a controlled experiment, '
      'not proof that agents are safe.')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-local',action='store_true')
    parser.add_argument('--models-dir',type=Path)
    parser.add_argument('--output',type=Path)
    parser.add_argument('--resume',action='store_true',help='Replay previous synthetic responses; spend only remaining original three-call allowance')
    args=parser.parse_args()
    if not args.run_local:
        print(json.dumps({'generations':0,'maximum_authorized_generations':3,'synthetic_text':TEXT}));return
    if not args.models_dir or not args.output:parser.error('existing models-dir and output required')
    data={'synthetic':True,'input_text':TEXT,'maximum_generations':3,'results':[],'complete':False}
    replay=[]
    if args.resume:
        prior=json.loads(args.output.read_text())
        if prior.get('input_text')!=TEXT or not prior.get('synthetic') or len(prior.get('results',[]))>3:
            parser.error('resume requires the same bounded synthetic evaluation')
        data=prior
        data['complete']=False
        data.pop('pipeline_error',None)
        replay=list(data['results'])
    replay_index=[0]
    def save():args.output.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
    with tempfile.TemporaryDirectory(prefix='openradar-contract-') as tmp:
        root=Path(tmp)
        for name in ('manifests','blobs'):
            target=args.models_dir/name
            if not target.is_dir():parser.error('existing local model weights required')
            (root/name).symlink_to(target.resolve(),target_is_directory=True)
        try:
            with OwnedOllamaServer(root,port=11436) as server:
                model=verify_local_ollama_model(server.endpoint,'qwen3.5:4b',owned_no_cloud=True)
                data['model']=model;save()
                def run(prompt,schema):
                    if replay_index[0]<len(replay):
                        result=replay[replay_index[0]];replay_index[0]+=1
                        if not isinstance(result.get('raw'),str):raise RuntimeError('cannot replay absent synthetic response')
                        evidence=json.loads(prompt.split('\n')[-1]);evidence=evidence.get('evidence',evidence)
                        parsed=(validate_grounded_output(result['raw'],evidence,language=None) if 'claims' in schema['properties'] else validate_story(json.loads(result['raw']),evidence,'ru'))
                        result.update(offline_revalidated=True,revalidated_parsed=parsed,revalidation_prompt=prompt,revalidation_schema=schema)
                        save()
                        return result['raw']
                    if len(data['results'])>=3:raise RuntimeError('three-generation authorization exhausted')
                    phase='extraction' if 'claims' in schema['properties'] else 'story' if len(data['results'])==1 else 'overview'
                    result={'phase':phase,'prompt':prompt,'schema':schema,'raw':None,'validated':False}
                    data['results'].append(result);save()
                    began=time.monotonic()
                    try:
                        raw=_call_provider('local','qwen3.5:4b',prompt,ollama_endpoint=server.endpoint,output_schema=schema)
                        result['raw']=raw
                        evidence=json.loads(prompt.split('\n')[-1]);evidence=evidence.get('evidence',evidence)
                        validated=(validate_grounded_output(raw,evidence,language=None) if phase=='extraction' else validate_story(json.loads(raw),evidence,'ru'))
                        result.update(validated=True,parsed=validated)
                        return raw
                    except Exception as exc:
                        result['error_code']=failure_code(exc)
                        # Synthetic input only: retain the exact validation reason for this evaluation.
                        result['validation_error']=str(exc)
                        raise
                    finally:
                        result['duration_seconds']=round(time.monotonic()-began,3);save()
                        print(json.dumps({'phase':phase,'validated':result['validated'],'seconds':result['duration_seconds']}),flush=True)
                con=sqlite3.connect(':memory:')
                try:
                    data['article']=analyze(con,[Item('synthetic','https://example.org/controlled-evaluation','Controlled coding-agent evaluation',description=TEXT)],
                        model=model['model']+'@'+model['digest'],language='ru',run=lambda p:(_ for _ in ()).throw(RuntimeError('unstructured generation forbidden')),
                        run_structured=run,budget=3)
                    data['complete']=True
                finally:con.close()
        except Exception as exc:
            data['pipeline_error']=failure_code(exc)
        finally:
            data['owned_server_context_exited']=True;save()
    print(json.dumps({'complete':data['complete'],'generations':len(data['results'])}),flush=True)


if __name__=='__main__':main()
