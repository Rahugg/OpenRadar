from publication_fixture import bsky_body
"""Real Application/SQLite worker, synthetic network and clock only."""
import json
import socket
import tempfile
import threading
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from radar.app import Application
from radar.collect import Response
from radar.governor import RunLock


class BackgroundCollectionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name)
        self.now = [datetime(2026, 12, 2, 18, 59, tzinfo=timezone.utc).timestamp()]
        self.calls = []
        deny = patch.object(socket.socket, 'connect', side_effect=AssertionError('live network forbidden'))
        deny.start()
        self.addCleanup(deny.stop)

    def wire(self, url, headers):
        self.calls.append(url)
        return Response(200, {'content-type': 'application/json'}, b'{"feed":[]}')

    def app(self):
        return Application(self.data, now=lambda:self.now[0], transport=self.wire,
                           jitter=lambda:0, sleep=lambda seconds:self.now.__setitem__(0,self.now[0]+seconds))

    @staticmethod
    def author_source(app):
        return next(ident for ident, plan in app.plans.items()
                    if plan['adapter_id'] == 'bsky_author_feed')

    def worker(self, app):
        from radar.background import BackgroundCollection
        worker = BackgroundCollection(app, clock=lambda:self.now[0])
        self.addCleanup(worker.close)
        return worker

    def finish(self, worker):
        worker.thread.join(5)
        self.assertFalse(worker.thread.is_alive(), 'worker must finish bounded fixture run')
        return worker.drain()

    def test_startup_runs_once_and_midnight_uses_radar_timezone(self):
        with self.app() as app:
            app.approve(self.author_source(app))
            cfg=app.config('ai-engineering');cfg['timezone']='Asia/Almaty'
            with app.con:
                app.con.execute('UPDATE radars SET config=? WHERE id=?',(json.dumps(cfg),'ai-engineering'))
            worker=self.worker(app)
            self.assertTrue(worker.tick())
            self.finish(worker)
            self.assertEqual(len(self.calls),1)
            self.assertFalse(worker.tick())
            self.assertEqual(len(app.history()),1)
            self.now[0]=datetime(2026,12,2,19,0,tzinfo=timezone.utc).timestamp()
            self.assertTrue(worker.tick())
            self.finish(worker)
            self.assertFalse(worker.tick())
            # Cache/limits remain active at midnight, so no second GET.
            self.assertEqual(len(self.calls),1)

    def test_many_ticks_during_collection_start_only_one_job(self):
        entered=threading.Event(); release=threading.Event()
        def wire(url,headers):
            entered.set()
            self.assertTrue(release.wait(5))
            return self.wire(url,headers)
        with self.app() as app:
            app.transport=wire; app.approve(self.author_source(app))
            worker=self.worker(app)
            try:
                self.assertTrue(worker.tick())
                self.assertTrue(entered.wait(5))
                self.assertTrue(worker.busy)
                for _ in range(20): self.assertFalse(worker.tick())
            finally:
                release.set()
                events=self.finish(worker)
            self.assertEqual(len(self.calls),1)
            self.assertEqual(len(app.history()),1)
            self.assertTrue(any(e['stage']=='completed' for e in events))

    def test_replayed_telegram_digest_request_reuses_its_durable_job(self):
        with self.app() as app:
            worker=self.worker(app)
            with patch.object(worker,'_launch_digest') as launch:
                self.assertTrue(worker.request_digest('ai-engineering','primary',language='en',
                                                      request_id='telegram:123:44'))
                self.assertTrue(worker.request_digest('ai-engineering','primary',language='en',
                                                      request_id='telegram:123:44'))
            rows=app.con.execute('SELECT id FROM collection_jobs WHERE id=?',('telegram:123:44',)).fetchall()
            self.assertEqual(rows,[('telegram:123:44',)])
            launch.assert_called_once_with('telegram:123:44','ai-engineering','primary','en')

    def test_replayed_telegram_cancel_does_not_cancel_a_later_job(self):
        with self.app() as app:
            worker=self.worker(app)
            from radar import collection_jobs
            collection_jobs.create(app,'first','ai-engineering','primary','en')
            self.assertTrue(worker.cancel(action_id='telegram:123:44'))
            collection_jobs.create(app,'later','ai-engineering','primary','en')
            self.assertFalse(worker.cancel(action_id='telegram:123:44'))
            states=dict(app.con.execute('SELECT id,state FROM collection_jobs'))
            self.assertEqual(states,{'first':'cancelled','later':'collecting'})

    def test_existing_lock_never_bypasses_budget_or_starts_second_run(self):
        with self.app() as app:
            app.approve(self.author_source(app))
            worker=self.worker(app)
            with RunLock(self.data/'run.lock'):
                worker.tick()
                events=self.finish(worker)
            self.assertEqual(self.calls,[])
            self.assertEqual(app.history(),[])
            self.assertTrue(any(e['stage']=='blocked' for e in events))
            self.assertFalse(worker.tick())

    def test_no_sources_does_not_create_empty_report(self):
        with self.app() as app:
            worker=self.worker(app); worker.tick()
            events=self.finish(worker)
            self.assertEqual(self.calls,[])
            self.assertEqual(app.history(),[])
            self.assertTrue(any(e['stage']=='no_sources' for e in events))

    def test_missed_days_are_coalesced_and_clock_rollback_does_not_run(self):
        with self.app() as app:
            app.approve(self.author_source(app))
            worker=self.worker(app); worker.tick(); self.finish(worker)
            self.now[0]+=4*86400
            self.assertTrue(worker.tick()); self.finish(worker)
            self.assertFalse(worker.tick())
            self.assertEqual(len(self.calls),2)
            self.now[0]-=86400
            self.assertFalse(worker.tick())

    def test_job_crossing_midnight_is_not_immediately_duplicated(self):
        def wire(url,headers):
            self.now[0]+=120
            return self.wire(url,headers)
        with self.app() as app:
            cfg=app.config('ai-engineering');cfg['timezone']='Asia/Almaty'
            with app.con:
                app.con.execute('UPDATE radars SET config=? WHERE id=?',(json.dumps(cfg),'ai-engineering'))
            app.transport=wire;app.approve(self.author_source(app))
            worker=self.worker(app);worker.tick();self.finish(worker)
            self.assertFalse(worker.tick())
            self.assertEqual(len(app.history()),1)
            self.assertEqual(len(self.calls),1)

    def test_worker_failure_is_sanitized_and_not_retried_by_ticks(self):
        def wire(url,headers):
            self.calls.append(url)
            raise RuntimeError('SYNTHETIC_PRIVATE_EXCEPTION')
        with self.app() as app:
            app.transport=wire;app.approve(self.author_source(app))
            worker=self.worker(app);worker.tick();events=self.finish(worker)
            self.assertFalse(worker.tick())
            self.assertEqual(len(self.calls),1)
            self.assertEqual(app.history(),[])
            self.assertEqual(app.con.execute('SELECT status FROM background_runs').fetchone()[0],'failed')
            self.assertNotIn('SYNTHETIC_PRIVATE_EXCEPTION',json.dumps(events))

    def test_uncertain_daily_claim_is_not_replayed(self):
        with self.app() as app:
            app.approve(self.author_source(app))
            worker=self.worker(app);worker.tick();self.finish(worker)
            self.now[0]+=86400
            from radar.background import local_day
            day=local_day(self.now[0],app.config('ai-engineering')['timezone'])
            with app.con:
                app.con.execute('INSERT INTO background_runs VALUES (?,?,?,?,?,?,?)',
                    ('midnight:'+day,'ai-engineering','midnight','running',self.now[0],None,None))
            worker.tick();self.finish(worker)
            self.assertEqual(len(self.calls),1)
            self.assertEqual(len(app.history()),1)

    def test_close_cancels_before_next_source_and_keeps_reserved_attempt(self):
        entered=threading.Event()
        def wire(url,headers):
            self.calls.append(url);entered.set()
            self.assertTrue(worker._stop.wait(5))
            return Response(200,{'content-type':'application/json'},b'{"feed":[]}')
        with self.app() as app:
            app.transport=wire;app.approve(self.author_source(app));app.approve('hn')
            worker=self.worker(app);worker.tick()
            self.assertTrue(entered.wait(5))
            worker.close()
            self.assertFalse(worker.busy)
            self.assertEqual(len(self.calls),1)
            self.assertEqual(app.history(),[])
            self.assertEqual(app.con.execute('SELECT count(*) FROM attempts').fetchone()[0],1)
            self.assertEqual(app.con.execute('SELECT status FROM background_runs').fetchone()[0],'cancelled')

    def test_dst_clock_repeat_does_not_create_a_second_daily_job(self):
        self.now[0]=datetime(2026,11,1,5,50,tzinfo=timezone.utc).timestamp()
        with self.app() as app:
            cfg=app.config('ai-engineering');cfg['timezone']='America/New_York'
            with app.con:
                app.con.execute('UPDATE radars SET config=? WHERE id=?',(json.dumps(cfg),'ai-engineering'))
            author=self.author_source(app)
            app.plans[author]['minimum_poll_seconds']=21600
            app.approve(author)
            worker=self.worker(app);worker.tick();self.finish(worker)
            self.now[0]=datetime(2026,11,1,6,10,tzinfo=timezone.utc).timestamp()
            self.assertFalse(worker.tick())
            self.now[0]=datetime(2026,11,2,5,0,tzinfo=timezone.utc).timestamp()
            self.assertTrue(worker.tick());self.finish(worker)
            self.assertFalse(worker.tick())
            self.assertEqual(len(self.calls),1)
            self.assertEqual(app.con.execute('SELECT count(*) FROM background_runs').fetchone()[0],2)

    def test_batch_crossing_another_radars_midnight_does_not_skip_that_radar(self):
        from contextlib import contextmanager
        from radar.background import BackgroundCollection
        self.now[0]=datetime(2026,12,2,17,59,tzinfo=timezone.utc).timestamp()
        advance=[False]
        @contextmanager
        def ai_context(reader,ident):
            if advance[0] and ident=='bishkek':
                self.now[0]+=3601
                advance[0]=False
            yield {}
        with self.app() as app:
            app.duplicate('ai-engineering','bishkek')
            for ident,zone in (('ai-engineering','Asia/Almaty'),('bishkek','Asia/Bishkek')):
                cfg=app.config(ident);cfg['timezone']=zone
                with app.con:
                    app.con.execute('UPDATE radars SET config=? WHERE id=?',(json.dumps(cfg),ident))
                app.select_channels(ident);app.approve(self.author_source(app))
            worker=BackgroundCollection(app,clock=lambda:self.now[0],ai_context=ai_context)
            self.addCleanup(worker.close)
            worker.tick();self.finish(worker)
            self.now[0]=datetime(2026,12,2,18,0,tzinfo=timezone.utc).timestamp()
            advance[0]=True
            self.assertTrue(worker.tick());self.finish(worker)
            # Bishkek's job crossed Almaty's midnight; Almaty was not in that batch.
            self.assertTrue(worker.tick());self.finish(worker)
            self.assertEqual(app.con.execute("SELECT count(*) FROM background_runs WHERE radar='ai-engineering'").fetchone()[0],2)
            self.assertFalse(worker.tick())
