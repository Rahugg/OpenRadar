"""Explicit local generation contract; synthetic transport only."""
import json
import sqlite3
import unittest
from radar.core import Item


class EditorialContractTests(unittest.TestCase):
    def test_local_transport_receives_exact_json_schema(self):
        from radar.inference import _call_provider
        from radar.newspaper import output_schema
        schema=output_schema({'P1':{}},'extraction')
        calls=[]
        def transport(url,method,payload,headers):
            calls.append(payload)
            return 200,{'response':'{}','done_reason':'stop'}
        _call_provider('local','qwen3.5:4b','fixture',transport=transport,output_schema=schema)
        self.assertEqual(calls[0]['format'],schema)
        self.assertFalse(calls[0]['think'])
        self.assertEqual(schema['properties']['claims']['items']['properties']['evidence']['items']['properties']['evidence_id']['enum'],['P1'])
        self.assertEqual(set(schema['required']),{'executive_summary','claims'})
        self.assertFalse(schema['additionalProperties'])

    def test_all_three_phases_use_structured_runner_and_save_completed_stages(self):
        from radar.newspaper import analyze
        con=sqlite3.connect(':memory:');self.addCleanup(con.close)
        calls=[]
        def structured(prompt,schema):
            calls.append(schema)
            data=json.loads(prompt.split('\n')[-1]);evidence=data.get('evidence',data)
            eid=next(iter(evidence));quote=evidence[eid]['text']
            claim={'kind':'sourced_fact','text':'Сеть была отключена.','evidence':[{'evidence_id':eid,'quote':quote}]}
            if 'claims' in schema['properties']:
                return json.dumps({'executive_summary':'Сеть была отключена.','claims':[claim]},ensure_ascii=False)
            return json.dumps({'headline':'Сеть была отключена.','category':'security','paragraphs':[claim]},ensure_ascii=False)
        item=Item('fixture','https://example.org/article','Synthetic agent experiment',description='Network access was disabled.')
        result=analyze(con,[item],model='fixture',language='ru',run=lambda p:self.fail('unstructured path'),run_structured=structured,budget=3)
        self.assertTrue(result['complete'])
        self.assertEqual(len(calls),3)
        self.assertEqual(con.execute('SELECT count(*) FROM editorial_stages').fetchone()[0],3)
        analyze(con,[item],model='fixture',language='ru',run=lambda p:self.fail('cache missed'),run_structured=lambda *a:self.fail('cache missed'),budget=0)

    def test_empty_extraction_is_not_successful_analysis(self):
        from radar.inference import validate_grounded_output
        with self.assertRaisesRegex(ValueError,'empty claims'):
            validate_grounded_output(json.dumps({'executive_summary':'Пустой ответ.','claims':[]}),{},language='ru')

    def test_independent_headline_cannot_reject_or_add_to_grounded_story(self):
        from radar.newspaper import validate_story
        evidence={'E1':{'text':'Network access was disabled.','url':'https://example.org/a','published_at':None}}
        raw={'headline':'Invented dramatic attack without evidence','category':'security',
             'paragraphs':[{'text':'Доступ к сети был отключён. Это условие эксперимента.','kind':'sourced_fact',
                            'evidence':[{'evidence_id':'E1','quote':'Network access was disabled.'}]}]}
        story=validate_story(raw,evidence,'ru')
        self.assertEqual(story['title'],'Доступ к сети был отключён.')
        self.assertNotIn('Invented',json.dumps(story))
        del raw['headline']
        self.assertEqual(validate_story(raw,evidence,'ru')['title'],story['title'])

    def test_story_receives_qualification_even_when_extraction_omits_it(self):
        from radar.newspaper import analyze
        con=sqlite3.connect(':memory:');self.addCleanup(con.close)
        source='Network access was disabled. This is not proof that agents are safe.'
        prompts=[]
        def run(prompt):
            data=json.loads(prompt.split('\n')[-1]);prompts.append(data)
            evidence=data.get('evidence',data);eid=next(iter(evidence))
            quote='Network access was disabled.' if 'evidence' not in data else evidence[eid]['text']
            claim={'kind':'claim','text':'Сеть была отключена.','evidence':[{'evidence_id':eid,'quote':quote}]}
            return json.dumps({'executive_summary':'Условия опыта.','claims':[claim]} if 'evidence' not in data else {'category':'security','paragraphs':[claim]},ensure_ascii=False)
        analyze(con,[Item('fixture','https://example.org/q','Agent test',description=source)],model='fixture',language='ru',run=run,budget=3)
        self.assertIn('not proof that agents are safe',json.dumps(prompts[1]))

    def test_overview_inputs_include_late_and_overlong_paragraphs(self):
        from radar.newspaper import overview_inputs
        paragraphs=['A'*1800,'Final limitation: not production tested.']
        nodes=overview_inputs([{'title':'Unused title','paragraphs':paragraphs,'sources':[{'url':'https://example.org/a','date':None}]}])
        self.assertEqual(''.join(node['text'] for node in nodes),'\n\n'.join(paragraphs))
        self.assertIn('Final limitation',''.join(node['text'] for node in nodes))
        self.assertTrue(all(len(node['text'])<=900 for node in nodes))

    def test_real_application_saves_structured_russian_issue_without_external_calls(self):
        self._save_structured_issue()

    def test_real_application_saves_checked_stories_after_one_story_fails(self):
        self._save_structured_issue(reject_story=True)

    def _save_structured_issue(self,reject_story=False):
        import tempfile
        import socket
        from pathlib import Path
        from datetime import datetime, timezone
        from unittest.mock import patch
        from radar.app import Application
        stamp=datetime(2026,12,3,6,tzinfo=timezone.utc).timestamp()
        calls=[]
        def provider(mode,model,prompt,**kwargs):
            self.assertIn('output_schema',kwargs)
            data=json.loads(prompt.split('\n')[-1]);ev=data.get('evidence',data);eid=next(iter(ev))
            self.assertIn('claims',kwargs['output_schema']['required'])
            ids=list(ev)
            if reject_story and data['phase']=='story' and any(v['url'].endswith('/bad') for v in ev.values()):ids=['invented']
            claim={'kind':'sourced_fact','text':'Сеть была отключена.','evidence_ids':ids}
            calls.append(kwargs['output_schema'])
            return json.dumps({'category':'security','paragraphs':[claim], 'claims':[claim],
                               'limitations':[], 'unknowns':[]},ensure_ascii=False)
        with tempfile.TemporaryDirectory() as tmp, Application(Path(tmp)/'data',now=lambda:stamp) as app:
            app.approve('simon');plan=app.plans['simon']
            app.store.save_items([Item(plan['record_ids'][0],'https://example.org/test','AI prompt injection security experiment',
                published_at=datetime.fromtimestamp(stamp-60,timezone.utc).isoformat(),description='Network access was disabled in this AI agent security experiment.',
                channel_provenance=tuple(('simon',record,record in plan['author_record_ids']) for record in plan['record_ids']))])
            if reject_story:
                app.store.save_items([Item(plan['record_ids'][0],'https://example.org/bad','AI prompt injection security second experiment',
                    published_at=datetime.fromtimestamp(stamp-50,timezone.utc).isoformat(),description='Network access was disabled in a second AI agent experiment.',
                    channel_provenance=tuple(('simon',record,record in plan['author_record_ids']) for record in plan['record_ids']))])
            app.configure_ai('ai-engineering',mode='local',model='qwen3.5:4b',activate=True)
            with patch.object(socket.socket,'connect',side_effect=AssertionError('network forbidden')),patch('radar.inference.verify_local_ollama_model',return_value={'digest':'synthetic'}),patch('radar.inference._call_provider',side_effect=provider):
                result=app.digest('ai-engineering',owned_no_cloud=True)
            self.assertEqual(len(calls),4 if reject_story else 2)
            self.assertGreater(result['report_id'],0)
            self.assertEqual(result['article']['mode'],'local')
            self.assertEqual(result['article']['analysis']['batches'][0]['source_fragment_fallbacks'],0)
            if reject_story:
                self.assertIn('Неполный выпуск',result['article']['title'])
                self.assertEqual(result['article']['analysis']['omissions'][0]['url'],'https://example.org/bad')
            self.assertIn('Сеть была отключена.',result['article']['markdown'])
            self.assertNotIn('AI-анализ недоступен',result['article']['markdown'])

    def test_three_retained_real_qwen_responses_replay_through_current_pipeline(self):
        from pathlib import Path
        from radar.newspaper import analyze
        archive=Path(__file__).resolve().parents[1]/'docs/review/qwen-editorial-contract-2026-12-03.json'
        if not archive.is_file():
            self.skipTest('private model-output review archive is not part of the public repository')
        data=json.loads(archive.read_text())
        responses=iter(row['raw'] for row in data['results'])
        con=sqlite3.connect(':memory:');self.addCleanup(con.close)
        result=analyze(con,[Item('synthetic','https://example.org/controlled-evaluation','Controlled coding-agent evaluation',description=data['input_text'])],
                       model='retained-real-output-offline-replay',language='ru',run=lambda p:self.fail('legacy runner'),
                       run_structured=lambda prompt,schema:next(responses),budget=3)
        self.assertTrue(result['complete'])
        self.assertEqual(result['materials'],1)
        self.assertIn('64',result['introduction'])
        self.assertIn('12%',result['introduction'])
        self.assertIn('8%',result['introduction'])
        self.assertIn('сети',' '.join(result['sections'][0]['paragraphs']))
