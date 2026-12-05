from publication_fixture import bsky_body
"""Saved-only Telegram actions and live worker progress, with synthetic transports."""
import json
import socket
import tempfile
import threading
import unittest
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import patch

from radar.app import Application
from radar.collect import Response
from radar.delivery import _handle_bot_action, _source_ref, run_telegram_bot


class BackgroundTelegramTests(unittest.TestCase):
    def test_telegram_inbox_text_is_type_checked_and_bounded(self):
        from radar.delivery import _bounded_telegram_text
        self.assertEqual(len(_bounded_telegram_text('x'*100_000)),4096)
        self.assertEqual(_bounded_telegram_text({'oversized':'mapping'}),'')
        self.assertEqual(_bounded_telegram_text(None),'')

    @staticmethod
    def author_source(app):
        return next(ident for ident, plan in app.plans.items()
                    if plan['adapter_id'] == 'bsky_author_feed')

    def activity_response(self, app):
        return Response(200,{'content-type':'application/json'},bsky_body())

    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.data=Path(temp.name)
        deny=patch.object(socket.socket,'connect',side_effect=AssertionError('no live networking'))
        deny.start();self.addCleanup(deny.stop)

    def test_news_buttons_never_collect_or_invoke_ai(self):
        with Application(self.data,transport=lambda *a:self.fail('button must not collect')) as app:
            app.approve(self.author_source(app))
            for action in ('run:ai-engineering','catch-up','weekly'):
                text,_=_handle_bot_action(app,action,chat_id='42',
                    resolve_ai=lambda *a:self.fail('button must not invoke AI'),
                    ai_context=lambda *a:self.fail('button must not invoke AI'))
                self.assertIn('saved',text.lower())
            self.assertEqual(app.history(),[])
            self.assertEqual(app.attempts,0)

    def test_double_click_on_news_returns_one_message_and_acknowledges_duplicate(self):
        sent=[];acks=[]
        def tg(url,payload,timeout=25):
            method=url.rsplit('/',1)[-1]
            if method=='getUpdates':
                result=[{'update_id':i,'callback_query':{'id':f'cb{i}','from':{'id':42},
                    'message':{'chat':{'id':42,'type':'private'}},'data':'run:ai-engineering'}} for i in (1,2)]
            elif method=='answerCallbackQuery': acks.append(payload);result=True
            else: sent.append(payload);result={'message_id':10}
            return 200,json.dumps({'ok':True,'result':result}).encode()
        with Application(self.data,transport=lambda *a:self.fail('news click must not fetch')) as app:
            result=run_telegram_bot(app,token='123456:SYNTHETIC_background_bot',allowed_chat_id='42',
                allowed_user_id='42',transport=tg,max_polls=1,clock=lambda:100)
            self.assertEqual(result['processed'],1)
            self.assertEqual(len(sent),1)
            self.assertIn('уже',acks[-1].get('text','').lower())

    def test_digest_request_id_is_bound_to_period_radar_and_chat(self):
        from radar import collection_jobs
        from radar.background import BackgroundCollection
        with Application(self.data,transport=lambda *a:self.fail('request identity check must not fetch')) as app:
            collection_jobs.initialize(app.con)
            worker=BackgroundCollection(app,delivery_chat='42');self.addCleanup(worker.close)
            collection_jobs.create(app,'telegram:bot:10','ai-engineering','primary','ru',chat='42')
            self.assertTrue(worker.request_digest('ai-engineering','primary',language='ru',request_id='telegram:bot:10'))
            with self.assertRaisesRegex(ValueError,'already bound'):
                worker.request_digest('ai-engineering','weekly',language='ru',request_id='telegram:bot:10')
            with self.assertRaisesRegex(ValueError,'already bound'):
                other=BackgroundCollection(app,delivery_chat='99');self.addCleanup(other.close)
                other.request_digest('ai-engineering','primary',language='ru',request_id='telegram:bot:10')
            with app.con:
                app.con.execute("UPDATE collection_jobs SET state='completed' WHERE id=?",('telegram:bot:10',))
            self.assertFalse(worker.request_digest('ai-engineering','primary',language='ru',request_id='telegram:bot:10'))
            self.assertEqual(app.con.execute('SELECT count(*) FROM collection_jobs').fetchone()[0],1)

    def test_get_latest_reads_saved_live_report_and_skips_newer_demo(self):
        with Application(self.data,transport=lambda *a:self.activity_response(app)) as app:
            source = self.author_source(app)
            app.approve(source)
            report=app.run('ai-engineering',sources=[source])['report_id']
            app.run('ai-engineering',fixtures=True)
            app.transport=lambda *a:self.fail('reading report must not fetch')
            count=len(app.history())
            for _ in range(10):
                text,_=_handle_bot_action(app,'run:ai-engineering',chat_id='42')
                self.assertTrue(text.startswith(f'Report #{report}\n'))
            self.assertEqual(len(app.history()),count)

    def test_busy_worker_rejects_every_button_and_keeps_polling(self):
        from radar.background import BackgroundCollection
        entered=threading.Event();release=threading.Event();calls=[];sent=[];acks=[]
        def wire(url,headers):
            calls.append(url);entered.set()
            if not release.wait(5): raise AssertionError('fixture release timed out')
            return self.activity_response(app)
        with Application(self.data,transport=wire) as app:
            source = self.author_source(app)
            app.approve(source)
            worker=BackgroundCollection(app)
            self.addCleanup(worker.close)
            actions=['run:ai-engineering','sources:0','doctor','history','run_fixtures:ai-engineering',
                     'confirm:'+_source_ref('hn',app.plans['hn']), 'off:'+_source_ref(source,app.plans[source])]
            polls=[0]
            def tg(url,payload,timeout=25):
                method=url.rsplit('/',1)[-1]
                if method=='getUpdates':
                    polls[0]+=1
                    self.assertTrue(entered.wait(5))
                    if polls[0]==1:
                        result=[{'update_id':i+1,'callback_query':{'id':f'cb{i}', 'from':{'id':42},
                            'message':{'message_id':100,'chat':{'id':42,'type':'private'}},'data':action}}
                            for i,action in enumerate(actions)]
                    else: result=[]
                elif method=='answerCallbackQuery':
                    acks.append(payload);result=True
                else:
                    sent.append((method,payload));result={'message_id':900}
                return 200,json.dumps({'ok':True,'result':result}).encode()
            try:
                result=run_telegram_bot(app,token='123456:SYNTHETIC_background_bot',allowed_chat_id='42',
                    allowed_user_id='42',transport=tg,max_polls=2,sleep=lambda _:None,collection=worker)
                self.assertEqual(result['processed'],0)
                self.assertEqual(polls[0],2)
                self.assertEqual(len(acks),len(actions))
                self.assertTrue(all('уже' in ack.get('text','').lower() for ack in acks))
                self.assertEqual(app.approved(),[source])
                self.assertEqual(app.history(),[])
                self.assertTrue(any('⏳' in p.get('text','') for _,p in sent))
            finally:
                release.set()
                if worker.thread is not None: worker.thread.join(5)
            self.assertEqual(len(calls),1)
            self.assertEqual(len(app.history()),1)

    def test_completion_restores_menu_and_consumed_click_is_not_replayed(self):
        from radar.background import BackgroundCollection
        entered=threading.Event();release=threading.Event();calls=[];sent=[];acks=[]
        def wire(url,headers):
            calls.append(url);entered.set()
            if not release.wait(5): raise AssertionError('fixture release timed out')
            return self.activity_response(app)
        def update(ident):
            return {'update_id':ident,'callback_query':{'id':f'cb{ident}','from':{'id':42},
                'message':{'message_id':100,'chat':{'id':42,'type':'private'}},'data':'run:ai-engineering'}}
        with Application(self.data,transport=wire) as app:
            app.approve(self.author_source(app))
            worker=BackgroundCollection(app);self.addCleanup(worker.close)
            polls=[0]
            def tg(url,payload,timeout=25):
                method=url.rsplit('/',1)[-1]
                if method=='getUpdates':
                    polls[0]+=1;self.assertTrue(entered.wait(5))
                    if polls[0]==1: result=[update(1)]
                    elif polls[0]==2:
                        release.set();worker.thread.join(5)
                        result=[update(1),update(2)]
                    elif polls[0]==3: result=[]  # Fence drains the busy backlog before restoring the menu.
                    else: result=[update(1),update(3)]
                elif method=='answerCallbackQuery':
                    acks.append(payload);result=True
                else:
                    sent.append((method,payload));result={'message_id':900}
                return 200,json.dumps({'ok':True,'result':result}).encode()
            try:
                result=run_telegram_bot(app,token='123456:SYNTHETIC_background_bot',allowed_chat_id='42',
                    allowed_user_id='42',transport=tg,max_polls=4,sleep=lambda _:None,collection=worker)
            finally:
                release.set()
                if worker.thread is not None: worker.thread.join(5)
            self.assertEqual(result['processed'],1)
            self.assertEqual(len(calls),1)
            self.assertEqual(len(app.history()),1)
            self.assertEqual(len(acks),3)
            self.assertTrue(any(method=='editMessageText' and '✅' in payload['text']
                                and payload['reply_markup']['inline_keyboard'] for method,payload in sent))
            self.assertTrue(any('Report #' in payload.get('text','') for method,payload in sent))

    def test_more_than_one_batch_of_busy_clicks_is_discarded_before_menu_returns(self):
        from radar.background import BackgroundCollection
        entered=threading.Event();release=threading.Event();polls=[0];acks=[]
        def wire(url,headers):
            entered.set()
            if not release.wait(5): raise AssertionError('fixture release timed out')
            return self.activity_response(app)
        with Application(self.data,transport=wire) as app:
            source = self.author_source(app)
            app.approve(source)
            worker=BackgroundCollection(app);self.addCleanup(worker.close)
            off='off:'+_source_ref(source,app.plans[source])
            def tg(url,payload,timeout=25):
                method=url.rsplit('/',1)[-1]
                if method=='getUpdates':
                    polls[0]+=1;self.assertTrue(entered.wait(5))
                    if polls[0]==1:
                        release.set();worker.thread.join(5)
                        ids=range(1,21)
                    else: ids=[21]
                    result=[{'update_id':i,'callback_query':{'id':f'cb{i}','from':{'id':42},
                        'message':{'message_id':100,'chat':{'id':42,'type':'private'}},'data':off}}
                        for i in ids]
                elif method=='answerCallbackQuery':
                    acks.append(payload);result=True
                else: result={'message_id':900}
                return 200,json.dumps({'ok':True,'result':result}).encode()
            try:
                result=run_telegram_bot(app,token='123456:SYNTHETIC_background_bot',allowed_chat_id='42',
                    allowed_user_id='42',transport=tg,max_polls=2,sleep=lambda _:None,collection=worker)
            finally:
                release.set()
                if worker.thread is not None: worker.thread.join(5)
            self.assertEqual(len(acks),21)
            self.assertEqual(result['processed'],0)
            self.assertEqual(app.approved(),[source])

    def test_empty_poll_while_busy_does_not_release_newly_arriving_busy_click(self):
        from radar.background import BackgroundCollection
        entered=threading.Event();release=threading.Event();polls=[0]
        def wire(url,headers):
            entered.set()
            if not release.wait(5): raise AssertionError('fixture release timed out')
            return self.activity_response(app)
        with Application(self.data,transport=wire) as app:
            source = self.author_source(app)
            app.approve(source)
            worker=BackgroundCollection(app);self.addCleanup(worker.close)
            off='off:'+_source_ref(source,app.plans[source])
            def tg(url,payload,timeout=25):
                method=url.rsplit('/',1)[-1]
                if method=='getUpdates':
                    polls[0]+=1;self.assertTrue(entered.wait(5))
                    result=[] if polls[0]==1 else [{'update_id':1,'callback_query':{'id':'late','from':{'id':42},
                        'message':{'message_id':100,'chat':{'id':42,'type':'private'}},'data':off}}]
                else: result={'message_id':900}
                return 200,json.dumps({'ok':True,'result':result}).encode()
            def sleep(seconds):
                # A click arrives after the empty response, but before work finishes.
                self.assertTrue(worker.busy)
                release.set();worker.thread.join(5)
            try:
                result=run_telegram_bot(app,token='123456:SYNTHETIC_background_bot',allowed_chat_id='42',
                    allowed_user_id='42',transport=tg,max_polls=2,sleep=sleep,collection=worker)
            finally:
                release.set()
                if worker.thread is not None: worker.thread.join(5)
            self.assertEqual(result['processed'],0)
            self.assertEqual(app.approved(),[source])
