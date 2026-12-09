import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from radar import collection_jobs
from radar.app import Application


class ActivePresetCollectionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.now = 1_800_000_000
        self.app = self.enterContext(Application(Path(self.temp.name) / 'data', now=lambda: self.now))
        self.app.select_channels('ai-engineering')
        self.app.approve('simon')
        collection_jobs.initialize(self.app.con)

    def test_due_manifest_is_frozen_and_attempts_survive_resume(self):
        collection_jobs.create(self.app, 'fixed-window', 'ai-engineering', 'primary', 'en')
        row = self.app.con.execute(
            'SELECT manifest FROM collection_jobs WHERE id=?', ('fixed-window',)).fetchone()
        manifest = json.loads(row[0])
        self.assertEqual(list(manifest), ['simon'])
        frozen = json.loads(self.app.con.execute(
            'SELECT snapshot FROM collection_job_snapshots WHERE job=?', ('fixed-window',)).fetchone()[0])
        self.assertEqual(frozen['expected_sources'], ['simon'])
        self.assertEqual(next(p for p in frozen['plans'] if p['source'] == 'simon')['decision'], 'due')
        self.assertEqual(frozen['window_end'], self.now)

        deferred = {'source': 'simon', 'endpoint': self.app.plans['simon']['endpoint'],
                    'channels': ['simon'], 'state': 'deferred_budget', 'attempts': 0,
                    'scheduled': True, 'parsed': False, 'deferral_reason': 'daily_budget',
                    'next_at': self.now + 60}
        fetched = {**deferred, 'state': 'fetched', 'attempts': 1, 'next_at': None,
                   'deferral_reason': None, 'eligible_identities': ['sources:fixture']}
        with patch.object(self.app, 'collect_for_digest', side_effect=[
                {'outcomes': [deferred]}, {'outcomes': [fetched]}]):
            first = collection_jobs.advance(self.app, 'fixed-window')
            self.assertEqual(first['due_plan_count'], 1)
            self.assertEqual(first['collection_status'], 'partial')
            with self.app.con:
                self.app.con.execute("UPDATE collection_jobs SET state='collecting' WHERE id='fixed-window'")
            second = collection_jobs.advance(self.app, 'fixed-window')

        self.assertEqual(second['coverage_snapshot']['expected_sources'], ['simon'])
        self.assertEqual(second['coverage_snapshot']['outcomes']['simon']['state'], 'fetched')
        history = self.app.con.execute(
            'SELECT state,reason FROM collection_job_attempts WHERE job=? ORDER BY id',
            ('fixed-window',)).fetchall()
        self.assertEqual(history, [('deferred_budget', 'daily_budget'), ('fetched', None)])
        self.assertEqual(json.loads(self.app.con.execute(
            'SELECT manifest FROM collection_jobs WHERE id=?', ('fixed-window',)).fetchone()[0]), manifest)

    def test_not_due_plan_is_reported_outside_denominator(self):
        from radar.channels import publication_channel
        source = next(name for name, plan in self.app.plans.items()
                      if name != 'simon' and publication_channel('ai-engineering', plan))
        self.app.approve(source)
        plan = self.app.plans[source]
        with self.app.con:
            self.app.con.execute('INSERT OR REPLACE INTO rotation VALUES (?,?,?,?)',
                                 (plan['endpoint'], 1, self.now - 1, self.now - 1))
        collection_jobs.create(self.app, 'due-only', 'ai-engineering', 'primary', 'en')
        manifest = json.loads(self.app.con.execute(
            'SELECT manifest FROM collection_jobs WHERE id=?', ('due-only',)).fetchone()[0])
        snap = json.loads(self.app.con.execute(
            'SELECT snapshot FROM collection_job_snapshots WHERE job=?', ('due-only',)).fetchone()[0])
        self.assertIn('simon', manifest)
        self.assertNotIn(source, manifest)
        self.assertEqual(next(p for p in snap['plans'] if p['source'] == source)['decision'], 'not_due')
        self.assertEqual(snap['decision_counts']['due'], 1)
        self.assertEqual(snap['decision_counts']['not_due'], 1)
        self.assertEqual(sum(snap['decision_counts'].values()), len(snap['plans']))

    def test_frozen_decision_counts_cover_each_plan_exactly_once(self):
        self.app.disable('simon')
        with patch.object(self.app, 'select_channels'):
            collection_jobs.create(self.app, 'decision-counts', 'ai-engineering', 'primary', 'en')
        snap = json.loads(self.app.con.execute(
            'SELECT snapshot FROM collection_job_snapshots WHERE job=?', ('decision-counts',)).fetchone()[0])
        counts = snap['decision_counts']
        self.assertGreaterEqual(counts['excluded'], 1)
        self.assertEqual(sum(counts.values()), len(snap['plans']))
        self.assertEqual(next(row for row in snap['plans'] if row['source'] == 'simon')['decision'], 'excluded')

    def test_changed_plan_fingerprint_invalidates_job_without_replacing_frozen_set(self):
        collection_jobs.create(self.app, 'changed-plan', 'ai-engineering', 'primary', 'en')
        manifest_before = json.loads(self.app.con.execute(
            'SELECT manifest FROM collection_jobs WHERE id=?', ('changed-plan',)).fetchone()[0])
        snapshot_before = json.loads(self.app.con.execute(
            'SELECT snapshot FROM collection_job_snapshots WHERE job=?', ('changed-plan',)).fetchone()[0])
        self.assertEqual(snapshot_before['created_at'], self.now)
        self.assertEqual(snapshot_before['expected_sources'], sorted(manifest_before))
        self.assertEqual(next(p for p in snapshot_before['plans'] if p['source'] == 'simon')['fingerprint'],
                         manifest_before['simon'])

        self.app.plans['simon']['fingerprint'] = 'changed-configuration-fingerprint'
        with patch.object(self.app, 'select_channels'), \
                patch.object(self.app, 'collect_for_digest', side_effect=AssertionError('stale job collected')):
            result = collection_jobs.advance(self.app, 'changed-plan')

        self.assertIsNone(result)
        self.assertEqual(self.app.con.execute(
            'SELECT state FROM collection_jobs WHERE id=?', ('changed-plan',)).fetchone()[0], 'incomplete')
        manifest_after = json.loads(self.app.con.execute(
            'SELECT manifest FROM collection_jobs WHERE id=?', ('changed-plan',)).fetchone()[0])
        snapshot_after = json.loads(self.app.con.execute(
            'SELECT snapshot FROM collection_job_snapshots WHERE job=?', ('changed-plan',)).fetchone()[0])
        self.assertEqual(manifest_after, manifest_before)
        self.assertEqual(snapshot_after, snapshot_before)

    def test_core_and_secondary_rotation_intervals_are_frozen(self):
        from radar.channels import publication_channel
        core = next(name for name, plan in self.app.plans.items()
                    if name != 'simon' and plan['priority'] == 'core'
                    and publication_channel('ai-engineering', plan))
        self.app.approve(core)
        for source in ('simon', core):
            plan = self.app.plans[source]
            with self.app.con:
                self.app.con.execute('INSERT OR REPLACE INTO rotation VALUES (?,?,?,?)',
                                     (plan['endpoint'], 1, self.now - 86400, self.now - 86400))
        collection_jobs.create(self.app, 'tiered', 'ai-engineering', 'primary', 'en')
        snap = json.loads(self.app.con.execute(
            'SELECT snapshot FROM collection_job_snapshots WHERE job=?', ('tiered',)).fetchone()[0])
        by_source = {p['source']: p for p in snap['plans']}
        self.assertEqual(by_source[core]['decision'], 'due')
        self.assertEqual(by_source[core]['rotation_policy'], 'configured_minimum_poll')
        self.assertEqual(by_source['simon']['decision'], 'not_due')
        self.assertEqual(by_source['simon']['rotation_interval_seconds'], 172800)
        self.assertEqual(by_source['simon']['rotation_policy'], 'secondary_alternate_day')

    def test_removed_plan_is_kept_as_a_catalog_gap(self):
        collection_jobs.create(self.app, 'before-removal', 'ai-engineering', 'primary', 'en')
        self.app.plans.pop('simon')
        with patch.object(self.app, 'select_channels'):
            collection_jobs.create(self.app, 'after-removal', 'ai-engineering', 'primary', 'en')
        snap = json.loads(self.app.con.execute(
            'SELECT snapshot FROM collection_job_snapshots WHERE job=?', ('after-removal',)).fetchone()[0])
        removed = next(p for p in snap['plans'] if p['source'] == 'simon')
        self.assertEqual(removed['decision'], 'excluded')
        self.assertEqual(removed['reason'], 'removed_from_active_preset')
        self.assertNotIn('simon', snap['expected_sources'])

    def test_fresh_cache_evidence_manual_exclusion_and_unqualified_plan(self):
        plan = self.app.plans['simon']
        with self.app.con:
            self.app.con.execute('INSERT OR REPLACE INTO fetch_cache VALUES (?,?,?,?,?)',
                                 (plan['endpoint'], b'fixture', None, None, self.now + 600))
            self.app.con.execute('INSERT OR REPLACE INTO source_health(url,state,failures,checked_at) VALUES (?,?,?,?)',
                                 (plan['endpoint'], 'fetched', 0, self.now - 75))
        collection_jobs.create(self.app, 'cache-evidence', 'ai-engineering', 'primary', 'en')
        snap = json.loads(self.app.con.execute(
            'SELECT snapshot FROM collection_job_snapshots WHERE job=?', ('cache-evidence',)).fetchone()[0])
        cached = next(p for p in snap['plans'] if p['source'] == 'simon')
        self.assertTrue(cached['cache_fresh'])
        self.assertEqual(cached['cache_age_seconds'], 75)
        self.assertEqual(len(cached['cache_fingerprint']), 64)

        self.app.disable('simon')
        collection_jobs.create(self.app, 'excluded', 'ai-engineering', 'primary', 'en')
        excluded = json.loads(self.app.con.execute(
            'SELECT snapshot FROM collection_job_snapshots WHERE job=?', ('excluded',)).fetchone()[0])
        self.assertEqual(next(p for p in excluded['plans'] if p['source'] == 'simon')['decision'], 'excluded')

        self.app.approve('simon')
        with patch.object(self.app, 'select_channels'):
            self.app.plans['simon']['publication_qualified'] = False
            collection_jobs.create(self.app, 'unqualified', 'ai-engineering', 'primary', 'en')
        unqualified = json.loads(self.app.con.execute(
            'SELECT snapshot FROM collection_job_snapshots WHERE job=?', ('unqualified',)).fetchone()[0])
        self.assertEqual(next(p for p in unqualified['plans'] if p['source'] == 'simon')['reason'], 'unqualified')

        self.app.plans['simon']['publication_qualified'] = True
        with self.app.con:
            self.app.con.execute('UPDATE source_health SET state=?,error_code=? WHERE url=?',
                                 ('stale', 'endpoint_gone', plan['endpoint']))
        with patch.object(self.app, 'select_channels'):
            collection_jobs.create(self.app, 'stale', 'ai-engineering', 'primary', 'en')
        stale = json.loads(self.app.con.execute(
            'SELECT snapshot FROM collection_job_snapshots WHERE job=?', ('stale',)).fetchone()[0])
        stale_plan = next(p for p in stale['plans'] if p['source'] == 'simon')
        self.assertEqual(stale_plan['decision'], 'blocked')
        self.assertEqual(stale_plan['health_error_code'], 'endpoint_gone')

        self.app.plans['simon']['access'] = 'authorized_optional'
        self.app.plans['simon']['auth_required'] = True
        with patch.object(self.app, 'select_channels'):
            collection_jobs.create(self.app, 'no-free', 'ai-engineering', 'primary', 'en')
        no_free = json.loads(self.app.con.execute(
            'SELECT snapshot FROM collection_job_snapshots WHERE job=?', ('no-free',)).fetchone()[0])
        self.assertEqual(next(p for p in no_free['plans'] if p['source'] == 'simon')['decision'], 'no_free_channel')

    def test_due_outcomes_have_stable_primary_states(self):
        cases = [
            ('fetched', {'eligible_identities': ['sources:fixture']}, 'fetched', 'complete'),
            ('fetched', {'eligible_identities': []}, 'checked_quiet', 'complete'),
            ('cached', {}, 'cache_satisfied', 'complete'),
            ('failed', {'error_code': 'upstream_unavailable'}, 'unavailable', 'partial'),
            ('cooldown', {'deferral_reason': 'service_cooldown'}, 'deferred_cooldown', 'partial'),
            ('deferred_budget', {'deferral_reason': 'daily_budget'}, 'deferred_budget', 'partial'),
            ('not_checked', {}, 'pending', 'partial'),
        ]
        for index, (native, details, expected, overall) in enumerate(cases):
            job = f'outcome-{index}'
            collection_jobs.create(self.app, job, 'ai-engineering', 'primary', 'en')
            outcome = {'source': 'simon', 'endpoint': self.app.plans['simon']['endpoint'],
                       'channels': ['simon'], 'state': native, 'attempts': 0,
                       'scheduled': True, 'parsed': native in ('fetched', 'cached', 'unchanged'), **details}
            with patch.object(self.app, 'collect_for_digest', return_value={
                    'outcomes': [] if native == 'not_checked' else [outcome]}):
                result = collection_jobs.advance(self.app, job)
            self.assertEqual(result['collection_status'], overall)
            self.assertEqual(result['coverage_snapshot']['outcomes']['simon']['state'], expected)

    def test_duplicate_collector_outcomes_fail_closed_with_one_attempt_record(self):
        collection_jobs.create(self.app, 'duplicate-outcomes', 'ai-engineering', 'primary', 'en')
        common = {'source': 'simon', 'endpoint': self.app.plans['simon']['endpoint'],
                  'channels': ['simon'], 'attempts': 1, 'scheduled': True, 'parsed': True}
        outcomes = [
            {**common, 'state': 'fetched', 'eligible_identities': ['sources:fixture']},
            {**common, 'state': 'fetched', 'eligible_identities': ['sources:other']},
        ]
        with patch.object(self.app, 'collect_for_digest', return_value={'outcomes': outcomes}):
            result = collection_jobs.advance(self.app, 'duplicate-outcomes')

        primary = result['coverage_snapshot']['outcomes']['simon']
        self.assertEqual(primary['state'], 'unavailable')
        self.assertEqual(primary['error_code'], 'duplicate_source_outcome')
        attempts = self.app.con.execute(
            'SELECT state,error_code,reason FROM collection_job_attempts WHERE job=? AND source=?',
            ('duplicate-outcomes', 'simon')).fetchall()
        self.assertEqual(attempts, [('failed', 'duplicate_source_outcome',
                                     'collector_returned_multiple_outcomes')])

    def test_resuming_terminal_job_does_not_collect_or_append_attempts(self):
        collection_jobs.create(self.app, 'terminal-replay', 'ai-engineering', 'primary', 'en')
        terminal = {'source': 'simon', 'endpoint': self.app.plans['simon']['endpoint'],
                    'channels': ['simon'], 'state': 'fetched', 'attempts': 1,
                    'scheduled': True, 'parsed': True,
                    'eligible_identities': ['sources:fixture']}
        with self.app.con:
            self.app.con.execute('UPDATE collection_jobs SET outcomes=? WHERE id=?',
                                 (json.dumps({'simon': terminal}), 'terminal-replay'))
            self.app.con.execute(
                'INSERT INTO collection_job_attempts '
                '(job,source,happened_at,state,tier,outcome) VALUES (?,?,?,?,?,?)',
                ('terminal-replay', 'simon', self.now, 'fetched', 'core', json.dumps(terminal)))

        with patch.object(self.app, 'collect_for_digest',
                          side_effect=AssertionError('terminal source must not be recollected')):
            result = collection_jobs.advance(self.app, 'terminal-replay')

        self.assertEqual(result['coverage_snapshot']['outcomes']['simon']['state'], 'fetched')
        self.assertEqual(self.app.con.execute(
            'SELECT count(*) FROM collection_job_attempts WHERE job=?',
            ('terminal-replay',)).fetchone()[0], 1)

    def test_restart_keeps_snapshot_identity_and_request_reservations(self):
        data = Path(self.temp.name) / 'restart-data'
        cooldown_until = self.now + 600
        with Application(data, now=lambda: self.now) as first:
            first.select_channels('ai-engineering')
            first.approve('simon')
            collection_jobs.initialize(first.con)
            first.cooldown(first.plans['simon']['service'], cooldown_until)
            collection_jobs.create(first, 'restart-job', 'ai-engineering', 'primary', 'en')
            before = json.loads(first.con.execute(
                'SELECT snapshot FROM collection_job_snapshots WHERE job=?', ('restart-job',)).fetchone()[0])
            simon_snapshot = next(plan for plan in before['plans'] if plan['source'] == 'simon')
            self.assertEqual(simon_snapshot['cooldown_until'], cooldown_until)
            with first.con:
                first.con.execute('INSERT INTO attempts VALUES (?,?,?)',
                                  ('restart-job', first.plans['simon']['service'], self.now))
        with Application(data, now=lambda: self.now) as resumed:
            resumed.select_channels('ai-engineering')
            collection_jobs.initialize(resumed.con)
            outcome = {'source': 'simon', 'endpoint': resumed.plans['simon']['endpoint'],
                       'channels': ['simon'], 'state': 'deferred_budget', 'attempts': 0,
                       'scheduled': True, 'parsed': False, 'deferral_reason': 'daily_budget',
                       'next_at': self.now + 300}
            with patch.object(resumed, 'collect_for_digest', return_value={'outcomes': [outcome]}):
                result = collection_jobs.advance(resumed, 'restart-job')
            after = result['coverage_snapshot']
            self.assertEqual(after['expected_sources'], before['expected_sources'])
            self.assertEqual(after['preset_version'], before['preset_version'])
            self.assertEqual(after['window_end'], before['window_end'])
            self.assertEqual(after['plans'], before['plans'])
            self.assertEqual(resumed.con.execute(
                'SELECT id FROM collection_jobs WHERE id=?', ('restart-job',)).fetchone(),
                ('restart-job',))
            self.assertEqual(resumed.con.execute('SELECT count(*) FROM attempts WHERE run=?',
                                                 ('restart-job',)).fetchone()[0], 1)
            self.assertEqual(resumed.con.execute('SELECT count(*) FROM collection_job_attempts WHERE job=?',
                                                 ('restart-job',)).fetchone()[0], 1)
            self.assertEqual(resumed.con.execute('SELECT until FROM cooldowns WHERE service=?',
                                                 (resumed.plans['simon']['service'],)).fetchone()[0],
                             cooldown_until)
            from radar.scheduler import collection_readiness
            readiness = collection_readiness(resumed)
            simon = next(row for row in readiness['blocked'] if row['source'] == 'simon')
            self.assertEqual(simon['next_eligible_fetch_at'],
                             '2027-01-15T08:10:00+00:00')
            self.assertEqual(simon['next_fetch_wait_reason'], 'service_cooldown')
            from radar.governor import Deferred
            with self.assertRaises(Deferred) as deferred:
                resumed.reserve('restart-job', resumed.plans['simon']['service'])
            self.assertEqual(deferred.exception.reason, 'service_cooldown')
            self.assertEqual(deferred.exception.next_at, cooldown_until)
            self.now = cooldown_until
            resumed.reserve('restart-job', resumed.plans['simon']['service'])

    def test_run_budget_keeps_unreached_due_plans_and_reservation_after_restart(self):
        data = Path(self.temp.name) / 'bounded-run-data'
        calls = []

        def transport(url, headers):
            calls.append(url)
            from radar.net import Response
            return Response(200, {'content-type': 'text/plain'}, b'User-agent: *\nAllow: /\n')

        expected = ['armin-ronacher-atom', 'simon']
        with Application(data, now=lambda: self.now, sleep=lambda _: None,
                         run_limit=1, transport=transport,
                         jitter=lambda: 0) as first:
            first.select_channels('ai-engineering')
            for source in expected:
                first.approve(source)
            collection_jobs.initialize(first.con)
            collection_jobs.create(first, 'bounded-run-job', 'ai-engineering', 'primary', 'en')
            frozen = json.loads(first.con.execute(
                'SELECT snapshot FROM collection_job_snapshots WHERE job=?',
                ('bounded-run-job',)).fetchone()[0])
            self.assertEqual(frozen['expected_sources'], expected)
            result = collection_jobs.advance(first, 'bounded-run-job')
            self.assertEqual(result['collection_request_attempts_for_job'], 1)
            self.assertEqual(result['coverage_snapshot']['status'], 'partial')
            self.assertEqual(set(result['coverage_snapshot']['outcomes']), set(expected))
            self.assertEqual({outcome['state'] for outcome in result['coverage_snapshot']['outcomes'].values()},
                             {'deferred_budget'})
            self.assertEqual(len(calls), 1)
            first.configure_ai('ai-engineering', mode='local', model='qwen3.5:4b', activate=True)
            from radar.articles import begin_analysis
            edition = begin_analysis(first, 'bounded-run-job', 'ai-engineering', 'primary',
                                     language='en', collection=result, window_end=self.now)
            self.assertEqual(edition['collection']['coverage_snapshot']['expected_sources'], expected)
            self.assertEqual(edition['collection']['coverage_snapshot']['status'], 'partial')
            self.assertEqual(set(edition['collection']['coverage_snapshot']['outcomes']), set(expected))
            self.assertEqual(edition['context']['counts']['collection_status'], 'partial')

        calls.clear()
        with Application(data, now=lambda: self.now, sleep=lambda _: None,
                         run_limit=1, transport=transport,
                         jitter=lambda: 0) as resumed:
            collection_jobs.initialize(resumed.con)
            result = collection_jobs.advance(resumed, 'bounded-run-job')
            self.assertEqual(result['collection_request_attempts_for_job'], 1)
            self.assertEqual(set(result['coverage_snapshot']['outcomes']), set(expected))
            attempts = resumed.con.execute(
                'SELECT state,reason FROM collection_job_attempts WHERE job=? ORDER BY id',
                ('bounded-run-job',)).fetchall()
            self.assertEqual(len(attempts), 4)
            self.assertTrue(all(state == 'deferred_budget' and reason == 'run_budget'
                                for state, reason in attempts[2:]))
            self.assertEqual(calls, [])

    def test_duration_budget_keeps_due_sources_in_denominator(self):
        self.app.approve('armin-ronacher-atom')
        job='duration-budget-job-two'
        collection_jobs.create(self.app, job, 'ai-engineering', 'primary', 'en')
        frozen = json.loads(self.app.con.execute(
            'SELECT snapshot FROM collection_job_snapshots WHERE job=?',
            (job,)).fetchone()[0])
        self.assertEqual(frozen['expected_sources'], ['armin-ronacher-atom', 'simon'])
        with self.app.con:
            self.app.con.execute('INSERT INTO run_active_time VALUES (?,?)',(job,900))
        with patch.object(self.app, 'transport', side_effect=AssertionError('expired pass must not fetch')):
            result = collection_jobs.advance(self.app, job)

        self.assertEqual(result['coverage_snapshot']['status'], 'partial')
        self.assertEqual(set(result['coverage_snapshot']['outcomes']), set(frozen['expected_sources']))
        self.assertTrue(all(row['state'] == 'deferred_budget'
                            and row['deferral_reason'] == 'run_duration'
                            for row in result['coverage_snapshot']['outcomes'].values()))
        attempts = self.app.con.execute(
            'SELECT source,state,reason FROM collection_job_attempts WHERE job=? ORDER BY source',
            (job,)).fetchall()
        self.assertEqual(attempts, [
            ('armin-ronacher-atom', 'deferred_budget', 'run_duration'),
            ('simon', 'deferred_budget', 'run_duration'),
        ])

    def test_active_duration_budget_accumulates_across_job_restart(self):
        data=Path(self.temp.name)/'active-time-restart'
        job='active-time-restart-job'
        mono=[0.0]
        with Application(data,now=lambda:self.now) as first:
            first.select_channels('ai-engineering');first.approve('simon')
            first.monotonic=lambda:mono[0]
            collection_jobs.initialize(first.con)
            collection_jobs.create(first,job,'ai-engineering','primary','en')
            outcome={'source':'simon','endpoint':first.plans['simon']['endpoint'],
                     'channels':['simon'],'state':'deferred_budget','attempts':0,
                     'scheduled':True,'parsed':False,'deferral_reason':'run_budget'}
            def consume_first_pass(*args,**kwargs):
                mono[0]=900
                return {'outcomes':[outcome]}
            with patch.object(first,'collect_for_digest',side_effect=consume_first_pass):
                collection_jobs.advance(first,job)
            self.assertEqual(first.con.execute(
                'SELECT seconds FROM run_active_time WHERE run=?',(job,)).fetchone()[0],900)
            with first.con:
                first.con.execute("UPDATE collection_jobs SET state='collecting' WHERE id=?",(job,))

        outbound=[]
        with Application(data,now=lambda:self.now,
                         transport=lambda *args:outbound.append(args)) as resumed:
            resumed.select_channels('ai-engineering')
            resumed.monotonic=lambda:1000.0  # Process restart does not add downtime.
            collection_jobs.initialize(resumed.con)
            result=collection_jobs.advance(resumed,job)
            self.assertEqual(result['coverage_snapshot']['outcomes']['simon']['deferral_reason'],
                             'run_duration')
            self.assertEqual(resumed.con.execute(
                'SELECT seconds FROM run_active_time WHERE run=?',(job,)).fetchone()[0],900)
        self.assertEqual(outbound,[])

    def test_mixed_fetched_and_missing_outcomes_stay_partial_in_edition_snapshot(self):
        expected = ['armin-ronacher-atom', 'simon']
        self.app.approve('armin-ronacher-atom')
        collection_jobs.create(self.app, 'mixed-coverage-job', 'ai-engineering', 'primary', 'en')
        frozen = json.loads(self.app.con.execute(
            'SELECT snapshot FROM collection_job_snapshots WHERE job=?',
            ('mixed-coverage-job',)).fetchone()[0])
        self.assertEqual(frozen['expected_sources'], expected)

        fetched = {'source': 'simon', 'endpoint': self.app.plans['simon']['endpoint'],
                   'channels': ['simon'], 'state': 'fetched', 'attempts': 1,
                   'scheduled': True, 'parsed': True,
                   'eligible_identities': ['sources:fixture']}
        with patch.object(self.app, 'collect_for_digest', return_value={
                'outcomes': [fetched], 'editorially_excluded_channels': 0}):
            collection = collection_jobs.advance(self.app, 'mixed-coverage-job')

        snapshot = collection['coverage_snapshot']
        self.assertEqual(snapshot['status'], 'partial')
        self.assertEqual(set(snapshot['outcomes']), set(expected))
        self.assertEqual(snapshot['outcomes']['simon']['state'], 'fetched')
        self.assertEqual(snapshot['outcomes']['armin-ronacher-atom']['state'], 'pending')
        counts = collection['channel_outcome_counts']
        self.assertEqual(counts['requested'], len(expected))
        self.assertEqual(counts['fetched_with_relevant_material'], 1)
        self.assertEqual(counts['not_checked'], 1)
        partition = ('fetched_with_relevant_material', 'cache_reused_with_relevant_material',
                     'no_relevant_publication', 'failed', 'deferred', 'not_checked')
        self.assertEqual(sum(counts[key] for key in partition), len(expected))

        self.app.configure_ai('ai-engineering', mode='local', model='qwen3.5:4b', activate=True)
        from radar.articles import begin_analysis
        edition = begin_analysis(self.app, 'mixed-coverage-job', 'ai-engineering', 'primary',
                                 language='en', collection=collection, window_end=self.now)
        saved = edition['collection']['coverage_snapshot']
        self.assertEqual(saved['expected_sources'], expected)
        self.assertEqual(saved['status'], 'partial')
        self.assertEqual({source: outcome['state'] for source, outcome in saved['outcomes'].items()},
                         {'armin-ronacher-atom': 'pending', 'simon': 'fetched'})
        self.assertEqual(edition['context']['counts']['collection_status'], 'partial')
        attempts = self.app.con.execute(
            'SELECT source,state FROM collection_job_attempts WHERE job=? ORDER BY source',
            ('mixed-coverage-job',)).fetchall()
        self.assertEqual(attempts, [('armin-ronacher-atom', 'not_checked'), ('simon', 'fetched')])

    def test_outcome_snapshot_and_attempt_history_commit_atomically(self):
        import sqlite3

        self.app.approve('armin-ronacher-atom')
        job = 'atomic-outcome-ledger'
        collection_jobs.create(self.app, job, 'ai-engineering', 'primary', 'en')
        fetched = {'source':'simon','endpoint':self.app.plans['simon']['endpoint'],
                   'channels':['simon'],'state':'fetched','attempts':1,'scheduled':True,
                   'parsed':True,'eligible_identities':['sources:fixture']}
        with self.app.con:
            self.app.con.execute("""CREATE TRIGGER reject_second_outcome
                BEFORE INSERT ON collection_job_attempts
                WHEN NEW.source='armin-ronacher-atom'
                BEGIN SELECT RAISE(ABORT, 'injected ledger failure'); END""")

        with patch.object(self.app, 'collect_for_digest', return_value={'outcomes':[fetched]}):
            with self.assertRaisesRegex(sqlite3.IntegrityError, 'injected ledger failure'):
                collection_jobs.advance(self.app, job)

        stored = self.app.con.execute('SELECT outcomes FROM collection_jobs WHERE id=?', (job,)).fetchone()[0]
        self.assertEqual(json.loads(stored), {})
        self.assertEqual(self.app.con.execute(
            'SELECT count(*) FROM collection_job_attempts WHERE job=?', (job,)).fetchone()[0], 0)

    def test_partial_collection_outcomes_survive_saved_issue_rendering(self):
        from datetime import datetime, timezone
        from radar.articles import prepare
        from radar.core import Item

        self.app.approve('armin-ronacher-atom')
        source='simon'
        record=self.app.plans[source]['record_ids'][0]
        item=Item(source,'https://example.org/ai-agent-evaluation','AI agent evaluation report',
                  published_at=datetime.fromtimestamp(self.now-60,timezone.utc).isoformat(),
                  author='Simon Willison',
                  description='This evaluation compares open source AI agents on software engineering tasks.',
                  external_id='fixture:ai-agent-evaluation',
                  channel_provenance=((source,record,True),))
        self.app.store.save_items([item])
        job='partial-issue-integration'
        collection_jobs.create(self.app,job,'ai-engineering','primary','en')
        fetched={'source':source,'endpoint':self.app.plans[source]['endpoint'],
                 'channels':[source],'state':'fetched','attempts':1,
                 'scheduled':True,'parsed':True,'eligible_identities':[record]}
        with patch.object(self.app,'collect_for_digest',return_value={
                'outcomes':[fetched],'editorially_excluded_channels':0}):
            collection=collection_jobs.advance(self.app,job)

        self.assertEqual(collection['coverage_snapshot']['status'],'partial')
        self.assertEqual(collection['coverage_snapshot']['outcomes']['armin-ronacher-atom']['state'],'pending')
        self.app.configure_ai('ai-engineering',mode='local',model='qwen3.5:4b',activate=True)
        with patch('radar.inference.verify_local_ollama_model',
                   side_effect=AssertionError('zero analysis budget must stay offline')):
            issue=prepare(self.app,'ai-engineering','primary',language='en',collection=collection,
                          window_end=self.now,analysis_job_id=job,analysis_budget=0,analysis_max_attempts=0)

        article=issue['article']
        self.assertEqual(article['collection_status'],'partial')
        self.assertTrue(article['coverage']['preliminary'])
        self.assertEqual(article['coverage']['coverage_snapshot']['status'],'partial')
        self.assertEqual({source:row['state'] for source,row in
                          article['coverage']['coverage_snapshot']['outcomes'].items()},
                         {'armin-ronacher-atom':'pending','simon':'fetched'})
        self.assertIn('not checked: 1',article['markdown'])
        saved=self.app.con.execute('SELECT article FROM digest_articles WHERE report=?',
                                   (issue['report_id'],)).fetchone()[0]
        self.assertEqual(json.loads(saved)['coverage']['coverage_snapshot'],
                         article['coverage']['coverage_snapshot'])


if __name__ == '__main__':
    unittest.main()
