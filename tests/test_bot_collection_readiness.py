from publication_fixture import bsky_body
"""A blocked refresh must guide source review, without requests or empty reports."""
import tempfile
import json
import unittest
from datetime import datetime,timezone
from pathlib import Path

from radar.app import Application
from radar.collect import Response
from radar.delivery import _handle_bot_action


class BotReadinessTests(unittest.TestCase):
    @staticmethod
    def author_source(app):
        return next(ident for ident, plan in app.plans.items()
                    if plan['adapter_id'] == 'bsky_author_feed')

    def background(self, app):
        from radar.background import BackgroundCollection
        worker=BackgroundCollection(app,clock=app.now)
        try:
            worker.tick();worker.thread.join(5)
            self.assertFalse(worker.busy)
        finally:
            worker.close()

    def app(self, transport):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        now=datetime(2026,12,2,6,11,43,tzinfo=timezone.utc).timestamp()
        app=Application(Path(temp.name),now=lambda:now,transport=transport)
        self.addCleanup(app.__exit__,None,None,None)
        app.configure_ai('ai-engineering',mode='local',model='qwen3.5:4b',activate=True)
        config=app.config('ai-engineering');config['timezone']='Asia/Almaty'
        with app.con:
            app.con.execute('UPDATE radars SET config=? WHERE id=?',(json.dumps(config),'ai-engineering'))
        app.approve('simon')
        app._state(app.plans['simon']['endpoint'],'failed',True,'connection_failure')
        return app

    def test_blocked_refresh_gives_direct_review_and_creates_no_reports(self):
        app=self.app(lambda *a:self.fail('blocked refresh must not fetch'))
        for _ in range(2):
            text,keyboard=_handle_bot_action(app,'run:ai-engineering',chat_id='1')
            self.assertIn('17:11',text)
            self.assertIn('qwen3.5:4b',text)
            self.assertIn('Review ',str(keyboard))
            self.assertNotIn('Report #',text)
        self.assertEqual(app.history(),[])
        self.assertEqual(app.attempts,0)
        self.assertEqual(app.approved(),['simon'])

    def test_review_confirmation_unlocks_due_source_without_resetting_hn(self):
        calls=[]
        app=self.app(lambda url,headers:(calls.append(url) or Response(200,{'content-type':'application/json'},b'{"feed":[]}')))
        old_health=list(app.con.execute('SELECT * FROM source_health'))
        _,keyboard=_handle_bot_action(app,'run:ai-engineering',chat_id='1')
        from radar.delivery import _source_ref
        source=self.author_source(app)
        action='review:'+_source_ref(source,app.plans[source],'ai-engineering')
        text,confirm=_handle_bot_action(app,action,chat_id='1')
        self.assertIn(app.plans[source]['endpoint'],text)
        self.assertNotIn(source,app.approved())
        _handle_bot_action(app,confirm['inline_keyboard'][0][0]['callback_data'],chat_id='1')
        self.background(app)
        text,_=_handle_bot_action(app,'run:ai-engineering',chat_id='1')
        self.assertIn('No saved news report with items',text)
        self.assertEqual(calls,[app.plans[source]['endpoint']])
        self.assertEqual(list(app.con.execute('SELECT * FROM source_health WHERE url=?',(app.plans['simon']['endpoint'],))),old_health)

    def test_cached_approved_source_is_usable_during_backoff(self):
        app=self.app(lambda *a:self.fail('fresh cache must not fetch'))
        source=self.author_source(app)
        app.approve(source)
        with app.con:
            app.con.execute('INSERT INTO fetch_cache VALUES (?,?,?,?,?)',
                (app.plans[source]['endpoint'],b'{"feed":[]}',None,None,app.now()+21600))
        self.background(app)
        text,_=_handle_bot_action(app,'run:ai-engineering',chat_id='1')
        self.assertIn('No saved news report with items',text)
        self.assertEqual(app.attempts,0)
        self.assertEqual(len(app.history()),1)

    def test_exhausted_daily_budget_explains_wait_without_creating_reports(self):
        app=self.app(lambda *a:self.fail('exhausted budget must not fetch'))
        app.approve(self.author_source(app))
        app.day_limit=1
        with app.con:
            app.con.execute('INSERT INTO attempts VALUES (?,?,?)', ('previous','github',app.now()-60))
        for _ in range(2):
            text,_=_handle_bot_action(app,'run:ai-engineering',chat_id='1')
            self.assertIn('budget',text.lower())
            self.assertIn('03 Dec 11:10',text)
        self.assertEqual(app.history(),[])
        self.assertEqual(app.con.execute('SELECT count(*) FROM attempts').fetchone()[0],1)

    def test_service_budget_does_not_block_other_due_sources_or_fresh_cache(self):
        calls=[]
        app=self.app(lambda url,headers:(calls.append(url) or Response(200,{'content-type':'application/json'},b'{"feed":[]}')))
        app.approve(self.author_source(app))
        app.service_limit=1
        with app.con:
            app.con.execute('DELETE FROM source_health')
            app.con.execute('INSERT INTO attempts VALUES (?,?,?)', ('previous',app.plans['simon']['service'],app.now()-60))
        self.background(app)
        text,_=_handle_bot_action(app,'run:ai-engineering',chat_id='1')
        self.assertIn('No saved news report with items',text)
        self.assertEqual(len(calls),1)
        # Both services now have no remaining daily requests, but Codex's cache is usable.
        text,_=_handle_bot_action(app,'run:ai-engineering',chat_id='1')
        self.assertIn('No saved news report with items',text)
        self.assertEqual(len(calls),1)

    def test_budget_wait_expires_and_collection_resumes_without_reset(self):
        calls=[]
        app=self.app(lambda url,headers:(calls.append(url) or Response(200,{'content-type':'application/json'},b'{"feed":[]}')))
        app.approve(self.author_source(app))
        app.disable('simon')
        app.day_limit=1
        now=app.now()
        with app.con:
            app.con.execute('INSERT INTO attempts VALUES (?,?,?)', ('previous','github',now-60))
        text,_=_handle_bot_action(app,'run:ai-engineering',chat_id='1')
        self.assertIn('budget',text.lower())
        self.assertEqual(app.history(),[])
        app.now=lambda:now+86400-60
        self.background(app)
        text,_=_handle_bot_action(app,'run:ai-engineering',chat_id='1')
        self.assertIn('No saved news report with items',text)
        self.assertEqual(len(calls),1)
        self.assertEqual(app.con.execute('SELECT count(*) FROM attempts').fetchone()[0],2)
        # Exhausted installation budget also permits a fresh cache read.
        text,_=_handle_bot_action(app,'run:ai-engineering',chat_id='1')
        self.assertIn('No saved news report with items',text)
        self.assertEqual(len(calls),1)
