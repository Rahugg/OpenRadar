import copy
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from contextlib import closing
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch

from radar.app import Application
from radar.core import Item
from radar import editions
from scripts import accept_digest_recovery as harness


class EnvelopeTests(unittest.TestCase):
    def setUp(self):
        directory=self.enterContext(tempfile.TemporaryDirectory())
        self.root=Path(directory)
        self.clock=1000.0
        self.now=lambda: self.clock

    def test_crash_and_restart_cannot_extend_period_or_aggregate_deadline(self):
        path=self.root/'acceptance.json'
        ledger=harness.AcceptanceLedger(path,self.now)
        primary=ledger.start_period('primary')
        self.assertEqual(primary['deadline'],4600)
        self.assertEqual(ledger.data['deadline'],8200)
        # No checkpoint between time spent and abrupt process shutdown.
        self.clock+=3660
        reopened=harness.AcceptanceLedger(path,self.now)
        self.assertEqual(reopened.start_period('primary')['deadline'],4600)
        self.assertFalse(reopened.can_generate('primary'))
        self.assertEqual(reopened.start_period('weekly')['deadline'],8200)
        self.clock=8201
        self.assertFalse(harness.AcceptanceLedger(path,self.now).can_generate('weekly'))

    def test_alternate_directory_cannot_start_a_new_live_envelope(self):
        with patch.object(harness,'LIVE_DIRECTORY',self.root/'approved'), patch.object(harness,'snapshot') as read:
            from contextlib import redirect_stderr
            from io import StringIO
            with redirect_stderr(StringIO()),self.assertRaises(SystemExit):
                harness.main(['--run-local','--directory',str(self.root/'new')],now=self.now)
        read.assert_not_called()
        self.assertFalse((self.root/'new').exists())

    def test_expired_main_records_exhaustion_before_any_existing_snapshot_or_app_io(self):
        path=self.root/'acceptance.json'
        ledger=harness.AcceptanceLedger(path,self.now)
        ledger.start_period('primary')
        (self.root/'isolated-app').mkdir()
        (self.root/'source-snapshot.json').write_text('synthetic sentinel')
        self.clock+=harness.MAX_SECONDS+1
        with patch.object(harness,'LIVE_DIRECTORY',self.root), \
                patch.object(harness,'read_snapshot') as read, \
                patch.object(harness,'check_current_approvals') as approvals, \
                patch.object(harness,'Application') as app, patch('builtins.print'):
            harness.main(['--run-local','--directory',str(self.root)],now=self.now)
        read.assert_not_called();approvals.assert_not_called();app.assert_not_called()
        self.assertEqual({run['status'] for run in harness.AcceptanceLedger(path,self.now).data['runs'].values()},
                         {'exhausted'})

    def test_charged_call_survives_crash_and_temporary_cap_is_not_global(self):
        path=self.root/'acceptance.json'
        ledger=harness.AcceptanceLedger(path,self.now)
        ledger.start_period('primary')
        self.assertEqual(ledger.pass_budget(1,0),1)
        ledger.reserve_call('primary',{'prompt':'synthetic'})
        self.assertEqual(ledger.pass_budget(1,0),0)
        reopened=harness.AcceptanceLedger(path,self.now)
        self.assertEqual(len(reopened.data['calls']),1)
        self.assertEqual(reopened.pass_budget(1,1),1)
        self.assertEqual(reopened.remaining_calls,59)

    def test_main_recovers_committed_report_after_period_deadline_without_new_inference(self):
        args,data_dir,data=self.setup_issue(count=1)
        isolated=self.root/'isolated-app'
        data_dir.rename(isolated)
        data.update(digest='synthetic-snapshot')
        (self.root/'source-snapshot.json').write_text('synthetic snapshot fixture')
        server,calls=self.fake_execution()
        args.max_new_calls=4
        ledger=harness.AcceptanceLedger(self.root/'acceptance.json',self.now)
        ledger.start_period('primary')
        ledger.start_period('weekly').update(status='exhausted',error_code='synthetic_completed_period')
        ledger.persist()
        class CrashAfterCommit(BaseException):
            pass
        with patch.object(harness,'_record_article',side_effect=CrashAfterCommit), self.assertRaises(CrashAfterCommit):
            harness._accept(args,data,isolated,ledger,sleep=lambda _:None)
        with Application(isolated,now=self.now) as app:
            committed=app.con.execute('SELECT report FROM digest_article_jobs WHERE job=?',
                                      (harness._job('primary'),)).fetchone()[0]
        before_calls=len(calls);before_starts=server.call_count
        self.assertEqual(ledger.data['runs']['primary']['status'],'pending')
        self.clock=ledger.data['runs']['primary']['deadline']+1
        with patch.object(harness,'LIVE_DIRECTORY',self.root), \
                patch.object(harness,'read_snapshot',return_value=data),patch.object(harness,'_isolated'):
            harness.main(['--run-local','--directory',str(self.root),'--source-db',str(self.root.parent/'unused-synthetic.sqlite3')],
                         now=self.now)
        resumed=harness.AcceptanceLedger(ledger.path,self.now)
        self.assertEqual(resumed.data['runs']['primary']['status'],'saved_full')
        self.assertEqual(resumed.data['runs']['primary']['report_id'],committed)
        self.assertEqual(resumed.data['runs']['primary']['editorial_acceptance'],'pending_manual_review')
        self.assertEqual(len(calls),before_calls)
        self.assertEqual(server.call_count,before_starts)
        self.assertEqual(resumed.data['calls'],ledger.data['calls'])

    def test_main_exhausts_expired_period_without_report_or_new_inference(self):
        _,data_dir,data=self.setup_issue(count=1)
        data_dir.rename(self.root/'isolated-app')
        data.update(digest='synthetic-snapshot')
        (self.root/'source-snapshot.json').write_text('synthetic snapshot fixture')
        server,calls=self.fake_execution()
        ledger=harness.AcceptanceLedger(self.root/'acceptance.json',self.now)
        ledger.start_period('primary')
        ledger.start_period('weekly').update(status='exhausted',error_code='synthetic_completed_period')
        ledger.persist()
        self.clock=ledger.data['runs']['primary']['deadline']+1
        with patch.object(harness,'LIVE_DIRECTORY',self.root), \
                patch.object(harness,'read_snapshot',return_value=data),patch.object(harness,'_isolated'), \
                patch.object(harness,'_estimate',side_effect=AssertionError('expired period prepared new work')):
            harness.main(['--run-local','--directory',str(self.root),'--source-db',str(self.root.parent/'unused-synthetic.sqlite3')],
                         now=self.now)
        resumed=harness.AcceptanceLedger(ledger.path,self.now)
        self.assertEqual(resumed.data['runs']['primary']['status'],'exhausted')
        self.assertEqual(resumed.data['runs']['primary']['error_code'],'deadline')
        server.assert_not_called();self.assertFalse(calls)

    def test_snapshot_rehash_covers_window_plans_approval_and_content(self):
        snapshot={'version':2,'window_end':100.0,'plans':{'a':{'fingerprint':'fp'}},
                  'approvals':{'a':'fp'},'items':[{'description':'synthetic'}],'public_observations_only':True}
        snapshot['digest']=harness.snapshot_digest(snapshot)
        path=self.root/'snapshot.json';harness.save(path,snapshot)
        self.assertEqual(harness.read_snapshot(path),snapshot)
        for field,value in (('window_end',99),('plans',{}),('approvals',{}),('items',[])):
            with self.subTest(field=field):
                changed=copy.deepcopy(snapshot);changed[field]=value;harness.save(path,changed)
                with self.assertRaisesRegex(ValueError,'snapshot'):
                    harness.read_snapshot(path)

    def test_current_approvals_must_still_match_snapshot_fingerprints(self):
        path=self.root/'public.sqlite3'
        with closing(sqlite3.connect(path)) as con:
            con.execute('CREATE TABLE resolved_channel_registry (radar,source,plan,fingerprint)')
            con.execute('CREATE TABLE channel_approvals (radar,source,fingerprint)')
            con.execute('INSERT INTO resolved_channel_registry VALUES (?,?,?,?)',
                        ('ai-engineering','synthetic','{"adapter_id":"rss","access":"public_allowed","fingerprint":"fp",'
                         '"wired":true,"auth_required":false,"priority":"core"}','fp'))
            con.execute('INSERT INTO channel_approvals VALUES (?,?,?)',('ai-engineering','synthetic','fp'))
            con.commit()
            saved={'approvals':{'synthetic':'fp'}}
            harness.check_current_approvals(path,saved)
            con.execute('DELETE FROM channel_approvals');con.commit()
            with self.assertRaisesRegex(ValueError,'approval'):
                harness.check_current_approvals(path,saved)

    def setup_issue(self, count=2):
        self.clock=1800000000.0
        data_dir=self.root/'app'
        with Application(data_dir,now=self.now) as app:
            app.approve('simon')
            app.configure_ai('ai-engineering',mode='local',model=harness.MODEL,activate=True)
            stamp=datetime.fromtimestamp(self.clock-1,timezone.utc).isoformat()
            app.store.save_items([Item('simon',f'https://example.org/{n}','AI model benchmark',published_at=stamp,
                                       description=f'The AI model tested a fixture in case {n}.',
                                       channel_provenance=(('simon','fixture',True),)) for n in range(count)])
        args=SimpleNamespace(directory=self.root,source_db=self.root/'unused.sqlite3',models_dir=self.root,max_new_calls=1)
        return args,data_dir,{'window_end':self.clock}

    def fake_execution(self):
        calls=[]
        server=self.enterContext(patch.object(harness,'_open_server',return_value=SimpleNamespace(endpoint='synthetic')))
        self.enterContext(patch.object(harness,'check_current_approvals'))
        self.enterContext(patch('radar.inference.verify_local_ollama_model',return_value={'digest':'synthetic'}))
        def generator(provider,model,prompt,**kwargs):
            data=json.loads(prompt.split('\n',1)[1]);calls.append(data)
            paragraph={'text':'Исследователи проверили модель на примерах.','kind':'claim',
                       'evidence_ids':list(data['evidence'])}
            return json.dumps({'category':'research','paragraphs':[paragraph], 'claims':[paragraph],
                               'limitations':[], 'unknowns':[]})
        self.enterContext(patch.object(harness,'_call_provider',side_effect=generator))
        self.enterContext(patch('builtins.print'))
        return server,calls

    def test_one_call_checkpoint_resumes_without_phantom_attempt(self):
        args,data_dir,snapshot=self.setup_issue()
        _,calls=self.fake_execution()
        path=self.root/'acceptance.json';ledger=harness.AcceptanceLedger(path,self.now)
        harness._accept(args,snapshot,data_dir,ledger,sleep=lambda _:None)
        self.assertEqual(len(calls),1)
        self.assertEqual(ledger.data['runs']['primary']['status'],'pending')
        self.assertEqual(ledger.data['runs']['primary']['reason'],'invocation_cap')
        self.clock+=120
        resumed=harness.AcceptanceLedger(path,self.now)
        args.max_new_calls=5
        harness._accept(args,snapshot,data_dir,resumed,sleep=lambda _:None)
        self.assertEqual(resumed.data['runs']['primary']['status'],'saved_full')
        self.assertEqual(resumed.data['runs']['weekly']['status'],'saved_full')
        self.assertEqual(len(calls),4)
        self.assertEqual(len(resumed.data['calls']),len(calls))
        self.assertEqual(resumed.data['runs']['primary']['analysis']['attempts_total'],3)

    def test_hard_total_limit_saves_partial_and_never_restarts_ollama(self):
        args,data_dir,snapshot=self.setup_issue()
        server,calls=self.fake_execution()
        with patch.object(harness,'MAX_CALLS',1):
            path=self.root/'acceptance.json';ledger=harness.AcceptanceLedger(path,self.now)
            harness._accept(args,snapshot,data_dir,ledger,sleep=lambda _:None)
            self.assertEqual(ledger.data['runs']['primary']['status'],'saved_partial')
            self.assertEqual(ledger.data['runs']['weekly']['status'],'exhausted')
            self.assertEqual(len(calls),1)
            harness._accept(args,snapshot,data_dir,harness.AcceptanceLedger(path,self.now),sleep=lambda _:None)
        self.assertEqual(server.call_count,1)

    def test_expired_aggregate_resume_rejects_server_before_startup(self):
        args,data_dir,snapshot=self.setup_issue()
        server,calls=self.fake_execution()
        path=self.root/'acceptance.json';ledger=harness.AcceptanceLedger(path,self.now)
        ledger.start_period('primary')
        self.clock+=harness.MAX_SECONDS+1
        resumed=harness.AcceptanceLedger(path,self.now)
        harness._accept(args,snapshot,data_dir,resumed,sleep=lambda _:None)
        server.assert_not_called()
        self.assertFalse(calls)
        self.assertTrue(all(run['status']=='exhausted' for run in resumed.data['runs'].values()))

    def test_unavailable_server_after_restart_saves_previously_checked_sections(self):
        args,data_dir,snapshot=self.setup_issue()
        server,calls=self.fake_execution()
        path=self.root/'acceptance.json';ledger=harness.AcceptanceLedger(path,self.now)
        harness._accept(args,snapshot,data_dir,ledger,sleep=lambda _:None)
        self.assertEqual(len(calls),1)
        server.side_effect=OSError('synthetic unavailable server')
        args.max_new_calls=10
        resumed=harness.AcceptanceLedger(path,self.now)
        harness._accept(args,snapshot,data_dir,resumed,sleep=lambda _:None)
        self.assertEqual(len(calls),1)
        self.assertEqual(resumed.data['runs']['primary']['status'],'saved_partial')
        self.assertEqual(resumed.data['runs']['primary']['analysis']['terminal_reason'],'local_model_verification_failed')

    def test_weekly_preflight_reports_only_aggregate_calls_left_after_daily(self):
        args,data_dir,snapshot=self.setup_issue(count=20)
        ledger=harness.AcceptanceLedger(self.root/'acceptance.json',self.now)
        ledger.start_period('primary')['status']='saved_full'
        ledger.data['calls']=[{'index':index,'period':'primary'} for index in range(1,51)]
        ledger.persist()
        server,calls=self.fake_execution()
        server.side_effect=ValueError('synthetic admission stop after preflight')
        harness._accept(args,snapshot,data_dir,ledger,sleep=lambda _:None)
        estimate=ledger.data['runs']['weekly']['preflight']
        self.assertEqual(estimate['story_units'],20)
        self.assertEqual(estimate['remaining_attempts'],10)
        self.assertEqual(estimate['deferred_story_units'],10)
        self.assertFalse(calls)

    @patch.object(editions,'PROFILE','durable-edition-7-source-fragments')
    def test_explicit_profile_migration_resumes_same_job_after_four_charged_calls(self):
        args,data_dir,data=self.setup_issue(count=6)
        data['digest']='synthetic-snapshot'
        args.max_new_calls=4
        server,calls=self.fake_execution()
        ledger=harness.AcceptanceLedger(self.root/'acceptance.json',self.now)
        ledger.data['snapshot_digest']=data['digest'];ledger.persist()
        with patch.object(editions,'PROFILE','durable-edition-6-source-fragments'):
            harness._accept(args,data,data_dir,ledger,sleep=lambda _:None)
        self.assertEqual(len(calls),4)
        self.assertEqual(ledger.data['runs']['primary']['status'],'pending')
        before=json.loads(json.dumps(ledger.data))
        with Application(data_dir,now=self.now) as app:
            frozen=editions.lookup(app.con,harness._job('primary'))
            results=app.con.execute('SELECT number,result FROM edition_attempts ORDER BY number').fetchall()
        args.migrate_profile_6_to_7=True;args.max_new_calls=1
        self.clock+=10
        harness._accept(args,data,data_dir,ledger,sleep=lambda _:None)
        self.assertEqual(len(calls),5)
        self.assertEqual(ledger.data['calls'][:4],before['calls'])
        self.assertEqual(ledger.data['deadline'],before['deadline'])
        self.assertEqual(ledger.data['runs']['primary']['deadline'],before['runs']['primary']['deadline'])
        self.assertEqual(ledger.data['runs']['primary']['preflight']['attempts_total'],4)
        self.assertEqual(ledger.data['runs']['primary']['status'],'pending')
        with Application(data_dir,now=self.now) as app:
            resumed=editions.lookup(app.con,harness._job('primary'))
            self.assertEqual((resumed['corpus_hash'],resumed['deadline'],resumed['started_at']),
                             (frozen['corpus_hash'],frozen['deadline'],frozen['started_at']))
            self.assertEqual(resumed['profile'],'durable-edition-7-source-fragments')
            self.assertEqual(app.con.execute('SELECT number,result FROM edition_attempts WHERE number<=4 ORDER BY number').fetchall(),results)
            self.assertEqual(app.con.execute('SELECT count(*) FROM edition_profile_migrations').fetchone()[0],1)
            self.assertEqual(app.con.execute('SELECT count(*) FROM digest_article_jobs').fetchone()[0],0)

    def test_profile_migration_flag_requires_existing_live_ledger(self):
        from contextlib import redirect_stderr
        from io import StringIO
        with patch.object(harness,'LIVE_DIRECTORY',self.root),redirect_stderr(StringIO()):
            with self.assertRaises(SystemExit):
                harness.main(['--run-local','--directory',str(self.root),'--migrate-profile-6-to-7'],now=self.now)
        self.assertFalse((self.root/'acceptance.json').exists())
