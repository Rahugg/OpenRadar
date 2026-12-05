"""Reproduce the reported HN-only waiting state without real services/data."""
import json
import socket
import tempfile
import unittest
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import patch

from radar.app import Application
from radar.background import BackgroundCollection
from radar.collect import Response
from radar.core import Item,render_report
from radar.delivery import _handle_bot_action as handle_bot_action
from radar.governor import RunLock


def _handle_bot_action(app, action, **options):
    return handle_bot_action(app, action, selected='hn-fixture', **options)


class WaitingRecoveryTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.data=Path(temp.name)
        self.now=[datetime(2026,12,2,11,0,tzinfo=timezone.utc).timestamp()]
        self.calls=[]
        deny=patch.object(socket.socket,'connect',side_effect=AssertionError('live networking forbidden'))
        deny.start();self.addCleanup(deny.stop)
        self.app=Application(self.data,now=lambda:self.now[0],transport=self.wire,jitter=lambda:0,
            sleep=lambda seconds:self.now.__setitem__(0,self.now[0]+seconds))
        self.addCleanup(self.app.__exit__,None,None,None)
        # HN-only diagnostic behavior belongs to a custom radar, not the qualified daily preset.
        self.app.duplicate('ai-engineering','hn-fixture')
        self.app.select_channels('hn-fixture')
        cfg=self.app.config('hn-fixture');cfg['timezone']='Asia/Almaty'
        with self.app.con:
            self.app.con.execute('UPDATE radars SET config=? WHERE id=?',(json.dumps(cfg),'hn-fixture'))
        self.app.approve('hn')
        # Same reported error and next permitted time, using only synthetic state.
        failed_at=datetime(2026,12,2,6,11,43,tzinfo=timezone.utc).timestamp()
        with patch.object(self.app,'now',return_value=failed_at):
            self.app._state(self.app.plans['hn']['endpoint'],'failed',True,'connection_failure')
        self.worker=BackgroundCollection(self.app,clock=lambda:self.now[0])
        self.addCleanup(self.worker.close)

    def wire(self,url,headers):
        self.calls.append(url)
        if '/newstories.json' in url:
            body=[1]
        elif '/item/' in url:
            body={'id':1,'type':'story','by':'Synthetic','title':'Agent evaluation engineering technique',
                  'text':'The author describes how a controlled harness measures tool-call failures.',
                  'time':int(self.now[0]),'url':'https://example.org/synthetic-news'}
        else:
            body={'feed':[]}
        return Response(200,{'content-type':'application/json'},json.dumps(body).encode())

    @staticmethod
    def author_source(app):
        return next(ident for ident, plan in app.plans.items()
                    if plan['adapter_id'] == 'github_activity')

    def finish(self):
        self.worker.thread.join(5)
        self.assertFalse(self.worker.busy)
        return self.worker.drain()

    def test_waiting_startup_resumes_at_permitted_time_without_restart(self):
        self.worker.tick();self.finish()
        self.assertEqual(self.calls,[])
        self.assertFalse(self.worker.tick())
        self.now[0]=datetime(2026,12,2,12,11,43,tzinfo=timezone.utc).timestamp()
        self.assertTrue(self.worker.tick())
        self.finish()
        self.assertEqual(len(self.calls),2)
        self.assertEqual(len(self.app.history()),1)
        self.assertFalse(self.worker.tick())

    def test_confirmed_new_source_resumes_without_restart_and_preserves_hn_wait(self):
        self.worker.tick();self.finish()
        old=self.app.con.execute('SELECT * FROM source_health').fetchall()
        _,keyboard=_handle_bot_action(self.app,'run:ai-engineering',chat_id='42')
        from radar.delivery import _source_ref
        source=next(ident for ident,plan in self.app.plans.items() if plan['adapter_id']=='bsky_author_feed')
        _,keyboard=_handle_bot_action(self.app,'review:'+_source_ref(source,self.app.plans[source],'hn-fixture'),chat_id='42')
        confirm=keyboard['inline_keyboard'][0][0]['callback_data']
        _handle_bot_action(self.app,confirm,chat_id='42')
        self.assertTrue(self.worker.tick())
        self.finish()
        self.assertEqual(self.calls,[self.app.plans[source]['endpoint']])
        self.assertEqual(self.app.con.execute('SELECT * FROM source_health WHERE url=?',
            (self.app.plans['hn']['endpoint'],)).fetchall(),old)
        self.assertFalse(self.worker.tick())

    def test_old_empty_report_is_not_served_as_latest_news(self):
        self.app.disable('hn')
        self.app.run('hn-fixture')  # Synthetic disabled-source technical report.
        self.app.approve('hn')
        text,keyboard=_handle_bot_action(self.app,'run:ai-engineering',chat_id='42')
        self.assertNotIn('Report #',text)
        self.assertIn('17:11',text)
        self.assertIn('Review ',str(keyboard))
        self.assertEqual(self.calls,[])

    def test_last_news_is_retained_when_newest_scan_contains_no_items(self):
        report=render_report([Item('synthetic','https://example.org/news','Codex release',
            datetime.fromtimestamp(self.now[0],timezone.utc).isoformat())],['Codex'])
        with self.app.con:
            self.app.store.save([],report,transactional=False)
            ident=self.app.con.execute('SELECT last_insert_rowid()').fetchone()[0]
            self.app.con.execute('INSERT INTO report_runs VALUES (?,?,?)',(ident,'hn-fixture','[]'))
        self.app.disable('hn');self.app.run('hn-fixture');self.app.approve('hn')
        text,_=_handle_bot_action(self.app,'run:ai-engineering',chat_id='42')
        self.assertIn(f'Report #{ident}',text)
        self.assertIn('Codex release',text)
        self.assertIn('17:11',text)

    def test_wait_event_contains_recovery_details_and_next_time(self):
        self.worker.tick();events=self.finish()
        text=json.dumps(events)
        self.assertIn('hn',text)
        self.assertIn('17:11',text)
        self.assertIn('connection_failure',text)

    def test_hn_detail_failure_resumes_using_cached_list_without_extra_list_get(self):
        with self.app.con: self.app.con.execute('DELETE FROM source_health')
        fail=[True]
        def wire(url,headers):
            if '/item/' in url and fail[0]:
                fail[0]=False;self.calls.append(url)
                raise TimeoutError()
            response=self.wire(url,headers)
            return Response(response.status,{**response.headers,'cache-control':'max-age=43200'},response.body)
        self.app.transport=wire
        self.worker.tick();self.finish()
        row=self.app.con.execute('SELECT until FROM background_waits WHERE radar=?',('hn-fixture',)).fetchone()
        self.assertIsNotNone(row,'failed HN detail must retain a recovery deadline')
        self.now[0]=row[0]
        self.assertTrue(self.worker.tick());self.finish()
        self.assertEqual(sum('/newstories.json' in url for url in self.calls),1)
        self.assertEqual(sum('/item/' in url for url in self.calls),2)
        text,_=_handle_bot_action(self.app,'run:ai-engineering',chat_id='42')
        self.assertIn('Agent evaluation engineering technique',text)
        self.assertIn('https://example.org/synthetic-news',text)

    def test_due_resume_under_held_lock_defers_instead_of_spinning(self):
        self.worker.tick();self.finish()
        self.now[0]=datetime(2026,12,2,12,11,43,tzinfo=timezone.utc).timestamp()
        with RunLock(self.data/'run.lock'):
            self.assertTrue(self.worker.tick());self.finish()
            self.assertFalse(self.worker.tick(),'lock contention must not start a worker on every poll')
            deadline=self.app.con.execute('SELECT until FROM background_waits WHERE radar=?',('hn-fixture',)).fetchone()[0]
            self.assertGreater(deadline,self.now[0])
            self.assertEqual(self.calls,[])
        self.now[0]=deadline
        self.assertTrue(self.worker.tick());self.finish()
        self.assertEqual(len(self.calls),2)
