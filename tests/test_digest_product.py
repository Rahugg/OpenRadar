from publication_fixture import bsky_body
"""Product-flow checks with dated synthetic observations and mocked Telegram only."""
import json
import re
import socket
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from radar.app import Application
from radar.core import Item
from radar.net import Response
from radar.delivery import _handle_bot_action

NOW=datetime(2026,12,2,12,tzinfo=timezone.utc).timestamp()
TOKEN='123456:SYNTHETIC_digest_token'


class DigestTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.data=Path(self.tmp.name)/'data'
        blocker=patch.object(socket.socket,'connect',side_effect=AssertionError('live network forbidden'))
        blocker.start();self.addCleanup(blocker.stop)

    def app(self,transport=None):
        return Application(self.data,now=lambda:NOW,
                           transport=transport or (lambda *a:self.fail('digest test made an unexpected request')),
                           jitter=lambda:0,sleep=lambda _:None)

    @staticmethod
    def author_source(app):
        return next(i for i,p in app.plans.items() if p['adapter_id']=='bsky_author_feed')

    def seed(self, app, source=None, days=0, title='Agent skills evaluator',url='https://example.org/agent', description='A synthetic evaluator checks exact tool calls against expected results.',author=''):
        source=source or self.author_source(app)
        plan=app.plans[source]
        stamp=datetime.fromtimestamp(NOW-days*86400-600,timezone.utc).isoformat()
        item=Item(plan['record_ids'][0],url,title,stamp,author=author,description=description,
                  channel_provenance=tuple((source,r,r in plan['author_record_ids']) for r in plan['record_ids']))
        app.store.save([item],'Synthetic storage fixture')
        return item

    def test_menu_has_exactly_four_primary_actions_and_separate_settings(self):
        with self.app() as app:
            text,markup=_handle_bot_action(app,'menu',chat_id='42')
            buttons=[b for row in markup['inline_keyboard'] for b in row]
            self.assertEqual([b['text'] for b in buttons],['За последний день','За последнюю неделю','История','Настройки'])
            self.assertIn('AI Engineering',text)
            text,markup=_handle_bot_action(app,'settings',chat_id='42')
            self.assertIn('Настройки',text)
            self.assertTrue(any(b['callback_data']=='people:0' for row in markup['inline_keyboard'] for b in row))

    def test_language_controls_are_independent_and_persist(self):
        from radar.preferences import report_language,ui_language
        with self.app() as app:
            _handle_bot_action(app,'ui-language:en',chat_id='42')
            self.assertEqual(ui_language(app),'en');self.assertEqual(report_language(app,'ai-engineering'),'ru')
            _handle_bot_action(app,'report-language:ru',chat_id='42')
            text,markup=_handle_bot_action(app,'menu',chat_id='42')
            self.assertEqual(markup['inline_keyboard'][0][0]['text'],'Last 24 hours')
        with self.app() as app:self.assertEqual(ui_language(app),'en')

    def test_weekly_uses_all_stored_material_even_if_reported_daily(self):
        with self.app() as app:
            app.approve(self.author_source(app))
            one=self.seed(app);self.seed(app,days=4,url='https://example.org/older');self.seed(app,days=8,url='https://example.org/expired')
            app.con.execute('INSERT INTO reported VALUES (?,?,?)',('ai-engineering',one.identity,'anything'));app.con.commit()
            daily=app.digest('ai-engineering','primary',language='ru')
            weekly=app.digest('ai-engineering','weekly',language='ru')
            self.assertEqual(daily['article']['material_count'],1)
            self.assertEqual(weekly['article']['material_count'],2)
            self.assertEqual(app.attempts,0)
            self.assertIn('предварительный выпуск',weekly['article']['coverage_note'].lower())
            self.assertEqual(app.digest('ai-engineering','weekly',language='ru')['report_id'],weekly['report_id'])

    def test_digest_coverage_distinguishes_preset_records_from_news_materials(self):
        with self.app() as app:
            app.approve(self.author_source(app));self.seed(app)
            total=sum(row['total'] for row in app.preset_coverage('ai-engineering')['registries'].values())
            article=app.digest('ai-engineering','primary',language='ru')['article']
            self.assertEqual(article['coverage']['preset_record_total'],total)
            self.assertIn(f'Записей справочника в пресете: {total}',article['markdown'])
            self.assertIn('это не число статей',article['markdown'].lower())
            self.assertIn('Материалов в этом выпуске: 1',article['markdown'])

    def test_telegram_status_explains_preset_registry_totals_in_russian(self):
        from radar.delivery import _handle_bot_action
        from radar.preferences import set_language
        with self.app() as app:
            set_language(app.con,'telegram','ui_language','ru')
            text,_=_handle_bot_action(app,'doctor',chat_id='42',selected='ai-engineering')
            self.assertIn('это записи, не статьи',text.lower())
            self.assertIn('234',text)
            self.assertIn('101',text)
            self.assertIn('92',text)
            self.assertIn('29',text)

    def test_unapproved_and_cross_radar_material_never_enters_digest(self):
        with self.app() as app:
            self.seed(app)
            self.assertEqual(app.digest('ai-engineering','primary')['article']['material_count'],0)
            app.approve(self.author_source(app));app.create('other','Other',['agent'])
            self.assertEqual(app.digest('other','weekly')['article']['material_count'],0)

    def test_article_quotes_metadata_when_ai_unavailable_and_groups_same_work(self):
        with self.app() as app:
            app.approve(self.author_source(app))
            self.seed(app,description='<script>bad()</script>Original synthetic technical detail.')
            result=app.digest('ai-engineering','primary',language='ru')
            article=result['article']
            self.assertEqual(article['mode'],'extractive')
            self.assertTrue(article['sections'][0]['paragraphs'])
            self.assertIn('Оригинал',article['markdown'])
            self.assertIn('AI-анализ недоступен',article['markdown'])
            self.assertNotIn('Coverage (',article['markdown'])
            self.assertEqual(app.attempts, 0)

    def test_preset_report_instructions_reach_saved_material_analysis(self):
        with self.app() as app:
            app.approve(self.author_source(app))
            self.seed(app)
            app.configure_ai('ai-engineering',mode='openai',model='gpt-5-mini',
                             activate=True,privacy_notice_accepted=True)
            bundle=json.loads(app.con.execute(
                'SELECT bundle FROM radars WHERE id=?',('ai-engineering',)
            ).fetchone()[0])
            bundle['report_template']='Prioritize concrete engineering changes.'
            with app.con:
                app.con.execute('UPDATE radars SET bundle=? WHERE id=?',
                                (json.dumps(bundle),'ai-engineering'))
            prompts=[]
            def provider(url,method,payload,headers):
                prompts.append(payload['input'])
                return 200,{'output_text':json.dumps({
                    'executive_summary':'A synthetic update.','claims':[{'text':'A synthetic update.','kind':'claim','evidence':[{'evidence_id':'E1','quote':next(line for line in payload['input'].splitlines() if line.startswith('[E1]')).split('): ',1)[1]}]}],
                    'implications':[],'limitations':[],'experiments':[],'content_ideas':[],
                })}
            article=app.digest('ai-engineering','primary',language='en',api_key='sk-synthetic',
                               transport=provider)['article']
            self.assertIn('openai',article['mode'])
            self.assertIn('Prioritize concrete engineering changes.',prompts[0])

    def test_empty_local_digest_does_not_create_an_issue_or_call_inference(self):
        from unittest.mock import patch
        from radar.newspaper import EditorialFailure
        with self.app() as app:
            app.configure_ai('ai-engineering',mode='local',model='qwen3.5:4b',activate=True)
            with patch('radar.articles.summarize_with_evidence',side_effect=AssertionError('empty digest must not invoke inference')) as summarize:
                with self.assertRaisesRegex(EditorialFailure,'model_no_eligible_materials'):
                    app.digest('ai-engineering','primary',language='ru')
            self.assertEqual(app.con.execute('SELECT count(*) FROM digest_articles').fetchone()[0],0)
            summarize.assert_not_called()

    def test_digest_trusted_override_renders_and_remains_fixed_across_resume(self):
        from radar.newspaper import AnalysisPending, EditorialFailure

        def model_output(provider, model, prompt, **kwargs):
            request = json.loads(prompt.split('\n', 1)[1])
            evidence_ids = list(request['evidence'])
            answer = {'category': 'research', 'paragraphs': [{
                'text': 'Команда проверила 12 примеров в бенчмарке.',
                'kind': 'claim', 'evidence_ids': evidence_ids,
            }]}
            answer['claims'] = list(answer['paragraphs'])
            answer['limitations'] = []
            answer['unknowns'] = []
            if request['phase'] == 'story' and 'The previous attempt did not pass' not in prompt:
                answer['editorial_override'] = {
                    'reason': 'urgency', 'explanation': 'Модель назначила себе приоритет.'
                }
            return json.dumps(answer, ensure_ascii=False)

        override = {'reason': 'urgency', 'explanation': 'Проверенный срок публикации.'}
        with self.app() as app:
            source = self.author_source(app)
            app.approve(source)
            self.seed(app, title='AI benchmark evaluation',
                      description='The team tested 12 examples in the benchmark.')
            app.configure_ai('ai-engineering', mode='local', model='qwen3.5:4b', activate=True)
            with patch('radar.inference.verify_local_ollama_model', return_value={
                    'model': 'qwen3.5:4b', 'digest': 'synthetic-digest', 'size': 1}), \
                 patch('radar.inference._call_provider', side_effect=model_output):
                default = app.digest('ai-engineering', language='ru', owned_no_cloud=True,
                                     analysis_job_id='override-default')
                section = default['article']['sections'][0]
                self.assertIsNone(section['editorial_override'])
                self.assertNotIn('Редакторский приоритет', default['article']['markdown'])

                story_override = {section['story_id']: override}
                with self.assertRaises(AnalysisPending):
                    app.digest('ai-engineering', language='ru', owned_no_cloud=True,
                               analysis_job_id='override-applied', analysis_budget=1,
                               editorial_overrides=story_override)
                with self.assertRaisesRegex(EditorialFailure, 'editorial_override_changed'):
                    app.digest('ai-engineering', language='ru', owned_no_cloud=True,
                               analysis_job_id='override-applied',
                               editorial_overrides={section['story_id']: {
                                   'reason': 'urgency', 'explanation': 'Изменённое объяснение.'
                               }})
                applied = app.digest('ai-engineering', language='ru', owned_no_cloud=True,
                                     analysis_job_id='override-applied',
                                     editorial_overrides=story_override)
                applied_section = applied['article']['sections'][0]
                self.assertEqual(applied_section['editorial_override'], override)
                self.assertIn('Редакторский приоритет: Проверенный срок публикации.',
                              applied['article']['markdown'])

                resumed = app.digest('ai-engineering', language='ru', owned_no_cloud=True,
                                     analysis_job_id='override-applied',
                                     editorial_overrides=story_override)
                self.assertEqual(resumed['report_id'], applied['report_id'])
                self.assertEqual(app.digest('ai-engineering', language='ru', owned_no_cloud=True,
                                            analysis_job_id='override-applied')['report_id'],
                                 applied['report_id'])
                with self.assertRaisesRegex(EditorialFailure, 'editorial_override_changed'):
                    app.digest('ai-engineering', language='ru', owned_no_cloud=True,
                               analysis_job_id='override-applied', editorial_overrides={
                                   section['story_id']: {'reason': 'urgency',
                                                         'explanation': 'Изменённое объяснение.'}
                               })

    def test_digest_coverage_counts_hn_item_backoff_as_deferred(self):
        with self.app() as app:
            app.duplicate('ai-engineering','hn-fixture')
            app.select_channels('hn-fixture')
            app.approve('hn')
            plan=app.plans['hn']
            with app.con:
                app.con.execute('INSERT INTO fetch_cache VALUES (?,?,?,?,?)',
                    (plan['endpoint'],b'[123]',None,None,NOW+21600))
            item_url='https://hacker-news.firebaseio.com/v0/item/123.json'
            app._state(item_url,'failed',True,'connection_failure')

            article=app.digest('hn-fixture','primary',language='ru')['article']

            self.assertEqual(article['material_count'],0)
            self.assertEqual(article['coverage']['deferred'],1)

    def test_collection_for_digest_fetches_approved_author_and_skips_release_adapter(self):
        source_calls=[]
        author_event={
            'id':'1001','type':'PushEvent','public':True,
            'actor':{'login':'fixture-author'},'repo':{'name':'fixture/project'},
            'created_at':'2026-12-02T11:00:00Z',
            'payload':{'head':'a'*40,'before':'b'*40,'ref':'refs/heads/main'},
        }
        def wire(url,headers):
            source_calls.append(url)
            return Response(200,{'content-type':'application/json'},
                            bsky_body('Agent skills harness experiment. A tested harness checks expected outputs.', '2026-12-02T11:00:00Z'))
        with self.app(transport=wire) as app:
            author=self.author_source(app)
            login='thorstenball.com'
            author_event['actor']['login']=login
            release=next(i for i,p in app.plans.items() if p['adapter_id']=='releases')
            app.approve(author);app.approve(release)

            collected=app.collect_for_digest('ai-engineering')

            self.assertEqual(source_calls,[app.plans[author]['endpoint']])
            self.assertEqual(collected['registered_channels'],len(app.free_source_review('ai-engineering')['channels']))
            self.assertEqual(collected['approved_relevant_channels'],1)
            self.assertEqual(collected['editorially_excluded_channels'],1)
            self.assertEqual(collected['request_count'],1)
            self.assertEqual(collected['current_channels'],1)
            self.assertEqual(collected['eligible_materials'],1)
            self.assertEqual(collected['no_new_publications'],0)
            self.assertEqual(app.con.execute('SELECT count(*) FROM observations').fetchone()[0],1)
            self.assertEqual(app.con.execute('SELECT count(*) FROM reports').fetchone()[0],0)

    def test_release_bots_version_only_and_title_only_items_never_enter_model_input(self):
        with self.app() as app:
            release=next(i for i,p in app.plans.items() if p['adapter_id']=='releases')
            source=self.author_source(app)
            app.approve(release);app.approve(source)
            self.seed(app,source=release,title='Release 0.174.0-alpha.17',
                      description='Release 0.174.0-alpha.17',author='github-actions[bot]')
            self.seed(app,source=source,title='0.174.0-alpha.17')
            self.seed(app,source=source,title='Agent skills evaluator',
                      author='dependabot[bot]')
            with patch('radar.articles.summarize_with_evidence') as summarize:
                article=app.digest('ai-engineering','primary')['article']
            self.assertEqual(article['material_count'],0)
            summarize.assert_not_called()
            self.assertIn('исключены',article['coverage_note'])

    def test_digest_has_no_fixed_seven_material_limit_and_batches_model_inputs(self):
        from radar.inference import extractive_summary
        with self.app() as app:
            source=self.author_source(app)
            app.approve(source)
            for index in range(8):
                self.seed(app,source=source,url=f'https://example.org/agent-{index}',
                          title=f'Agent skills evaluation method {index}')
            batches=[]
            def summarize(con,radar,items,**kwargs):
                batches.append(list(items))
                return extractive_summary(items)
            with patch('radar.articles.summarize_with_evidence',side_effect=summarize):
                article=app.digest('ai-engineering','primary')['article']
            self.assertEqual(article['material_count'],8)
            self.assertEqual(sum(map(len,batches)),8)
            self.assertEqual([len(batch) for batch in batches],[7,1])

    def test_multi_source_claim_is_attached_to_every_cited_material(self):
        with self.app() as app:
            source=self.author_source(app)
            app.approve(source)
            first=self.seed(app,url='https://example.org/failure',
                            title='Agent harness benchmark tool failures')
            second=self.seed(app,url='https://example.org/cost',
                             title='Agent harness benchmark tool costs')
            claim={'evidence_id':'E1','url':first.url,'source_urls':[first.url,second.url],
                   'text':'The sources compare benchmark failures and cost.'}
            result={'mode':'local','fallback_used':False,'claims':[claim]}
            with patch('radar.articles.summarize_with_evidence',return_value=result):
                article=app.digest('ai-engineering','primary')['article']
            self.assertEqual(len(article['sections']),1)
            section=article['sections'][0]
            self.assertEqual({source['url'] for source in section['sources']},
                             {first.url,second.url})
            self.assertEqual(section['paragraphs'],[claim['text']])

    def test_release_heavy_fixture_prefers_original_engineering_articles(self):
        from radar.articles import _saved_items
        from radar.core import ranked_items
        with self.app() as app:
            release=next(i for i,p in app.plans.items() if p['adapter_id']=='releases')
            author=self.author_source(app)
            app.approve(release);app.approve(author)
            rows=[]
            for index in range(15):
                rows.append(Item(
                    app.plans[release]['record_ids'][0],
                    f'https://github.com/fixture/project/releases/tag/v3.2.{index}-beta.1',
                    f'Codex agent skills MCP 3.2.{index}-beta.1',
                    datetime.fromtimestamp(NOW-index,timezone.utc).isoformat(),
                    author='github-actions[bot]',
                    description='Automated beta update for Codex agent skills MCP.',
                    external_id=f'release:{index}',
                    channel_provenance=((release,app.plans[release]['record_ids'][0],False),),
                ))
            for index,(title,author_name) in enumerate((
                ('Agent Skills harness isolation experiment','Matt Pocock'),
                ('Agent Skills harness isolation tests across tools','Simon Willison'),
                ('Context engineering for coding agents','Armin Ronacher'),
            )):
                rows.append(Item(
                    app.plans[author]['record_ids'][0],
                    f'https://example.org/engineering-{index}',
                    title,datetime.fromtimestamp(NOW-100-index,timezone.utc).isoformat(),
                    author=author_name,
                    description='The experiment measures tool-call failures, isolation boundaries, '
                                'and verification cost under a controlled coding-agent workflow.',
                    external_id=f'article:{index}',
                    channel_provenance=((author,app.plans[author]['record_ids'][0],True),),
                ))
            app.store.save(rows,'Synthetic comparison corpus')
            saved,_=_saved_items(app,'ai-engineering',24)
            terms=app.config('ai-engineering')['keywords']+app.config('ai-engineering')['topics']
            baseline=ranked_items(saved,terms,limit=7)
            self.assertEqual(len(baseline),3)

            article=app.digest('ai-engineering','primary')['article']

            self.assertEqual(article['material_count'],3)
            self.assertTrue(all(section['sources'] for section in article['sections']))
            self.assertTrue(any('harness' in section['title'].lower() for section in article['sections']))
            self.assertTrue(all('release' not in section['title'].lower() for section in article['sections']))

    def test_collection_for_digest_reuses_fresh_cache_without_request(self):
        source_calls=[]
        author_event={
            'id':'1001','type':'PullRequestEvent','public':True,
            'actor':{'login':'fixture-author'},'repo':{'name':'fixture/project'},
            'created_at':'2026-12-02T11:00:00Z',
            'payload':{'action':'opened','number':8,'pull_request':{
                'title':'Agent skills evaluation harness','body':'A tested harness checks tool calls against expected outputs.',
            }},
        }
        with self.app(transport=lambda url,headers:source_calls.append(url)) as app:
            source=self.author_source(app)
            login='thorstenball.com'
            author_event['actor']['login']=login
            with app.con:
                app.con.execute('INSERT INTO fetch_cache VALUES (?,?,?,?,?)',
                    (app.plans[source]['endpoint'],bsky_body('Agent skills harness experiment. A tested harness checks expected outputs.', '2026-12-02T11:00:00Z'),'"fixture-etag"',None,NOW+3600))
            app.approve(source)
            collected=app.collect_for_digest('ai-engineering')
            self.assertEqual(source_calls,[])
            self.assertEqual(collected['request_count'],0)
            self.assertEqual(collected['current_channels'],1)
            self.assertEqual(collected['updated_channels'],0)
            self.assertEqual(collected['eligible_materials'],1)
            self.assertEqual(collected['no_new_publications'],0)
            self.assertEqual(app.con.execute('SELECT count(*) FROM observations').fetchone()[0],1)

    def test_rich_html_escapes_external_text_and_fallback_has_semantic_chunks(self):
        from radar.articles import render_html,html_chunks
        with self.app() as app:
            app.approve(self.author_source(app));self.seed(app,title='Agent skills <b>attack</b> & "quote"')
            article=app.digest('ai-engineering','primary')['article']
            rich=render_html(article)
            self.assertIn('<h1>',rich);self.assertIn('<a href="https://example.org/agent">',rich)
            self.assertIn('&lt;b&gt;attack&lt;/b&gt;',rich)
            for chunk in html_chunks(article):
                self.assertNotIn('<h1>',chunk)
                self.assertLessEqual(len(chunk.encode('utf-16-le'))//2,3900)
                self.assertEqual(chunk.count('<a '),chunk.count('</a>'))

    def test_rich_delivery_rejects_once_then_falls_back_no_ambiguous_replay(self):
        from radar.article_delivery import send_article
        calls=[]
        def wire(url,payload,timeout=25):
            method=url.rsplit('/',1)[-1];calls.append((method,payload))
            if method=='sendRichMessage':return 404,b'{"ok":false,"error_code":404}'
            return 200,b'{"ok":true,"result":{"message_id":7}}'
        with self.app() as app:
            app.approve(self.author_source(app));self.seed(app);result=app.digest('ai-engineering','primary')
            send_article(app,result['report_id'],TOKEN,'42',transport=wire)
            self.assertEqual(calls[0][0],'sendRichMessage')
            self.assertTrue(all(p['parse_mode']=='HTML' for m,p in calls[1:]))
            before=len(calls);send_article(app,result['report_id'],TOKEN,'42',transport=wire)
            self.assertEqual(len(calls),before)
            result=app.digest('ai-engineering','weekly')
            def broken(*args,**kwargs):raise OSError('ambiguous network result')
            with self.assertRaises(Exception):send_article(app,result['report_id'],TOKEN,'42',transport=broken)
            before=len(calls);send_article(app,result['report_id'],TOKEN,'42',transport=wire)
            self.assertEqual(len(calls),before)

    def test_worker_prepares_digest_without_network_and_rejects_duplicate_requests(self):
        from radar.background import BackgroundCollection
        def wire(url,headers):
            return Response(200,{'content-type':'application/json'},b'{"feed":[]}')
        with self.app(transport=wire) as app:
            source=self.author_source(app)
            app.approve(source);self.seed(app,source=source)
            worker=BackgroundCollection(app,clock=lambda:NOW);self.addCleanup(worker.close)
            self.assertTrue(worker.request_digest('ai-engineering','weekly',language='ru'))
            worker.thread.join(5);self.assertFalse(worker.busy)
            events=worker.drain();done=events[-1]
            self.assertEqual(done['outcomes'][0]['kind'],'digest')
            report_id=done['outcomes'][0]['report_id']
            self.assertTrue(app.con.execute('SELECT 1 FROM digest_articles WHERE report=?',(report_id,)).fetchone())

    def test_bot_period_click_runs_worker_outside_action_lock_and_sends_article(self):
        from radar.background import BackgroundCollection
        from radar.delivery import run_telegram_bot
        from radar.governor import RunLock
        calls=[];polls=[0]
        def source_wire(url,headers):
            return Response(200,{'content-type':'application/json'},b'{"feed":[]}')
        with self.app(transport=source_wire) as app:
            source=self.author_source(app)
            app.approve(source);self.seed(app,source=source)
            worker=BackgroundCollection(app,clock=lambda:NOW);self.addCleanup(worker.close)
            worker._startup=False
            def wire(url,payload,timeout=25):
                method=url.rsplit('/',1)[-1];calls.append((method,payload))
                if method=='getUpdates':
                    polls[0]+=1
                    if polls[0]==1:
                        result=[{'update_id':i,'callback_query':{'id':str(i),'from':{'id':42},'message':{'chat':{'id':42,'type':'private'}},'data':action}} for i,action in [(1,'digest:day'),(2,'digest:week')]]
                    else:
                        if worker.thread:worker.thread.join(5)
                        result=[]
                elif method=='answerCallbackQuery':result=True
                else:result={'message_id':len(calls)}
                return 200,json.dumps({'ok':True,'result':result}).encode()
            run_telegram_bot(app,token=TOKEN,allowed_chat_id='42',allowed_user_id='42',transport=wire,
                             max_polls=4,poll_timeout=1,sleep=lambda s:None,clock=lambda:NOW,
                             collection=worker,action_lock=lambda:RunLock(app.data/'run.lock'))
            self.assertEqual(app.con.execute('SELECT count(*) FROM digest_articles').fetchone()[0],1)
            self.assertEqual(sum(m=='sendRichMessage' for m,p in calls),1)
            article=next(p['rich_message']['html'] for m,p in calls if m=='sendRichMessage')
            self.assertIn('Agent skills evaluator',article)
            self.assertEqual(app.con.execute('SELECT count(*) FROM attempts').fetchone()[0],1)

    def test_long_emoji_html_uses_safe_chunks_and_explicit_html_preference(self):
        from radar.articles import html_chunks
        from radar.digest_demo import example
        from radar.preferences import set_format,get
        article=example();article['sections'][0]['paragraphs']=['<unsafe> & '+'😀'*4500]
        chunks=html_chunks(article)
        self.assertGreater(len(chunks),1)
        for chunk in chunks:
            self.assertLessEqual(len(chunk.encode('utf-16-le'))//2,3900)
            self.assertNotIn('<unsafe>',chunk)
        with self.app() as app:
            set_format(app.con,'html');self.assertEqual(get(app.con,'telegram','delivery_format'),'html')

    def test_stored_four_day_author_event_is_available_to_weekly_digest(self):
        with self.app() as app:
            ident=next(i for i,p in app.plans.items() if p['adapter_id']=='bsky_author_feed')
            app.approve(ident)
            self.seed(app,source=ident,days=4,title='Agent Skills harness experiment')
            self.assertEqual(app.digest('ai-engineering','primary')['article']['material_count'],0)
            self.assertEqual(app.digest('ai-engineering','weekly')['article']['material_count'],1)

    def test_weekly_groups_project_development_and_preserves_original_links(self):
        with self.app() as app:
            app.approve(self.author_source(app))
            self.seed(app,days=1,title='Codex evaluator implementation',url='https://github.com/fixture/agent/pull/11')
            self.seed(app,days=4,title='Codex evaluator PR',url='https://github.com/fixture/agent/pull/12')
            article=app.digest('ai-engineering','weekly')['article']
            self.assertEqual(len(article['sections']),1)
            self.assertEqual(len(article['sections'][0]['sources']),2)
            self.assertEqual(article['material_count'],2)

    def test_weekly_story_provenance_survives_resume_and_history_reload(self):
        from radar.newspaper import AnalysisPending

        job = 'weekly-story-provenance-restart'

        def model_output(provider, model, prompt, **kwargs):
            request = json.loads(prompt.split('\n', 1)[1])
            evidence = request['evidence']
            text = ' '.join(re.sub(r'https?://\S+', '', row['text'])
                            for row in evidence.values())
            text = ' '.join(text.split()).strip()
            if text and text[-1] not in '.!?':
                text += '.'
            claim = {'text': text, 'kind': 'claim', 'evidence_ids': list(evidence)}
            return json.dumps({'category': 'research', 'paragraphs': [claim],
                               'claims': [claim], 'limitations': [], 'unknowns': []})

        model = {'model': 'qwen3.5:4b', 'digest': 'weekly-story-fixture', 'size': 1}
        with self.app() as app:
            source = self.author_source(app)
            app.approve(source)
            origin = self.seed(app, source=source, title='Agent benchmark evaluation results',
                               url='https://example.org/agent-origin',
                               description='Acme tested Atlas in Paris on October 12 and measured 12 examples.')
            self.seed(app, source=source, title='Agent benchmark follow-up report',
                      url='https://example.org/agent-follow-up',
                      description=f'Acme reported the Atlas test result from Paris on October 12. {origin.url}')
            self.seed(app, source=source, title='Agent storage benchmark evaluation',
                      url='https://example.org/storage-evaluation',
                      description='Beta evaluated Orion storage in Oslo on November 1 and measured 20 examples.')
            app.configure_ai('ai-engineering', mode='local', model='qwen3.5:4b', activate=True)
            with patch('radar.inference.verify_local_ollama_model', return_value=model), \
                 patch('radar.inference._call_provider', side_effect=model_output):
                with self.assertRaises(AnalysisPending):
                    app.digest('ai-engineering', 'weekly', language='en', owned_no_cloud=True,
                               analysis_job_id=job, analysis_budget=1)
            self.assertEqual(app.con.execute('SELECT count(*) FROM digest_articles').fetchone()[0], 0)

        with self.app() as app:
            with patch('radar.inference.verify_local_ollama_model', return_value=model), \
                 patch('radar.inference._call_provider', side_effect=model_output):
                result = app.digest('ai-engineering', 'weekly', language='en', owned_no_cloud=True,
                                    analysis_job_id=job, analysis_budget=10)
            article = result['article']
            self.assertTrue(article['analysis']['complete_corpus_processed'], article['analysis'])
            self.assertEqual(article['material_count'], 3)
            linked = next(section for section in article['sections']
                          if any(source['url'] == origin.url for source in section['sources']))
            self.assertEqual(linked['story_id'], next(
                section['story_id'] for section in article['sections']
                if any(source['url'] == 'https://example.org/agent-follow-up'
                       for source in section['sources'])))
            self.assertEqual({source['url'] for source in linked['sources']},
                             {origin.url, 'https://example.org/agent-follow-up'})
            relations = {source['url']: source for source in linked['sources']}
            self.assertEqual(relations[origin.url]['relation'], 'origin')
            self.assertEqual(relations['https://example.org/agent-follow-up']['relation'],
                             'secondary_report')
            self.assertTrue(relations[origin.url]['common_origin'])
            self.assertTrue(relations['https://example.org/agent-follow-up']['common_origin'])
            evidence = next(value for value in linked['source_evidence'].values()
                            if value['url'] == origin.url)
            self.assertEqual(evidence['channel_provenance'],
                             [list(row) for row in origin.channel_provenance])
            report_id = result['report_id']
            stored = json.loads(app.con.execute(
                'SELECT article FROM digest_articles WHERE report=?', (report_id,)
            ).fetchone()[0])
            self.assertEqual(stored, json.loads(json.dumps(article)))
            history = app.history('ai-engineering')
            self.assertIn(report_id, [row['id'] for row in history])

        with self.app() as app:
            from radar.delivery import _handle_bot_action
            cached = app.digest('ai-engineering', 'weekly', language='en', owned_no_cloud=True,
                                analysis_job_id=job)
            self.assertTrue(cached['cached'])
            self.assertEqual(cached['article'], json.loads(json.dumps(article)))
            rendered, _ = _handle_bot_action(app, f'show:{report_id}', chat_id='42')
            self.assertEqual(rendered, article['markdown'])

    def test_empty_or_demo_data_never_claims_no_real_news_or_full_coverage(self):
        from radar.digest_demo import save
        with self.app() as app:
            before=app.con.execute('SELECT count(*) FROM observations').fetchone()[0]
            result=save(app,'ai-engineering');self.assertTrue(result['article']['fixture'])
            self.assertEqual(app.con.execute('SELECT count(*) FROM observations').fetchone()[0],before)
            article=app.digest('ai-engineering','weekly')['article']
            self.assertEqual(article['material_count'],0)
            self.assertIn('не означает',article['coverage_note'])

    def test_source_policy_change_invalidates_old_bulk_confirmation(self):
        with self.app() as app:
            old=app.people_review('ai-engineering')
            entry=next(p for p in app.reviewed['channels']['entries'] if p['adapter_id']=='bsky_author_feed')
            entry['access']='policy_unknown'
            with self.assertRaises(ValueError):app.approve_people('ai-engineering',old['fingerprint'])

    def test_cli_fixture_digest_executes_with_single_lock(self):
        import contextlib
        import io
        from radar.cli import main
        output=io.StringIO()
        with contextlib.redirect_stdout(output):
            result=main(['digest','--data-dir',str(self.data),'--fixtures','--period','week'])
        self.assertEqual(result,0)
        self.assertIn('ДЕМОНСТРАЦИЯ',output.getvalue())

    def test_fallback_preserves_all_entity_heavy_paragraph_characters(self):
        from radar.articles import html_chunks
        from radar.digest_demo import example
        article=example();article['sections'][0]['paragraphs']=['&'*2100]
        rendered=''.join(html_chunks(article))
        self.assertEqual(rendered.count('&amp;'),2100)

    def test_automatic_tick_waits_until_requested_article_is_delivered(self):
        from radar.delivery import run_telegram_bot
        from radar.article_delivery import enqueue
        delivered=[];polls=[0];test=self
        with self.app() as app:
            app.approve(self.author_source(app));self.seed(app)
            report=app.digest('ai-engineering')['report_id']
            class DueWorker:
                busy=False
                requested=False
                def __init__(self):self.app=app;self.events=[]
                def tick(self):
                    if self.requested:test.assertTrue(delivered,'auto job must not overwrite pending digest')
                    return False
                def drain(self):events=self.events;self.events=[];return events
                def request_digest(self,*args,**kwargs):
                    self.requested=True
                    with app.con:enqueue(app.con,'fixture',report,'42')
                    self.events=[{'stage':'completed','outcomes':[{'kind':'digest','status':'completed','report_id':report,'delivery_id':'fixture'}]}]
                    return True
            worker=DueWorker()
            def wire(url,payload,timeout=25):
                method=url.rsplit('/',1)[-1]
                if method=='getUpdates':
                    polls[0]+=1
                    result=[{'update_id':1,'callback_query':{'id':'one','from':{'id':42},'message':{'chat':{'id':42}},'data':'digest:day'}}] if polls[0]==1 else []
                elif method=='answerCallbackQuery':result=True
                else:
                    if method=='sendRichMessage':delivered.append(payload)
                    result={'message_id':7}
                return 200,json.dumps({'ok':True,'result':result}).encode()
            run_telegram_bot(app,token=TOKEN,allowed_chat_id='42',allowed_user_id='42',transport=wire,max_polls=4,
                             collection=worker,sleep=lambda s:None,clock=lambda:NOW)
            self.assertEqual(len(delivered),1)
