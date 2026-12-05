"""Synthetic newspaper evidence, no claim of live model/source verification."""
import json
import sqlite3
import unittest
from radar.core import Item


class NewspaperPipelineTests(unittest.TestCase):
    def test_partitions_cover_every_character_in_order_without_prefix_sampling(self):
        from radar.newspaper import partitions
        text=('A theoretical result is not a practical attack. '*200)+'Last limitation: 128 bits.'
        parts=list(partitions(text,900))
        self.assertEqual(''.join(parts),text)
        self.assertTrue(all(0<len(p)<=900 for p in parts))
        self.assertGreater(len(parts),7)

    def test_cloned_joint_statements_are_not_independent_confirmation(self):
        from radar.newspaper import source_groups, significance
        statement='Joint statement: migrate systems to post-quantum cryptography; no immediate attack has been demonstrated.'
        a=Item('official-a','https://a.example/statement','Joint statement',description=statement)
        b=Item('official-b','https://b.example/statement','Company statement',description=statement)
        c=Item('forum','https://forum.example/story','Rumor: everything is broken',description='Somebody says all encryption is broken.')
        groups=source_groups([a,b,c])
        self.assertEqual(len(groups),2)
        joint=next(g for g in groups if len(g['items'])==2)
        self.assertEqual(joint['independent_accounts'],1)
        self.assertGreater(significance(a),significance(c))

    def test_linked_crypto_materials_form_one_evolving_story(self):
        from radar.newspaper import source_groups
        items=[Item('fixture',f'https://example.org/{n}',title,description=body) for n,title,body in [
            (1,'Joint statement on transition to post-quantum cryptography','Move to NIST PQC. https://example.org/2'),
            (2,'Recent advances in cryptographic capabilities','Government advisory refers to https://example.org/3'),
            (3,'PQC is still safe','No practical attack is demonstrated; theoretical algorithms require unavailable hardware.')]]
        self.assertEqual(len(source_groups(items)),1)

    def test_stage_cache_survives_restart_and_stops_at_pass_budget(self):
        from radar.newspaper import stage, AnalysisPending
        con=sqlite3.connect(':memory:');self.addCleanup(con.close);calls=[]
        def runner(prompt):calls.append(prompt);return {'value':prompt}
        budget=[1]
        self.assertEqual(stage(con,'one',runner,budget),{'value':'one'})
        self.assertEqual(stage(con,'one',runner,[0]),{'value':'one'})
        with self.assertRaises(AnalysisPending):stage(con,'two',runner,budget)
        self.assertEqual(calls,['one'])

    def test_story_citations_are_resolved_from_collected_metadata(self):
        from radar.newspaper import validate_story
        evidence={'E1':{'text':'No immediate practical threat has been demonstrated.','url':'https://example.org/original','published_at':None}}
        raw={'headline':'Авторы не показали практической атаки.','paragraphs':[{'text':'Авторы не показали практической атаки.','kind':'claim','evidence':[{'evidence_id':'E1','quote':evidence['E1']['text']}]}],'category':'security'}
        story=validate_story(raw,evidence,'ru')
        self.assertEqual(story['sources'][0]['url'],'https://example.org/original')
        raw['paragraphs'][0]['evidence'][0]['evidence_id']='invented'
        with self.assertRaises(ValueError):validate_story(raw,evidence,'ru')

    def test_candidate_dedup_preserves_seed_and_requires_name_collision_review(self):
        from radar.discovery import merge_candidates
        seed={'id':'one','name':'Same Name','url':'https://example.org/a','enabled':False}
        rows,conflicts=merge_candidates([seed],[{'id':'alias','name':'Other','url':'https://example.org/a/','enabled':False},
            {'id':'same-name','name':'Same Name','url':'https://example.org/b','enabled':False}])
        self.assertEqual(rows,[seed]);self.assertEqual(len(conflicts),2)

    def test_original_baseline_preserved_and_new_records_are_inert(self):
        from pathlib import Path
        from radar.inventory import reconcile
        from radar.config import validate_bundle
        root=Path(__file__).resolve().parents[1]
        result=reconcile(root)
        self.assertEqual(result['unexplained_originals'],[])
        self.assertEqual(result['counts']['baseline_reconciled'],{'count':206,'total':206})
        bundle=validate_bundle(root/'presets/ai-engineering',root)
        self.assertGreater(len(bundle['people']['entries']),92)
        self.assertTrue(all(not r['enabled'] for r in bundle['people']['entries']))

    def test_rss_one_full_content_dates_and_creator(self):
        from radar.core import parse_feed
        body=b'<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns="http://purl.org/rss/1.0/" xmlns:dc="http://purl.org/dc/elements/1.1/"><item rdf:about="https://example.org/post"><title>Cryptography analysis</title><link>https://example.org/post</link><dc:date>2026-12-03T00:00:00Z</dc:date><dc:creator>Synthetic Author</dc:creator><description>No practical attack demonstrated.</description></item></rdf:RDF>'
        item=parse_feed(body,'fixture')[0]
        self.assertEqual(item.author,'Synthetic Author')
        self.assertEqual(item.published_at,'2026-12-03T00:00:00+00:00')

    def test_rss_guid_permalink_fallback_is_exact_not_invented(self):
        from radar.core import parse_feed
        body=b'<rss><channel><item><title>Research</title><guid isPermaLink="true">https://example.org/original</guid><description>Original scientific contribution.</description></item></channel></rss>'
        self.assertEqual(parse_feed(body,'fixture')[0].url,'https://example.org/original')
        self.assertEqual(parse_feed(body.replace(b'isPermaLink="true"',b'isPermaLink="false"'),'fixture'),[])

    def test_long_available_normalized_text_is_not_silently_lost_at_twenty_thousand(self):
        from radar.core import parse_feed
        text='Long original engineering argument. '*1000+'Final qualification: not a practical attack.'
        body=('<rss><channel><item><title>Long essay</title><link>https://example.org/long</link><description>'+text+'</description></item></channel></rss>').encode()
        self.assertEqual(parse_feed(body,'fixture')[0].description,text)

    def test_explicit_cryptographic_negation_cannot_be_reversed_in_russian(self):
        from radar.inference import validate_grounded_output
        ev={'E1':{'text':'No immediate practical threat has been demonstrated. This does not break RSA.','url':'https://example.org/a','published_at':None}}
        raw={'executive_summary':'Обзор','claims':[{'kind':'claim','text':'Практический взлом RSA доказан.','evidence_id':'E1','quote':ev['E1']['text']}]}
        with self.assertRaises(ValueError):validate_grounded_output(json.dumps(raw),ev,language='ru')

    def test_full_local_pipeline_uses_fragments_and_resumes_cached_stages(self):
        from radar.newspaper import analyze,AnalysisPending
        con=sqlite3.connect(':memory:');self.addCleanup(con.close);calls=[]
        item=Item('fixture','https://example.org/a','Synthetic security essay',description='No immediate practical threat is demonstrated. '+('Background mechanism. '*80))
        def runner(prompt):
            data=json.loads(prompt.split('\n',1)[1]);calls.append(prompt)
            if 'evidence' not in data:
                claims=[{'kind':'claim','text':v['text'].strip().split('.')[0]+'.',
                         'evidence':[{'evidence_id':k,'quote':v['text'].strip().split('.')[0]+'.'}]} for k,v in data.items()]
                return json.dumps({'executive_summary':'Synthetic extraction','claims':claims})
            claims=[{'kind':'claim','text':v['text'].split('\n')[0],
                     'evidence':[{'evidence_id':k,'quote':v['text'].split('\n')[0]}]} for k,v in data['evidence'].items()]
            return json.dumps({'headline':claims[0]['text'],'category':'security','paragraphs':claims})
        with self.assertRaises(AnalysisPending):analyze(con,[item],model='synthetic',language='en',run=runner,budget=1)
        first=calls[0]
        result=analyze(con,[item],model='synthetic',language='en',run=runner,budget=16)
        self.assertEqual(calls.count(first),1)
        self.assertTrue(result['complete'])
        self.assertGreater(result['processed_parts'],1)
        self.assertEqual(result['sections'][0]['sources'][0]['url'],item.url)

    def test_existing_bundled_installation_receives_inert_additions_without_reset(self):
        import tempfile
        from pathlib import Path
        from radar.app import Application
        with tempfile.TemporaryDirectory() as tmp:
            data=Path(tmp)/'data'
            with Application(data) as app:
                app.approve('simon');app.cooldown('github',app.now()+3600)
                original=json.loads((app.root/'presets/ai-engineering/identity-baseline.json').read_text())
                ids={r['baseline_id'] for r in original['records']}
                bundle=json.loads(app.con.execute('SELECT bundle FROM radars WHERE id=?',('ai-engineering',)).fetchone()[0])
                for registry in ('people','sources'):
                    bundle[registry]['entries']=[r for r in bundle[registry]['entries'] if registry+':'+r['id'] in ids]
                with app.con:app.con.execute('UPDATE radars SET bundle=? WHERE id=?',(json.dumps(bundle),'ai-engineering'))
            with Application(data) as app:
                self.assertIn('simon',app.approved())
                self.assertNotIn('person-rss-bruce-schneier',app.approved())
                self.assertEqual(app.plans['person-rss-bruce-schneier']['access'],'public_allowed')
                self.assertTrue(app.con.execute('SELECT 1 FROM cooldowns WHERE service=?',('github',)).fetchone())

    def test_distinct_quotes_from_same_source_are_allowed_and_null_auxiliary_fields_are_safe(self):
        from radar.inference import validate_grounded_output
        ev={'E1':{'text':'No practical threat. Migration is recommended.','url':'https://example.org/a','published_at':None}}
        raw={'executive_summary':'Обзор','claims':[{'kind':'claim','text':'Практическая угроза не показана; миграция рекомендуется.',
            'evidence':[{'evidence_id':'E1','quote':'No practical threat.'},{'evidence_id':'E1','quote':'Migration is recommended.'}]}],
            'experiments':None,'limitations':'This is not an array.'}
        value=validate_grounded_output(json.dumps(raw),ev,language='ru')
        self.assertEqual(value['claims'][0]['evidence_ids'],['E1'])
        self.assertEqual(value['experiments'],[])
        self.assertEqual(value['limitations'],[])
        raw['claims'][0]['evidence'].append(raw['claims'][0]['evidence'][0])
        with self.assertRaises(ValueError):validate_grounded_output(json.dumps(raw),ev,language='ru')

    def test_explicit_publication_links_survive_normalization_as_proposals_only(self):
        import tempfile
        from pathlib import Path
        from radar.core import parse_feed
        from radar.app import Application
        from radar.discovery import proposals
        body=b'<rss><channel><item><title>Original security analysis</title><link>https://example.org/a</link><description><![CDATA[An analysis links <a href="https://unknown.example/paper">original research</a>.]]></description></item></channel></rss>'
        item=parse_feed(body,'fixture')[0]
        self.assertIn('https://unknown.example/paper',item.description)
        with tempfile.TemporaryDirectory() as tmp, Application(Path(tmp)/'data') as app:
            before=app.attempts
            rows=proposals(app,[item])
            self.assertTrue(any(r['url']=='https://unknown.example/paper' and r['state']=='review_required' for r in rows))
            self.assertEqual(app.attempts,before)
            self.assertFalse(app.approved())

    def test_context_pressure_and_output_exhaustion_cannot_be_successful_analysis(self):
        from radar.inference import _call_provider
        for metadata in ({'prompt_eval_count':3500},{'done_reason':'length'}):
            def wire(*args,values=metadata):return 200,{'response':'{}',**values}
            with self.assertRaises(ValueError):_call_provider('local','qwen3.5:4b','synthetic',transport=wire)

    def test_seven_linked_pqc_materials_produce_one_russian_story_with_all_original_links(self):
        from pathlib import Path
        from radar.newspaper import analyze
        fixture=json.loads((Path(__file__).resolve().parents[1]/'evals/newspaper_pqc_fixture.json').read_text())
        self.assertTrue(fixture['synthetic'])
        materials=fixture['materials']
        items=[Item('synthetic',r['url'],r['title'],author=r['author'],description=r['text']+' '+' '.join(r['links'])) for r in materials]
        def run(prompt):
            data=json.loads(prompt.split('\n',1)[1])
            if 'evidence' not in data:
                eid,ev=next(iter(data.items()));row=next(r for r in materials if r['url']==ev['url'])
                return json.dumps({'executive_summary':'Синтетический разбор','claims':[{'text':row['russian'],'kind':'opinion' if '/opinion' in row['url'] else 'claim',
                    'evidence':[{'evidence_id':eid,'quote':row['text']}]}]},ensure_ascii=False)
            paragraphs=[{'text':ev['text'].split('\n')[0],'kind':'claim','evidence':[{'evidence_id':eid,'quote':ev['text'].split('\n')[0]}]} for eid,ev in data['evidence'].items()]
            return json.dumps({'headline':paragraphs[0]['text'],'category':'security','paragraphs':paragraphs},ensure_ascii=False)
        con=sqlite3.connect(':memory:');self.addCleanup(con.close)
        result=analyze(con,items,model='synthetic-fixture',language='ru',run=run,budget=20)
        self.assertEqual(len(result['sections']),1)
        story=result['sections'][0]
        self.assertEqual({s['url'] for s in story['sources']},{r['url'] for r in materials})
        self.assertEqual(story['category'],'security')
        self.assertTrue(result['complete'])

    def test_background_does_not_complete_pending_editorial_work_and_cancel_stops_resumption(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from radar.app import Application
        from radar.background import BackgroundCollection
        from radar.newspaper import AnalysisPending
        with tempfile.TemporaryDirectory() as tmp, Application(Path(tmp)/'data') as app:
            clock=[100000.0]
            worker=BackgroundCollection(app,clock=lambda:clock[0]);self.addCleanup(worker.close)
            with patch('radar.background.collection_jobs.advance',return_value={}),patch.object(Application,'digest',side_effect=AnalysisPending('bounded pass')):
                self.assertTrue(worker.request_digest('ai-engineering','primary'))
                worker.thread.join(5)
                self.assertFalse(worker.busy)
                state,next_at=app.con.execute('SELECT state,next_at FROM collection_jobs').fetchone()
                self.assertEqual(state,'analyzing');self.assertEqual(next_at,clock[0]+60)
                self.assertFalse(worker.tick())
                self.assertFalse(any(e['stage']=='completed' for e in worker.drain()))
                worker.cancel()
                self.assertEqual(app.con.execute('SELECT state FROM collection_jobs').fetchone()[0],'cancelled')

    def test_standard_free_review_contains_publications_not_diagnostic_activity(self):
        import tempfile
        from pathlib import Path
        from radar.app import Application
        with tempfile.TemporaryDirectory() as tmp, Application(Path(tmp)/'data') as app:
            review=app.free_source_review('ai-engineering')
            self.assertTrue(review['channels'])
            self.assertTrue(all(p['adapter_id'] not in ('github_activity','releases') for p in review['channels']))
            self.assertFalse(app.approved())

    def test_shared_subscription_and_homepage_links_do_not_merge_unrelated_stories(self):
        from radar.newspaper import source_groups
        a=Item('fixture','https://example.org/a','Agent memory experiment',description='Original memory experiment. https://publisher.example/feed.xml https://publisher.example/')
        b=Item('fixture','https://example.org/b','Cryptography paper',description='A different cryptography mechanism. https://publisher.example/feed.xml https://publisher.example/')
        self.assertEqual(len(source_groups([a,b])),2)

    def test_approved_general_feed_discovers_author_outside_people_without_new_domain_fetch(self):
        import tempfile
        from pathlib import Path
        from datetime import datetime,timezone
        from radar.app import Application
        from radar.net import Response
        clock=[datetime(2026,12,3,6,tzinfo=timezone.utc).timestamp()];calls=[]
        body=b'<rss><channel><item><title>AI prompt injection security experiment</title><link>https://example.org/unlisted-author</link><author>Unlisted Synthetic Researcher</author><pubDate>2026-12-03T05:00:00Z</pubDate><description>Original agent security experiment explains sandbox limitations. https://new-domain.example/paper</description></item></channel></rss>'
        def wire(url,headers):
            calls.append(url)
            return Response(404,{},b'') if url.endswith('/robots.txt') else Response(200,{'content-type':'application/rss+xml'},body)
        with tempfile.TemporaryDirectory() as tmp, Application(Path(tmp)/'data',transport=wire,now=lambda:clock[0],jitter=lambda:0,sleep=lambda seconds:clock.__setitem__(0,clock[0]+seconds)) as app:
            app.approve('cloudflare-blog-rss')
            result=app.collect_for_digest('ai-engineering')
            self.assertEqual(result['eligible_materials'],1)
            self.assertEqual(app.attempts,2)
            self.assertFalse(any('new-domain.example' in url for url in calls))
            self.assertTrue(app.con.execute("SELECT 1 FROM publication_proposals WHERE url=? AND state='review_required'",('https://new-domain.example/paper',)).fetchone())

    def test_unapproved_available_publications_are_visible_as_coverage_gap(self):
        import tempfile
        from pathlib import Path
        from radar.app import Application
        with tempfile.TemporaryDirectory() as tmp, Application(Path(tmp)/'data') as app:
            article=app.digest('ai-engineering')['article']
            self.assertGreater(article['coverage'].get('awaiting_publication_approval',0),0)
            self.assertTrue(article['coverage']['preliminary'])
            self.assertFalse(app.approved())

    def test_discovery_queue_has_read_only_cli_access_without_network_or_approval(self):
        import tempfile,contextlib,io
        from pathlib import Path
        from radar.cli import main
        with tempfile.TemporaryDirectory() as tmp,contextlib.redirect_stdout(io.StringIO()) as out:
            result=main(['source','discovery-proposals','--data-dir',str(Path(tmp)/'data')])
            self.assertEqual(result,0)
            self.assertEqual(json.loads(out.getvalue()),[])
