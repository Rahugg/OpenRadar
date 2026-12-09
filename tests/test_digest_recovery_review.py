import json
import sqlite3
import threading
import tempfile
import unittest
from contextlib import closing, contextmanager, redirect_stdout, redirect_stderr
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from radar import editions
from radar.app import Application
from radar.background import BackgroundCollection
from radar.core import Item
from radar.newspaper import AnalysisPending, EditorialFailure
from radar.telegram_progress import ProgressPanel


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.now = 1800000000
        self.app = self.enterContext(Application(Path(directory.name) / 'data', now=lambda: self.now))
        self.app.approve('simon')
        self.app.configure_ai('ai-engineering', mode='local', model='qwen3.5:4b', activate=True)
        self.calls = []
        self.digest_id = 'digest-current'
        self.model_digest = 'one'

    def seed(self, name, text='A technical AI model benchmark tested 12 samples.'):
        from datetime import datetime, timezone
        stamp = datetime.fromtimestamp(self.now - 1, timezone.utc).isoformat()
        self.app.store.save_items([Item('simon', f'https://example.com/{name}', 'AI model benchmark',
                                      published_at=stamp, description=text,
                                      channel_provenance=(('simon','fixture',True),))])

    def wire(self, url, method, payload, headers=None):
        if url.endswith('/tags'):
            return 200, {'models': [{'name': 'qwen3.5:4b', 'digest': self.model_digest, 'size': 1}]}
        if url.endswith('/show'):
            return 200, {'details': {'family': 'qwen'}}
        request = json.loads(payload['prompt'].split('\n', 1)[1]); self.calls.append(request)
        paragraph = {'text': 'Команда провела испытания модели.', 'kind': 'opinion',
                     'evidence_ids': list(request['evidence'])}
        return 200, {'response': json.dumps({'category': 'research', 'paragraphs': [paragraph],
                                             'claims': [paragraph], 'limitations': [], 'unknowns': []})}

    def digest(self, **options):
        return self.app.digest('ai-engineering', analysis_job_id=self.digest_id, transport=self.wire,
                               owned_no_cloud=True, **options)

    def start_pass(self):
        self.seed('a'); self.seed('b')
        with self.assertRaises(AnalysisPending):
            self.digest(analysis_budget=1)
        self.assertEqual(len(self.calls), 1)

    def test_nonfixture_cli_digest_holds_one_lock_and_uses_the_local_provider(self):
        from radar.cli import main
        self.seed('a')
        @contextmanager
        def options(*args,**kwargs):
            yield {'owned_no_cloud':True,'transport':self.wire}
        output=StringIO();errors=StringIO()
        with patch('radar.cli.Application',side_effect=lambda data,**options:Application(data,now=lambda:self.now,**options)), \
                patch('radar.cli.inference_options',side_effect=options),redirect_stdout(output),redirect_stderr(errors):
            status=main(['digest','--data-dir',str(self.app.data),'--format','json'])
        self.assertEqual(status,0,errors.getvalue())
        self.assertEqual(json.loads(output.getvalue())['article']['mode'],'local')
        self.assertEqual([call['phase'] for call in self.calls],['story','overview'])

    def test_normal_cli_reports_work_estimate_before_generation(self):
        from radar.cli import main
        self.seed('a');output=StringIO();errors=StringIO()
        def wire(*args):
            if args[0].endswith('/generate'):
                self.assertIn('В дайджесте: материалов',errors.getvalue())
                self.assertIn('попыток модели для этой задачи: 0 из 60',errors.getvalue())
            return self.wire(*args)
        @contextmanager
        def options(*args,**kwargs):
            yield {'owned_no_cloud':True,'transport':wire}
        with patch('radar.cli.Application',side_effect=lambda data,**options:Application(data,now=lambda:self.now,**options)), \
                patch('radar.cli.inference_options',side_effect=options),redirect_stdout(output),redirect_stderr(errors):
            status=main(['digest','--data-dir',str(self.app.data)])
        self.assertEqual(status,0,errors.getvalue())
        self.assertTrue(self.calls)

    def test_cli_bot_canonicalizes_chat_before_constructing_background_worker(self):
        from radar.cli import main
        self.seed('a');sent=[]
        def run(app,**options):
            worker=options['collection']
            self.assertEqual((options['allowed_chat_id'],worker.delivery_chat),('7','7'))
            self.assertEqual(options['allowed_user_id'],'7')
            self.assertTrue(worker.request_digest('ai-engineering','primary'))
            worker.thread.join(4)
            def notify(url,payload,**kwargs):
                sent.append((url.split('/')[-1],payload['chat_id']))
                return 200,b'{"ok":true,"result":{"message_id":2}}'
            ProgressPanel(worker,'123456:SYNTHETIC_recovery','7',transport=notify,clock=lambda:self.now).refresh()
        @contextmanager
        def ai_options(*args,**kwargs):
            yield {'owned_no_cloud':True,'transport':self.wire}
        with patch('radar.cli.Application',side_effect=lambda data,**options:Application(data,now=lambda:self.now,**options)), \
                patch('radar.cli.load_pairing',return_value=None), \
                patch('radar.cli.CredentialStore.resolve',return_value=('123456:SYNTHETIC_recovery','fixture')), \
                patch('radar.cli.inference_options',side_effect=ai_options), \
                patch('radar.background.collection_jobs.advance',return_value={}), \
                patch('radar.cli.run_telegram_bot',side_effect=run),redirect_stdout(StringIO()):
            self.assertEqual(main(['bot','--data-dir',str(self.app.data),'--chat-id',' 7 ']),0)
        self.assertIn(('sendRichMessage','7'),sent)
        self.assertEqual(self.app.con.execute('SELECT chat FROM collection_job_chats').fetchone(),('7',))

    def test_frozen_job_finishes_without_model_and_excludes_late_items(self):
        self.start_pass()
        attempts_before = self.app.con.execute(
            'SELECT count(*) FROM edition_attempts WHERE job=?', (self.digest_id,)
        ).fetchone()[0]
        self.seed('late', 'The AI research benchmark included different tasks.')
        self.now += 3600 - editions.FINALIZATION_SECONDS
        with patch('radar.articles._saved_items', side_effect=AssertionError('reselected input')):
            result = self.app.digest('ai-engineering', analysis_job_id=self.digest_id)
        self.assertEqual(len(result['article']['sections']), 1)
        self.assertEqual(result['article']['material_count'], 2)
        self.assertEqual(result['article']['analysis']['terminal_reason'], 'deadline')
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.app.con.execute(
            'SELECT count(*) FROM edition_attempts WHERE job=?', (self.digest_id,)
        ).fetchone()[0], attempts_before)
        self.assertEqual(self.digest()['report_id'], result['report_id'])
        self.assertEqual(self.app.con.execute(
            'SELECT count(*) FROM edition_attempts WHERE job=?', (self.digest_id,)
        ).fetchone()[0], attempts_before)
        self.assertEqual(len(self.calls), 1)

    def test_empty_or_filtered_local_corpus_never_creates_report(self):
        for name in ('empty', 'filtered'):
            if name == 'filtered':
                self.seed('noise', 'Release notes: the AI model tools.')
            self.digest_id = name
            with self.assertRaises(EditorialFailure):
                self.digest()
        self.assertFalse(self.calls)
        self.assertEqual(self.app.con.execute('SELECT count(*) FROM reports').fetchone()[0], 0)

    def test_local_model_preflight_failure_saves_idempotent_source_excerpt(self):
        from radar import inference
        self.seed('unavailable')
        with patch.object(inference, 'verify_local_ollama_model', side_effect=OSError('local offline')) as verify, \
             patch.object(inference, '_call_provider', side_effect=AssertionError('provider fallback attempted')) as call:
            first = self.digest()
            second = self.digest()
        verify.assert_called_once()
        call.assert_not_called()
        self.assertEqual(first['report_id'], second['report_id'])
        article = first['article']
        self.assertEqual(article['mode'], 'extractive')
        self.assertEqual(article['editorial_status'], 'partial')
        self.assertEqual(article['analysis']['terminal_reason'], 'local_model_verification_failed')
        self.assertIn('Выдержка из источника без AI-анализа', article['markdown'])
        self.assertIn('https://example.com/unavailable', article['markdown'])
        self.assertIn('local_model_verification_failed', [row['reason'] for row in article['analysis']['omissions']])
        self.assertEqual(article['analysis']['batches'][0]['validation'], 'not_run')
        self.assertEqual(self.app.con.execute('SELECT count(*) FROM reports').fetchone()[0], 1)
        self.assertEqual(self.app.con.execute('SELECT count(*) FROM edition_attempts').fetchone()[0], 0)
        with self.assertRaisesRegex(EditorialFailure, 'edition_model_profile_mismatch'):
            self.digest(analysis_expected_model='qwen3.5:4b@fixture')
        verify.assert_called_once()

    def test_local_story_failures_with_no_checked_units_save_excerpts_and_keep_omissions(self):
        from radar import inference
        self.seed('broken', 'A synthetic AI benchmark tested 12 samples and recorded accuracy.')
        with patch.object(inference, 'verify_local_ollama_model', return_value={'digest': 'fixture'}), \
             patch.object(inference, '_call_provider', return_value='{invalid json') as provider:
            result = self.digest()
            retry = self.digest()
        self.assertEqual(provider.call_count, 2)
        self.assertTrue(all(call.args[0] == 'local' for call in provider.call_args_list))
        self.assertEqual(result['report_id'], retry['report_id'])
        article = result['article']
        self.assertEqual(article['mode'], 'extractive')
        self.assertEqual(article['analysis']['attempts_total'], 2)
        self.assertEqual(article['analysis']['batches'][0]['validation'], 'failed')
        self.assertEqual(article['analysis']['batches'][0]['fallback_reason'], 'model_invalid_json')
        self.assertEqual(len(article['sections']), 1)
        self.assertIn('synthetic AI benchmark tested 12 samples', article['sections'][0]['paragraphs'][0])
        self.assertIn('https://example.com/broken', article['markdown'])
        self.assertIn('model_invalid_json', [row['reason'] for row in article['analysis']['omissions']])
        self.assertIn(article['sections'][0]['story_id'],
                      [row['story_id'] for omission in article['analysis']['omissions']
                       for row in omission.get('story_parts', [])])

    def test_resume_rejects_switch_of_provider_or_current_approval(self):
        self.start_pass()
        self.app.configure_ai('ai-engineering', mode='none')
        with self.assertRaises(EditorialFailure):
            self.digest()
        self.app.configure_ai('ai-engineering', mode='local', model='qwen3.5:4b', activate=True)
        self.app.disable('simon')
        with self.assertRaises(EditorialFailure):
            self.digest()
        self.assertEqual(len(self.calls), 1)

    def test_new_requests_verify_digest_and_continuations_reject_digest_changes(self):
        self.start_pass()
        self.model_digest = 'two'
        with self.assertRaises(EditorialFailure):
            self.digest()
        first = self.app.digest('ai-engineering', transport=self.wire, owned_no_cloud=True)
        self.model_digest = 'three'
        second = self.app.digest('ai-engineering', transport=self.wire, owned_no_cloud=True)
        self.assertNotEqual(first['report_id'], second['report_id'])
        self.assertEqual(second['article']['analysis']['model_digest'], 'three')

    def test_recover_known_unsent_outbox_without_completion_event(self):
        self.seed('a')
        result = self.digest(delivery_job_id='delivery', delivery_chat='7')
        worker = BackgroundCollection(self.app, clock=lambda: self.now)
        self.addCleanup(worker.close)
        calls = []
        def wire(url, payload, **options):
            calls.append(url.split('/')[-1]); return 200, b'{"ok":true,"result":{"message_id":42}}'
        panel = ProgressPanel(worker,'123456:SYNTHETIC_recovery','7',transport=wire,clock=lambda: self.now)
        wrong_chat = ProgressPanel(worker,'123456:SYNTHETIC_recovery','8',transport=wire,clock=lambda: self.now)
        wrong_chat.refresh(); self.assertFalse(calls)
        self.assertTrue(panel.pending_delivery)
        panel.refresh()
        self.assertEqual(calls.count('sendRichMessage'), 1)
        new_panel = ProgressPanel(worker,'123456:SYNTHETIC_recovery','7',transport=wire,clock=lambda: self.now)
        new_panel.refresh(); self.assertEqual(calls.count('sendRichMessage'), 1)
        self.assertEqual(self.app.con.execute('SELECT status FROM digest_delivery_outbox WHERE report=?',
                                              (result['report_id'],)).fetchone(), ('confirmed',))

    def test_cancel_during_pending_pass_does_not_requeue(self):
        worker = BackgroundCollection(self.app, clock=lambda: self.now)
        self.addCleanup(worker.close)
        def pending(*args, **kwargs):
            worker.cancel()
            raise AnalysisPending('pause boundary')
        with patch('radar.background.collection_jobs.advance', return_value={}), patch.object(Application,'digest', side_effect=pending):
            worker.request_digest('ai-engineering','primary')
            worker.thread.join(4)
        self.assertEqual(self.app.con.execute('SELECT state FROM collection_jobs').fetchone(), ('cancelled',))

    def test_cancelling_during_fourth_generation_persists_cancelled_state(self):
        for suffix in 'abcde':self.seed(suffix)
        def wire(*args):
            result=self.wire(*args)
            if args[0].endswith('/generate') and len(self.calls)==4:
                worker.cancel()
            return result
        @contextmanager
        def options(*args):
            yield {'owned_no_cloud':True,'transport':wire}
        worker=BackgroundCollection(self.app,ai_context=options,clock=lambda:self.now)
        self.addCleanup(worker.close)
        with patch('radar.background.collection_jobs.advance',return_value={}):
            worker.request_digest('ai-engineering','primary')
            worker.thread.join(4)
        self.assertEqual(len(self.calls),4)
        self.assertEqual(self.app.con.execute('SELECT state,next_at FROM collection_jobs').fetchone(),('cancelled',None))
        self.assertEqual(self.app.con.execute('SELECT count(*) FROM digest_delivery_outbox').fetchone()[0],0)
        self.assertEqual(self.app.con.execute('SELECT code FROM edition_attempts WHERE number=4').fetchone(),('cancelled',))

    def test_background_cooling_clamps_and_resume_skips_collection_and_model_context(self):
        from radar import collection_jobs
        from radar.articles import begin_analysis
        self.seed('a');self.seed('b')
        collection_jobs.initialize(self.app.con)
        collection_jobs.create(self.app,'border','ai-engineering','primary','ru')
        initial=self.now
        begin_analysis(self.app,'border','ai-engineering','primary',language='ru',deadline=initial+45)
        contexts=[]
        def wire(*args):
            result=self.wire(*args)
            if args[0].endswith('/generate'):self.now+=20
            return result
        @contextmanager
        def ai_context(*args):
            contexts.append(True)
            yield {'owned_no_cloud':True,'transport':wire,'analysis_budget':1}
        worker=BackgroundCollection(self.app,ai_context=ai_context,clock=lambda:self.now)
        self.addCleanup(worker.close)
        with patch('radar.background.collection_jobs.advance',side_effect=AssertionError('collection was revisited')):
            worker._run_digest('ai-engineering','primary','ru','border')
            state,wake=self.app.con.execute('SELECT state,next_at FROM collection_jobs').fetchone()
            self.assertEqual((state,wake),('analyzing',initial+30))
            self.now=wake
            worker._run_digest('ai-engineering','primary','ru','border')
        self.assertEqual(len(contexts),1)
        self.assertEqual(len(self.calls),1)
        state,report=self.app.con.execute('SELECT state,report FROM collection_jobs').fetchone()
        self.assertEqual(state,'completed')
        article=json.loads(self.app.con.execute('SELECT article FROM digest_articles WHERE report=?',(report,)).fetchone()[0])
        self.assertTrue(article['coverage']['editorial_incomplete'])

    def test_one_malformed_local_response_does_not_discard_other_valid_stories(self):
        self.seed('a');self.seed('b');self.seed('c')
        def wire(url,method,payload,headers=None):
            if url.endswith('/generate'):
                data=json.loads(payload['prompt'].split('\n',1)[1])
                if {v['url'] for v in data['evidence'].values()} == {'https://example.com/b'}:
                    return 200, []
            return self.wire(url,method,payload,headers)
        def prepare():
            return self.app.digest('ai-engineering',analysis_job_id=self.digest_id,transport=wire,owned_no_cloud=True)
        with self.assertRaises(AnalysisPending):
            prepare()
        article=prepare()['article']
        self.assertEqual({story['sources'][0]['url'] for story in article['sections']},
                         {'https://example.com/a','https://example.com/c'})
        self.assertEqual(article['analysis']['omissions'][0]['reason'],'model_output_invalid')

    def test_recovery_preserves_pending_delivery_without_resend(self):
        self.seed('a')
        result=self.digest(delivery_job_id='uncertain',delivery_chat='7')
        report=result['report_id']
        with self.app.con:
            self.app.con.execute('INSERT INTO article_delivery VALUES (?,?,?,?,?,NULL)',
                                 (report,'7:uncertain',-1,'pending','sendRichMessage'))
        worker=BackgroundCollection(self.app,clock=lambda:self.now)
        self.addCleanup(worker.close)
        calls=[]
        def wire(url,payload,**options):
            calls.append(url.split('/')[-1]);return 200,b'{"ok":true,"result":{"message_id":11}}'
        panel=ProgressPanel(worker,'123456:SYNTHETIC_recovery','7',transport=wire,clock=lambda:self.now)
        panel.refresh()
        self.assertNotIn('sendRichMessage',calls)
        self.assertFalse(panel.pending_delivery)
        self.assertEqual(self.app.con.execute('SELECT status FROM digest_delivery_outbox WHERE report=?',
                                              (report,)).fetchone(),('pending',))

    def test_recovered_generating_job_does_not_publish_to_a_new_chat(self):
        from radar import collection_jobs
        self.seed('a')
        collection_jobs.initialize(self.app.con)
        collection_jobs.create(self.app,self.digest_id,'ai-engineering','primary','ru')
        result=self.digest(delivery_job_id=self.digest_id,delivery_chat='7')
        collection_jobs.state(self.app,self.digest_id,'generating')
        new_worker=BackgroundCollection(self.app,clock=lambda:self.now,delivery_chat='8')
        self.addCleanup(new_worker.close)
        new_worker._run_digest('ai-engineering','primary','ru',self.digest_id)
        calls=[]
        def wire(url,payload,**options):
            calls.append(url.split('/')[-1]);return 200,b'{"ok":true,"result":{"message_id":11}}'
        panel=ProgressPanel(new_worker,'123456:SYNTHETIC_recovery','8',transport=wire,clock=lambda:self.now)
        panel.refresh()
        self.assertNotIn('sendRichMessage',calls)
        self.assertFalse(panel.pending_delivery)
        self.assertEqual(self.app.con.execute('SELECT chat,status FROM digest_delivery_outbox WHERE report=?',
                                              (result['report_id'],)).fetchone(),('7','unsent'))

    def test_cooling_job_keeps_original_recipient_after_restart_before_first_save(self):
        worker,due=self.setup_cooling_job()
        worker.close()
        self.now=due
        done=threading.Event()
        emit=BackgroundCollection._emit
        def notify(instance,stage,**values):
            emit(instance,stage,**values)
            if stage=='completed':done.set()
        with patch.object(BackgroundCollection,'_emit',notify):
            restarted=BackgroundCollection(self.app,clock=lambda:self.now,delivery_chat='8')
            self.addCleanup(restarted.close)
            self.assertTrue(done.wait(1),'Frozen cooldown did not restart without polling')
        self.assertEqual(self.app.con.execute('SELECT chat,status FROM digest_delivery_outbox WHERE job=?',
                                              ('cooling',)).fetchone(),('7','unsent'))
        self.assertEqual(len(self.calls),1)

    def test_idle_cancellation_withdraws_unhanded_report(self):
        from radar import collection_jobs
        self.seed('a')
        worker=BackgroundCollection(self.app,clock=lambda:self.now,delivery_chat='7')
        self.addCleanup(worker.close)
        collection_jobs.create(self.app,self.digest_id,'ai-engineering','primary','ru',chat='7')
        self.digest(delivery_job_id=self.digest_id,delivery_chat='7')
        collection_jobs.state(self.app,self.digest_id,'generating')
        worker.cancel()
        self.assertEqual(self.app.con.execute('SELECT status FROM digest_delivery_outbox').fetchone(),('cancelled',))
        self.assertEqual(self.app.con.execute('SELECT state FROM collection_jobs').fetchone(),('cancelled',))

    def test_pending_html_cannot_be_replayed_as_rich_after_format_change(self):
        from radar.article_delivery import send_article
        self.seed('a')
        report=self.digest()['report_id']
        for status in ('confirmed','pending','unknown'):
            with self.subTest(status=status):
                delivery=f'format-change-{status}'
                with self.app.con:
                    self.app.con.execute('INSERT OR REPLACE INTO article_delivery VALUES (?,?,?,?,?,NULL)',
                                         (report,'7:'+delivery,0,status,'sendMessage'))
                def wire(url,payload,**opts):
                    self.fail('Switched format or resent a previously delivered part')
                self.assertEqual(send_article(self.app,report,'123456:SYNTHETIC_recovery','7',
                                              transport=wire,delivery_id=delivery),status)

    def setup_cooling_job(self):
        from radar import collection_jobs
        from radar.articles import begin_analysis
        self.seed('a');self.seed('b')
        collection_jobs.initialize(self.app.con)
        collection_jobs.create(self.app,'cooling','ai-engineering','primary','ru',chat='7')
        begin_analysis(self.app,'cooling','ai-engineering','primary',language='ru',deadline=self.now+45)
        def model(*args):
            response=self.wire(*args)
            if args[0].endswith('/generate'):self.now+=20
            return response
        @contextmanager
        def options(*args):
            yield {'owned_no_cloud':True,'transport':model,'analysis_budget':1}
        worker=BackgroundCollection(self.app,clock=lambda:self.now,ai_context=options,delivery_chat='7')
        worker._startup=False
        self.addCleanup(worker.close)
        worker._run_digest('ai-engineering','primary','ru','cooling')
        _,due=self.app.con.execute('SELECT state,next_at FROM collection_jobs WHERE id=?',('cooling',)).fetchone()
        return worker,due

    def test_cooling_finalizes_while_telegram_remains_in_get_updates(self):
        from radar.delivery import run_telegram_bot
        complete=threading.Event()
        original_timer=threading.Timer
        def accelerated_timer(delay, callback, args=None):
            return original_timer(min(.025,delay),callback,args=args)
        with patch('radar.background.threading.Timer',side_effect=accelerated_timer):
            worker,due=self.setup_cooling_job()
            notify=worker._emit
            def emitted(stage, **values):
                notify(stage,**values)
                if stage=='completed':complete.set()
            worker._emit=emitted
            def telegram(url,payload,**options):
                if url.endswith('/getUpdates'):
                    self.now=due
                    self.assertTrue(complete.wait(1),'Partial save waited for the Telegram poll to return')
                    return 200,b'{"ok":true,"result":[]}'
                return 200,b'{"ok":true,"result":{"message_id":11}}'
            run_telegram_bot(self.app,token='123456:SYNTHETIC_recovery',allowed_chat_id='7',allowed_user_id='7',
                             collection=worker,transport=telegram,poll_timeout=50,max_polls=1,clock=lambda:self.now)
        self.assertEqual(len(self.calls),1)
        self.assertEqual(self.app.con.execute('SELECT state FROM collection_jobs WHERE id=?',('cooling',)).fetchone(),('completed',))

    def test_idle_stop_callback_cancels_cooling_job(self):
        from radar.delivery import run_telegram_bot
        worker,due=self.setup_cooling_job()
        def telegram(url,payload,**options):
            if url.endswith('/getUpdates'):
                update={'update_id':1,'callback_query':{'id':'one','data':'cancel-task','from':{'id':7},
                                                        'message':{'chat':{'id':7,'type':'private'}}}}
                return 200,json.dumps({'ok':True,'result':[update]}).encode()
            return 200,b'{"ok":true,"result":{"message_id":11}}'
        run_telegram_bot(self.app,token='123456:SYNTHETIC_recovery',allowed_chat_id='7',allowed_user_id='7',
                         collection=worker,transport=telegram,max_polls=1,clock=lambda:self.now)
        self.assertEqual(self.app.con.execute('SELECT state,next_at FROM collection_jobs WHERE id=?',('cooling',)).fetchone(),
                         ('cancelled',None))
        self.now=due
        self.assertFalse(worker.tick())
        self.assertEqual(len(self.calls),1)

    def test_telegram_status_keeps_preflight_estimate_after_generation_starts(self):
        worker,_=self.setup_cooling_job()
        events=worker.drain()
        estimate=next(event['estimate'] for event in events if event['stage']=='preflight')
        self.assertEqual(estimate['story_units'],2)
        self.assertEqual(estimate['attempts_total'],0)
        for event in events:worker._events.put(event)
        texts=[]
        def telegram(url,payload,**options):
            texts.append(payload['text']);return 200,b'{"ok":true,"result":{"message_id":11}}'
        panel=ProgressPanel(worker,'123456:SYNTHETIC_recovery','7',transport=telegram,clock=lambda:self.now)
        panel.refresh()
        self.assertTrue(any('В дайджесте: материалов' in text or 'Digest input:' in text for text in texts))

    def test_daily_cutoff_save_runs_while_weekly_generation_holds_installation_lock(self):
        done=threading.Event();weekly_started=threading.Event();release=threading.Event()
        original_timer=threading.Timer
        def accelerated(delay,callback,args=None):
            return original_timer(min(.025,delay),callback,args=args)
        with patch('radar.background.threading.Timer',side_effect=accelerated), \
                patch('radar.background.collection_jobs.advance',return_value={}):
            worker,due=self.setup_cooling_job()
            emit=worker._emit
            def notify(stage,**values):
                emit(stage,**values)
                if stage=='completed' and any(o.get('delivery_id')=='cooling' for o in values.get('outcomes',[])):
                    done.set()
            worker._emit=notify
            def wire(*args):
                if args[0].endswith('/generate'):
                    weekly_started.set();release.wait(3)
                return self.wire(*args)
            @contextmanager
            def options(*args):
                yield {'owned_no_cloud':True,'transport':wire,'analysis_budget':1}
            worker.ai_context=options
            self.assertTrue(worker.request_digest('ai-engineering','weekly'))
            try:
                self.assertTrue(weekly_started.wait(1))
                self.now=due
                self.assertTrue(done.wait(1),'Daily finalization waited for a weekly generation')
                self.assertTrue(worker.busy)
            finally:
                release.set();worker.thread.join(4)
        state,report=self.app.con.execute('SELECT state,report FROM collection_jobs WHERE id=?',('cooling',)).fetchone()
        self.assertEqual(state,'completed')
        self.assertIsNotNone(report)

    def test_daily_cutoff_save_runs_while_external_installation_lock_is_held(self):
        from radar.governor import RunLock
        saved=threading.Event();timer=threading.Timer
        def accelerated(delay,callback,args=None):return timer(min(.025,delay),callback,args=args)
        with patch('radar.background.threading.Timer',side_effect=accelerated):
            worker,due=self.setup_cooling_job()
            emit=worker._emit
            def notify(stage,**values):
                emit(stage,**values)
                if stage=='completed':saved.set()
            worker._emit=notify
            with RunLock(self.app.data/'run.lock'):
                self.now=due
                self.assertTrue(saved.wait(1),'Deadline save waited for release of the source/model installation lock')
        self.assertEqual(len(self.calls),1)

    def test_same_job_late_model_result_cannot_change_saved_partial_or_dispatch_again(self):
        from datetime import datetime
        ready=threading.Event();release=threading.Event();saved=threading.Event()
        self.seed('a');self.seed('b');self.seed('c')
        sent_generations=[]
        def wire(*args):
            response=self.wire(*args)
            if args[0].endswith('/generate'):
                sent_generations.append(True)
                if len(sent_generations)==2:
                    ready.set();release.wait(4)
            return response
        @contextmanager
        def options(*args):
            yield {'owned_no_cloud':True,'transport':wire}
        original_timer=threading.Timer
        def accelerated(delay,callback,args=None):return original_timer(min(.025,delay),callback,args=args)
        with patch('radar.background.threading.Timer',side_effect=accelerated), \
                patch('radar.background.collection_jobs.advance',return_value={}):
            worker=BackgroundCollection(self.app,clock=lambda:self.now,ai_context=options,delivery_chat='7')
            self.addCleanup(worker.close)
            emit=worker._emit
            def notify(stage,**values):
                emit(stage,**values)
                if stage=='completed':saved.set()
            worker._emit=notify
            self.assertTrue(worker.request_digest('ai-engineering','primary'))
            try:
                self.assertTrue(ready.wait(2))
                job=self.app.con.execute('SELECT id FROM collection_jobs').fetchone()[0]
                frozen=editions.lookup(self.app.con,job)
                self.now=frozen['deadline']-editions.FINALIZATION_SECONDS
                self.assertTrue(saved.wait(2),'Same-job finalization waited for its expired model call')
                report,encoded=self.app.con.execute('SELECT report,article FROM digest_articles').fetchone()
                article=json.loads(encoded)
                self.assertLess(datetime.fromisoformat(article['generated_at']).timestamp(),frozen['deadline'])
                self.assertEqual(len(article['sections']),1)
            finally:
                release.set();worker.thread.join(4)
        self.assertEqual(self.app.con.execute('SELECT report,article FROM digest_articles').fetchall(),[(report,encoded)])
        self.assertEqual(self.app.con.execute('SELECT report,chat FROM digest_delivery_outbox').fetchall(),[(report,'7')])
        self.assertEqual(self.app.con.execute('SELECT status FROM edition_attempts ORDER BY number').fetchall(),
                         [('checked',),('failed',)])
        self.assertEqual(len(sent_generations),2)

    def test_deadline_finalizer_rechecks_current_approval_without_recollecting(self):
        from radar.articles import finalize_due
        worker,due=self.setup_cooling_job()
        worker.close()
        self.app.disable('simon')
        self.now=due
        with self.assertRaisesRegex(EditorialFailure,'edition_approval_changed'):
            finalize_due(self.app.con,'cooling',now=lambda:self.now)
        self.assertEqual(self.app.con.execute('SELECT count(*) FROM digest_articles').fetchone()[0],0)
        self.assertEqual(self.app.con.execute('SELECT count(*) FROM digest_delivery_outbox').fetchone()[0],0)
        self.assertEqual(self.app.con.execute('SELECT status FROM edition_attempts').fetchall(),[('checked',)])

    def test_active_stop_before_cutoff_is_durable_before_late_model_returns(self):
        self._stop_blocked_digest(during_render=False)

    def test_active_stop_during_finalizer_render_wins_commit_admission(self):
        self._stop_blocked_digest(during_render=True)

    def _stop_blocked_digest(self, *, during_render):
        from radar import articles
        ready=threading.Event();release=threading.Event();rendering=threading.Event();save_release=threading.Event()
        self.seed('a');self.seed('b');self.seed('c')
        def wire(*args):
            result=self.wire(*args)
            if args[0].endswith('/generate') and len(self.calls)==2:
                ready.set();release.wait(5)
            return result
        @contextmanager
        def options(*args):
            yield {'owned_no_cloud':True,'transport':wire}
        build=articles._build_article
        def paused_build(*args,**kwargs):
            result=build(*args,**kwargs)
            rendering.set();save_release.wait(5)
            return result
        worker=BackgroundCollection(self.app,clock=lambda:self.now,ai_context=options,delivery_chat='7')
        self.addCleanup(worker.close)
        finalizer=None
        with patch('radar.background.collection_jobs.advance',return_value={}), \
                patch.object(worker,'_arm_resume'),patch.object(articles,'_build_article',side_effect=paused_build):
            self.assertTrue(worker.request_digest('ai-engineering','primary'))
            try:
                self.assertTrue(ready.wait(2))
                job=self.app.con.execute('SELECT id FROM collection_jobs').fetchone()[0]
                frozen=editions.lookup(self.app.con,job)
                if during_render:
                    self.now=frozen['deadline']-editions.FINALIZATION_SECONDS
                    finalizer=threading.Thread(target=worker._finalize_at_deadline,args=(job,'ai-engineering',frozen['deadline']))
                    finalizer.start()
                    self.assertTrue(rendering.wait(2))
                worker.cancel()
                self.assertEqual(self.app.con.execute('SELECT state,next_at FROM collection_jobs WHERE id=?',(job,)).fetchone(),
                                 ('cancelled',None))
                self.now=frozen['deadline']-editions.FINALIZATION_SECONDS
                if not during_render:
                    self.assertIsNone(articles.finalize_due(self.app.con,job,now=lambda:self.now))
            finally:
                save_release.set()
                if finalizer is not None:finalizer.join(3)
                release.set();worker.thread.join(4)
        self.assertEqual(self.app.con.execute('SELECT state FROM collection_jobs WHERE id=?',(job,)).fetchone(),('cancelled',))
        self.assertEqual(self.app.con.execute('SELECT count(*) FROM digest_articles').fetchone()[0],0)
        self.assertEqual(self.app.con.execute('SELECT count(*) FROM digest_delivery_outbox').fetchone()[0],0)
        self.assertEqual(len(self.calls),2)

    def test_stop_active_weekly_leaves_unrelated_daily_finalizer_eligible(self):
        from radar.articles import finalize_due
        ready=threading.Event();release=threading.Event()
        with patch('radar.background.collection_jobs.advance',return_value={}):
            worker,due=self.setup_cooling_job()
            def wire(*args):
                if args[0].endswith('/generate'):
                    ready.set();release.wait(5)
                return self.wire(*args)
            @contextmanager
            def options(*args):
                yield {'owned_no_cloud':True,'transport':wire}
            worker.ai_context=options
            with patch.object(worker,'_arm_resume'):
                self.assertTrue(worker.request_digest('ai-engineering','weekly'))
                try:
                    self.assertTrue(ready.wait(2))
                    worker.cancel()
                    self.assertEqual(self.app.con.execute("SELECT state FROM collection_jobs WHERE period='weekly'").fetchone(),('cancelled',))
                    self.now=due
                    result=finalize_due(self.app.con,'cooling',now=lambda:self.now)
                    self.assertIsNotNone(result)
                finally:
                    release.set();worker.thread.join(4)
        self.assertEqual(self.app.con.execute("SELECT state FROM collection_jobs WHERE id='cooling'").fetchone(),('completed',))
        self.assertEqual(self.app.con.execute('SELECT job,status FROM digest_delivery_outbox').fetchall(),[('cooling','unsent')])

    def test_stop_keeps_weekly_target_when_worker_exits_between_observations(self):
        from radar import collection_jobs
        from radar.articles import finalize_due
        worker,due=self.setup_cooling_job()
        collection_jobs.create(self.app,'active-weekly','ai-engineering','weekly','ru',chat='7')
        collection_jobs.state(self.app,'active-weekly','analyzing')
        worker._active_digest_job='active-weekly'
        worker._arm_resume('active-weekly',self.now+100,self.now+120)
        daily_timer=worker._resume_timers['cooling']
        with patch.object(worker,'thread') as thread:
            # The worker can exit without taking the dispatch lock.
            thread.is_alive.side_effect=[True,False]
            worker.cancel()
            self.assertEqual(self.app.con.execute("SELECT state,next_at FROM collection_jobs WHERE id='cooling'").fetchone(),
                             ('analyzing',due))
            thread.is_alive.assert_called_once_with()
        self.assertEqual(self.app.con.execute("SELECT state FROM collection_jobs WHERE id='active-weekly'").fetchone(),
                         ('cancelled',))
        self.assertIs(worker._resume_timers['cooling'],daily_timer)
        self.assertNotIn('active-weekly',worker._resume_timers)
        self.now=due
        self.assertIsNotNone(finalize_due(self.app.con,'cooling',now=lambda:self.now))
        self.assertEqual(self.app.con.execute("SELECT state FROM collection_jobs WHERE id='cooling'").fetchone(),('completed',))
        self.assertEqual(self.app.con.execute('SELECT job,status FROM digest_delivery_outbox').fetchall(),[('cooling','unsent')])
        self.assertEqual(len(self.calls),1)

    def test_cancellation_writer_transaction_blocks_stale_finalizer_admission(self):
        from radar import articles
        worker,due=self.setup_cooling_job()
        worker.close()
        self.now=due
        writing=threading.Event();release=threading.Event();read_active=threading.Event()
        results=[];errors=[]
        connect=sqlite3.connect
        class PausedCancellation(sqlite3.Connection):
            def execute(self, sql, parameters=()):
                result=super().execute(sql,parameters)
                if sql.startswith("UPDATE collection_jobs SET state='cancelled'"):
                    writing.set();release.wait(3)
                return result
        def cancel():
            try:worker._cancel_jobs('cooling')
            except Exception as exc:errors.append(exc)
        permissions=articles._deadline_permissions
        def observe_read(con,job,frozen):
            result=permissions(con,job,frozen)
            if result and not con.in_transaction:read_active.set()
            return result
        def finalize():
            try:
                with closing(connect(self.app.store.path)) as con:
                    results.append(articles.finalize_due(con,'cooling',now=lambda:self.now))
            except Exception as exc:errors.append(exc)
        with patch('radar.background.sqlite3.connect',side_effect=lambda *a,**k:connect(*a,**k,factory=PausedCancellation)), \
                patch.object(articles,'_deadline_permissions',side_effect=observe_read):
            stop_thread=threading.Thread(target=cancel)
            save_thread=threading.Thread(target=finalize)
            stop_thread.start()
            try:
                self.assertTrue(writing.wait(2))
                save_thread.start()
                self.assertTrue(read_active.wait(2),'Finalizer must see the pre-commit active state')
            finally:
                release.set();stop_thread.join(4)
                if save_thread.ident is not None:save_thread.join(4)
        self.assertFalse(errors)
        self.assertEqual(results,[None])
        self.assertEqual(self.app.con.execute("SELECT state FROM collection_jobs WHERE id='cooling'").fetchone(),('cancelled',))
        self.assertEqual(self.app.con.execute('SELECT count(*) FROM digest_articles').fetchone()[0],0)
        self.assertEqual(self.app.con.execute('SELECT count(*) FROM digest_delivery_outbox').fetchone()[0],0)

    def test_stop_after_finalizer_commit_keeps_terminal_report_and_withdraws_unsent_outbox(self):
        from radar.articles import finalize_due
        worker,due=self.setup_cooling_job()
        worker.close();self.now=due
        result=finalize_due(self.app.con,'cooling',now=lambda:self.now)
        before=self.app.con.execute('SELECT report,article FROM digest_articles').fetchall()
        worker._cancel_jobs('cooling')
        worker._cancel_jobs('cooling')
        self.assertEqual(self.app.con.execute('SELECT report,article FROM digest_articles').fetchall(),before)
        self.assertEqual(self.app.con.execute("SELECT state,report FROM collection_jobs WHERE id='cooling'").fetchone(),
                         ('completed',result['report_id']))
        self.assertEqual(self.app.con.execute('SELECT job,status FROM digest_delivery_outbox').fetchall(),[('cooling','cancelled')])

    def test_partial_ranges_and_russian_reasons_keep_distinct_links(self):
        self.seed('a', 'AI model security vulnerability research. The author believes the method is promising. ' + 'The authors document behavior. ' * 120)
        self.seed('b')
        original=self.wire
        def opinion(*args):
            response=original(*args)
            if args[0].endswith('/generate'):
                data=json.loads(response[1]['response'])
                data['paragraphs'][0]['text']='По мнению автора, метод выглядит перспективным.'
                data['claims'][0]['text']='По мнению автора, метод выглядит перспективным.'
                data['claims'][0]['kind']='opinion'
                response[1]['response']=json.dumps(data)
            return response
        with patch.object(self,'wire',side_effect=opinion):
            result = self.digest(analysis_budget=1, analysis_max_attempts=1)
        article = result['article']
        omissions = article['analysis']['omissions']
        ranges = [o for o in omissions if o.get('url') == 'https://example.com/a']
        self.assertTrue(ranges[0]['partial'])
        self.assertTrue(ranges[0]['ranges'])
        self.assertIn('https://example.com/a', article['markdown'])
        self.assertIn('https://example.com/b', article['markdown'])
        self.assertIn('Мнение автора', article['markdown'])
