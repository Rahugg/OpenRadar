"""Completed source checks must survive raw-response no-store without new HTTP."""
import json
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from radar.app import Application
from radar.background import BackgroundCollection
from radar.net import Response


class NoStoreDigestTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.data=Path(self.tmp.name)/'data';self.now=[1796240439.0];self.calls=[]
        guard=patch.object(socket.socket,'connect',side_effect=AssertionError('live network forbidden'))
        guard.start();self.addCleanup(guard.stop)

    def wire(self,url,headers):
        self.calls.append(url)
        if url.endswith('newstories.json'):
            return Response(200,{'content-type':'application/json','cache-control':'no-store'},b'[123]')
        return Response(200,{'content-type':'application/json'},json.dumps({
            'id':123,'type':'story','title':'Agent harness evaluation experiment',
            'url':'https://example.org/experiment','time':int(self.now[0]-60),'by':'fixture',
        }).encode())

    def app(self):
        app = Application(self.data,now=lambda:self.now[0],transport=self.wire,
                          jitter=lambda:0,sleep=lambda s:self.now.__setitem__(0,self.now[0]+s))
        if not any(r['id']=='hn-fixture' for r in app.list_radars()):
            app.duplicate('ai-engineering','hn-fixture')
        app.select_channels('hn-fixture')
        return app

    def test_digest_reuses_successful_background_scan_without_raw_body(self):
        with self.app() as app:
            app.approve('hn')
            result=app.run('hn-fixture',['hn'])
            self.assertEqual(result['coverage'][0]['state'],'fetched')
            self.assertIsNone(app.con.execute('SELECT body FROM fetch_cache WHERE url=?',(app.plans['hn']['endpoint'],)).fetchone()[0])
        before=len(self.calls)
        with self.app() as app:
            worker=BackgroundCollection(app,clock=app.now);self.addCleanup(worker.close)
            self.assertTrue(worker.request_digest('hn-fixture','primary'))
            worker.thread.join(5);self.assertFalse(worker.busy)
            self.assertEqual(app.con.execute('SELECT state FROM collection_jobs').fetchone()[0],'completed')
            self.assertEqual(len(self.calls),before)
            self.assertEqual(app.con.execute('SELECT count(*) FROM attempts').fetchone()[0],before)

    def test_digest_reuses_successful_reportless_scan(self):
        with self.app() as app:
            app.approve('hn');app.collect_for_digest('hn-fixture')
            self.assertEqual(app.con.execute('SELECT count(*) FROM reports').fetchone()[0],0)
        before=len(self.calls)
        with self.app() as app:
            worker=BackgroundCollection(app,clock=app.now);self.addCleanup(worker.close)
            worker.request_digest('hn-fixture','primary');worker.thread.join(5)
            self.assertEqual(app.con.execute('SELECT state FROM collection_jobs').fetchone()[0],'completed')
            self.assertEqual(len(self.calls),before)

    def test_incomplete_hn_details_do_not_create_a_successful_receipt(self):
        with self.app() as app:
            app.approve('hn')
            wire=app.transport
            app.transport=lambda url,headers:wire(url,headers) if url.endswith('newstories.json') else Response(500,{},b'')
            result=app.run('hn-fixture',['hn'])
            self.assertEqual(result['coverage'][0]['state'],'failed')
            worker=BackgroundCollection(app,clock=app.now);self.addCleanup(worker.close)
            worker.request_digest('hn-fixture','primary');worker.thread.join(5)
            self.assertEqual(app.con.execute('SELECT state FROM collection_jobs').fetchone()[0],'completed')
            article=json.loads(app.con.execute('SELECT article FROM digest_articles').fetchone()[0])
            self.assertTrue(article['coverage']['preliminary'])
            self.assertEqual(article['coverage']['current_channels'],0)
            self.assertFalse(app.con.execute('SELECT 1 FROM source_checks').fetchone())

    def test_legacy_completed_check_wakes_existing_wait_after_restart(self):
        from datetime import datetime,timezone
        from radar import collection_jobs
        with self.app() as app:
            app.approve('hn');result=app.run('hn-fixture',['hn'])
            # Represent an installation from before successful-check receipts.
            with app.con:
                app.con.execute('DELETE FROM source_checks')
                app.con.execute('UPDATE reports SET created_at=? WHERE id=?',
                    (datetime.fromtimestamp(self.now[0],timezone.utc).isoformat(),result['report_id']))
            collection_jobs.initialize(app.con)
            collection_jobs.create(app,'legacy-job','hn-fixture','primary','ru')
            outcome={'hn':{'source':'hn','state':'deferred_ttl','deferral_reason':'cache_ttl','channels':['hn']}}
            with app.con:
                app.con.execute('UPDATE collection_jobs SET state=?,next_at=?,outcomes=? WHERE id=?',
                    ('waiting_for_allowed_requests',self.now[0]+21600,json.dumps(outcome),'legacy-job'))
        before=len(self.calls)
        with self.app() as app:
            worker=BackgroundCollection(app,clock=app.now);self.addCleanup(worker.close)
            self.assertTrue(worker.tick());worker.thread.join(5)
            self.assertEqual(app.con.execute('SELECT state FROM collection_jobs WHERE id=?',('legacy-job',)).fetchone()[0],'completed')
            self.assertEqual(len(self.calls),before)

    def test_expired_or_changed_binding_cannot_reuse_a_check(self):
        from radar.source_checks import reusable
        with self.app() as app:
            app.approve('hn');app.collect_for_digest('hn-fixture')
            self.assertIsNotNone(reusable(app,'hn'))
            fp=app.plans['hn']['fingerprint']
            app.plans['hn']['fingerprint']='changed'
            self.assertIsNone(reusable(app,'hn'))
            app.plans['hn']['fingerprint']=fp
            self.now[0]+=21601
            self.assertIsNone(reusable(app,'hn'))

    def test_wait_message_names_source_reason_and_local_deadline(self):
        from radar.telegram_progress import ProgressPanel
        class Events:
            busy=False
            def drain(self):
                events,self.events=self.events,[]
                return events
        with self.app() as app:
            config=app.config('hn-fixture');config['timezone']='Asia/Almaty'
            with app.con:app.con.execute('UPDATE radars SET config=? WHERE id=?',(json.dumps(config),'hn-fixture'))
            events=Events();events.app=app
            events.events=[{'stage':'blocked','kind':'digest','radar':'hn-fixture',
                'reason':'waiting_for_allowed_requests','next_at':self.now[0]+3600,
                'sources':[{'source':'hn','reason':'cache_ttl','state':'deferred_ttl'}]}]
            calls=[]
            def wire(url,payload,timeout=25):
                calls.append(payload)
                return 200,json.dumps({'ok':True,'result':{'message_id':77}}).encode()
            panel=ProgressPanel(events,'123456:SYNTHETIC_progress','42',transport=wire,clock=app.now)
            panel.refresh()
            self.assertIn('hn',calls[-1]['text'])
            self.assertIn('интервал',calls[-1]['text'])
            self.assertIn('03.12.2026 01:40',calls[-1]['text'])
            self.assertIn('автоматически',calls[-1]['text'])
