"""Source strategy and persistent budgets; synthetic transports only."""
import multiprocessing
import socket
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from radar.app import Application
from radar.collect import Collector
from radar.governor import Governor, Deferred
from radar.net import Response
from radar.core import MAX_BYTES


def reserve_against_shared_daily_limit(path, barrier, results, index):
    try:
        with Governor(path, now=lambda:100000, jitter=lambda:0, day_limit=1) as governor:
            barrier.wait(timeout=10)
            try:
                governor.reserve(f'process-{index}', f'isolated-service-{index}')
                results.put('reserved')
            except Deferred as exc:
                results.put(exc.reason)
    except Exception as exc:
        results.put(f'error:{type(exc).__name__}:{exc}')


def reserve_against_shared_service_limit(path, barrier, results, index):
    try:
        with Governor(path, now=lambda:100000 + index * 6, jitter=lambda:0,
                      day_limit=500, service_limit=1) as governor:
            barrier.wait(timeout=10)
            # Advance the fixture clock past the five-second pacing interval;
            # all workers still contend on the same persisted service budget.
            time.sleep(index * 0.1)
            try:
                governor.reserve(f'process-{index}', 'shared-service')
                results.put('reserved')
            except Deferred as exc:
                results.put(exc.reason)
    except Exception as exc:
        results.put(f'error:{type(exc).__name__}:{exc}')


class StrategyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)
        guard = patch.object(socket.socket, 'connect', side_effect=AssertionError('no network'))
        guard.start(); self.addCleanup(guard.stop)

    def test_github_hourly_budget_persists_across_runs_and_restart(self):
        clock = [100000.0]
        db = self.path/'budget.sqlite3'
        with Governor(db, now=lambda:clock[0], jitter=lambda:0) as g:
            for i in range(30):
                g.reserve(str(i), 'github'); clock[0] += 7
        with Governor(db, now=lambda:clock[0], jitter=lambda:0) as g:
            with self.assertRaises(Deferred) as caught: g.reserve('new-run', 'github')
            self.assertEqual(caught.exception.reason, 'service_hour_budget')
            self.assertEqual(caught.exception.next_at, 103600)
            clock[0] = 103600
            g.reserve('new-run', 'github')
            self.assertEqual(g.con.execute('SELECT count(*) FROM attempts').fetchone()[0],31)

    def test_provider_daily_budgets_and_default_domain_ceiling(self):
        for service, ceiling in [('github',120),('bsky.app',200),('hn',120),('arxiv.org',20),('blog.example',20)]:
            with self.subTest(service=service), Governor(self.path/(service+'.sqlite3'),now=lambda:100000,jitter=lambda:0) as g:
                g.con.executemany('INSERT INTO attempts VALUES (?,?,?)', [('old',service,98000)]*ceiling)
                g.con.commit()
                with self.assertRaises(Deferred) as caught:g.reserve('new',service)
                self.assertEqual(caught.exception.reason,'service_day_budget')
                self.assertEqual(caught.exception.next_at,184400)
                self.assertEqual(g.day_limit,500)

    def test_global_daily_budget_reservations_are_atomic_across_processes(self):
        db = self.path/'concurrent-budget.sqlite3'
        # Initialize tables before the workers contend for the same global cap.
        with Governor(db, now=lambda:100000, jitter=lambda:0, day_limit=1):
            pass
        context = multiprocessing.get_context('spawn')
        workers = 8
        barrier = context.Barrier(workers)
        results = context.Queue()
        processes = [context.Process(target=reserve_against_shared_daily_limit,
                                     args=(str(db), barrier, results, index))
                     for index in range(workers)]
        for process in processes:
            process.start()
        observed = [results.get(timeout=20) for _ in processes]
        for process in processes:
            process.join(timeout=5)
            self.assertFalse(process.is_alive())
            self.assertEqual(process.exitcode, 0)
        self.assertEqual(observed.count('reserved'), 1)
        self.assertEqual(observed.count('installation_day_budget'), workers - 1)
        self.assertFalse(any(result.startswith('error:') for result in observed), observed)
        with Governor(db, now=lambda:100000, jitter=lambda:0, day_limit=1) as governor:
            self.assertEqual(governor.con.execute('SELECT count(*) FROM attempts').fetchone()[0], 1)

    def test_service_daily_budget_reservations_are_atomic_across_processes(self):
        db = self.path/'concurrent-service-budget.sqlite3'
        with Governor(db, now=lambda:100000, jitter=lambda:0, service_limit=1):
            pass
        context = multiprocessing.get_context('spawn')
        workers = 8
        barrier = context.Barrier(workers)
        results = context.Queue()
        processes = [context.Process(target=reserve_against_shared_service_limit,
                                     args=(str(db), barrier, results, index))
                     for index in range(workers)]
        for process in processes:
            process.start()
        observed = [results.get(timeout=20) for _ in processes]
        for process in processes:
            process.join(timeout=5)
            self.assertFalse(process.is_alive())
            self.assertEqual(process.exitcode, 0)
        self.assertEqual(observed.count('reserved'), 1)
        self.assertEqual(observed.count('service_day_budget'), workers - 1)
        self.assertFalse(any(result.startswith('error:') for result in observed), observed)
        with Governor(db, now=lambda:100048, jitter=lambda:0, service_limit=1) as governor:
            self.assertEqual(governor.con.execute('SELECT count(*) FROM attempts WHERE service=?',
                                                  ('shared-service',)).fetchone()[0], 1)

    def test_activity_and_releases_never_consume_newspaper_requests(self):
        with Application(self.path/'data',transport=lambda *a:self.fail('excluded endpoint fetched')) as app:
            activity=next(i for i,p in app.plans.items() if p['adapter_id']=='github_activity')
            app.approve(activity);app.approve('github-codex')
            result=app.collect_for_digest('ai-engineering')
            self.assertEqual(result['request_count'],0)
            self.assertEqual(result['approved_relevant_channels'],0)
            self.assertEqual(result['editorially_excluded_channels'],2)
            person=next(p for p in app.people_coverage('ai-engineering')['people'] if activity in [c['id'] for c in p['channels']])
            self.assertNotIn(activity,person['eligible_channels'])
            self.assertIn(activity,person['activity_only_channels'])

    def test_quota_403_waits_without_permanent_service_block(self):
        with Collector(self.path/'http.sqlite3',now=lambda:100000,transport=lambda *a:Response(403,{
            'x-ratelimit-remaining':'0','x-ratelimit-reset':'104000','retry-after':'5000'},b'')) as reader:
            reader.approve('github-codex')
            result=reader.fetch('github-codex')
            self.assertEqual(result.state,'rate_limited')
            self.assertFalse(reader.con.execute('SELECT 1 FROM service_blocks').fetchone())
            self.assertEqual(reader.con.execute('SELECT until FROM cooldowns').fetchone()[0],105000)

    def test_deferrals_expose_exact_reason_and_deadline(self):
        with Collector(self.path/'defer.sqlite3',now=lambda:100000,service_limit=1,
                       transport=lambda *a:Response(200,{'content-type':'application/json'},b'[]')) as reader:
            reader.approve('github-codex')
            reader.reserve('previous','github')
            reader.con.execute('DELETE FROM starts'); reader.con.commit()
            _, status=reader.collect('github-codex')
            self.assertEqual(status['deferral_reason'],'service_day_budget')
            self.assertEqual(status['next_at'],186400)

    def test_run_byte_budget_resumes_from_persisted_usage(self):
        calls=[]
        wire=lambda url,headers:(calls.append(url) or Response(200,{'content-type':'application/json'},b'{}'))
        db=self.path/'run-bytes.sqlite3'
        with patch('radar.collect.RUN_BYTE_LIMIT',MAX_BYTES+2):
            with Collector(db,now=lambda:100000,jitter=lambda:0,transport=wire,sleep=lambda _:None) as reader:
                first='github-codex';reader.approve(first);reader.run_id='durable-job'
                self.assertEqual(reader.fetch(first).state,'fetched')
                self.assertEqual(reader.run_bytes('durable-job'),2)
            with Collector(db,now=lambda:100000,jitter=lambda:0,transport=wire,sleep=lambda _:None) as reader:
                second='person-bsky-thorstenball';reader.approve(second);reader.run_id='durable-job'
                result=reader.fetch(second)
                self.assertEqual((result.state,result.deferral_reason),('deferred_budget','run_bytes'))
                self.assertEqual(reader.run_bytes('durable-job'),2)
        self.assertEqual(len(calls),1)

    def test_failed_transport_releases_reserved_run_bytes(self):
        calls=[]
        def wire(url,headers):
            calls.append(url)
            if len(calls)==1: raise OSError('fixture failure')
            return Response(200,{'content-type':'application/json'},b'{}')
        with patch('radar.collect.RUN_BYTE_LIMIT',MAX_BYTES+2):
            with Collector(self.path/'failed-run-bytes.sqlite3',now=lambda:100000,jitter=lambda:0,
                           transport=wire,sleep=lambda _:None) as reader:
                reader.run_id='job';reader.approve('github-codex')
                self.assertEqual(reader.fetch('github-codex').state,'failed')
                self.assertEqual(reader.run_bytes('job'),0)
                reader.approve('person-bsky-thorstenball')
                self.assertEqual(reader.fetch('person-bsky-thorstenball').state,'fetched')
                self.assertEqual(reader.run_bytes('job'),2)
        self.assertEqual(len(calls),2)

    def test_saved_activity_is_excluded_even_when_it_contains_technical_text(self):
        from radar.core import Item
        from datetime import datetime, timezone
        with Application(self.path/'saved',now=lambda:100000) as app:
            source=next(i for i,p in app.plans.items() if p['adapter_id']=='github_activity')
            plan=app.plans[source]; app.approve(source)
            item=Item(plan['record_ids'][0],'https://example.org/agents','Agent skills workflows',
                      datetime.fromtimestamp(99900,timezone.utc).isoformat(),description='Detailed agent skills discussion.',
                      channel_provenance=tuple((source,r,True) for r in plan['record_ids']))
            app.store.save_items([item])
            from radar.articles import _saved_items
            self.assertEqual(_saved_items(app,'ai-engineering',24)[0],[])

    def test_services_share_a_run_instead_of_one_consuming_every_slot(self):
        from radar.scheduler import collect_selected
        clock=[100000.0]; calls=[]
        def wire(url,headers):
            calls.append(url)
            return Response(200,{'content-type':'application/json'},b'[]' if 'github' in url else b'{"feed":[]}')
        with Application(self.path/'fair',now=lambda:clock[0],sleep=lambda s:clock.__setitem__(0,clock[0]+s),
                         jitter=lambda:0,run_limit=2,transport=wire) as app:
            authors=[i for i,p in app.plans.items() if p['adapter_id']=='github_activity'][:3]
            bsky=next(i for i,p in app.plans.items() if p['adapter_id']=='bsky_author_feed')
            for source in authors+[bsky]:app.approve(source)
            collect_selected(app,authors+[bsky])
            self.assertEqual(len(calls),2)
            self.assertTrue(any('public.api.bsky.app' in url for url in calls))

    def test_cooling_source_does_not_delay_available_digest(self):
        from radar.background import BackgroundCollection
        from publication_fixture import bsky_body
        clock=[100000.0];calls=[]
        def wire(url,headers):
            calls.append(url)
            return Response(200,{'content-type':'application/json'},b'{"feed":[]}')
        with Application(self.path/'jobs',now=lambda:clock[0],transport=wire,jitter=lambda:0) as app:
            source=next(i for i,p in app.plans.items() if p['adapter_id']=='bsky_author_feed')
            app.approve(source);app.cooldown('bsky.app',100100)
            worker=BackgroundCollection(app,clock=app.now)
            self.assertTrue(worker.request_digest('ai-engineering','primary'))
            worker.thread.join(5)
            self.assertFalse(worker.busy)
            row=app.con.execute('SELECT state,window_end FROM collection_jobs').fetchone()
            self.assertEqual(row,('completed',100000))
            import json
            article=json.loads(app.con.execute('SELECT article FROM digest_articles').fetchone()[0])
            self.assertTrue(article['coverage']['preliminary'])
            self.assertEqual(article['coverage']['deferred_channels'],1)
            self.assertEqual(calls,[])
            worker.close()

    def test_new_bluesky_declarations_are_identity_bound_and_unapproved(self):
        import json
        from radar.channels import ADAPTERS
        with Application(self.path/'authors') as app:
            for source,handle in [('person-bsky-mitsuhiko','mitsuhiko.at'),('person-bsky-steipete','steipete.me')]:
                plan=app.plans[source]
                body={'feed':[{'post':{'uri':'at://did:plc:fixture/app.bsky.feed.post/3lq5abc123456',
                      'cid':'fixture','author':{'did':'did:plc:fixture','handle':handle},
                      'record':{'text':'Agent context experiment','createdAt':'2026-12-02T01:00:00Z'},
                      'indexedAt':'2026-12-02T01:00:01Z'}}]}
                items=ADAPTERS['bsky_author_feed'](json.dumps(body).encode(),plan['record_ids'][0],base_url=plan['endpoint'])
                self.assertEqual(items[0].author,handle)
                self.assertNotIn(source,app.approved())
                body['feed'][0]['post']['author']['handle']='wrong.example'
                self.assertEqual(ADAPTERS['bsky_author_feed'](json.dumps(body).encode(),plan['record_ids'][0],base_url=plan['endpoint']),[])
            self.assertEqual(len(app.people_coverage('ai-engineering')['people']),101)

    def test_saved_author_material_retains_channel_provenance(self):
        from radar.articles import _saved_items
        from radar.core import Item
        from datetime import datetime,timezone
        with Application(self.path/'provenance',now=lambda:100000) as app:
            source='person-bsky-thorstenball';plan=app.plans[source];app.approve(source)
            item=Item(plan['record_ids'][0],'https://example.org/p','Agent harness experiment',
                datetime.fromtimestamp(99900,timezone.utc).isoformat(),description='Measured agent tool failures.',
                channel_provenance=((source,plan['record_ids'][0],True),))
            app.store.save_items([item])
            saved,_=_saved_items(app,'ai-engineering',24)
            self.assertEqual(saved[0].channel_provenance,item.channel_provenance)
