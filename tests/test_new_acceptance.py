"""Synthetic-only tests of the separately authorized V3 acceptance envelope."""
import copy
import hashlib
import json
import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from radar import editions
from radar.app import Application
from radar.core import Item
from scripts import accept_digest_recovery as old
try:
    from scripts import accept_digest_recovery_v3 as new
except ImportError:
    new=None


class NewAcceptanceTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(new,'V3 acceptance entrypoint is required')
        # Historical grant stays profile 10; current runtime never reopens it.
        self.enterContext(patch.object(editions,'PROFILE',new.PROFILE))
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.clock=1800000000.0
        self.now=lambda:self.clock
        self.previous=self.root/'v2';self.previous.mkdir(mode=0o700)
        self.current=self.root/'v3'
        self.source=self.root/'public'
        with Application(self.source,now=self.now) as app:
            app.approve('simon')
            stamp=datetime.fromtimestamp(self.clock-1,timezone.utc).isoformat()
            app.store.save_items([Item('simon',f'https://example.org/item-{n}','AI model benchmark',
                published_at=stamp,description='Researchers tested an AI model on examples.',
                channel_provenance=(('simon','fixture',True),)) for n in range(10)])
        self.source_db=self.source/'radar.sqlite3'
        data=old.snapshot(self.source_db,self.previous/'source-snapshot.json',self.clock)
        prior=old.AcceptanceLedger(self.previous/'acceptance.json',lambda:self.clock-8000)
        for period in old.PERIODS:prior.start_period(period).update(status='exhausted',error_code='attempt_limit')
        prior.data['snapshot_digest']=data['digest']
        prior.data['calls']=[{'index':n,'period':'primary','prompt':'prior synthetic',
                              'raw':'prior raw','metrics':{}} for n in range(1,61)]
        prior.persist()
        self.previous_bytes=(self.previous/'acceptance.json').read_bytes()
        self.previous_snapshot=(self.previous/'source-snapshot.json').read_bytes()
        self.enterContext(patch.object(new,'LIVE_DIRECTORY',self.current))
        self.enterContext(patch.object(new,'PREVIOUS_DIRECTORY',self.previous))
        self.server=self.enterContext(patch.object(old,'_open_server',return_value=SimpleNamespace(endpoint='synthetic')))
        self.enterContext(patch('radar.inference.verify_local_ollama_model',return_value={'digest':'synthetic'}))
        self.calls=[]
        def generation(provider,model,prompt,**options):
            self.calls.append(prompt)
            if getattr(self,'fail_calls',False):raise TimeoutError('synthetic timeout')
            evidence=json.loads(prompt.split('\n',1)[1])['evidence']
            raw=json.dumps({'category':'research','paragraphs':[{'text':'Исследователи проверили модель на примерах.',
                           'kind':'sourced_fact','evidence_ids':list(evidence)}]})
            options['response_callback'](raw)
            options['metrics_callback']({'done_reason':'stop','eval_count':12})
            return raw
        self.enterContext(patch.object(old,'_call_provider',side_effect=generation))
        self.enterContext(patch('builtins.print'))

    def run_main(self, *extra):
        new.main(['--run-local','--grant',new.GRANT_ID,'--directory',str(self.current),
                  '--source-db',str(self.source_db),'--max-new-calls','60',*extra],now=self.now,sleep=lambda _:None)

    def ledger(self):return new.GrantLedger(self.current/'acceptance.json',self.now)

    def write_review(self, outcome='approved', **changes):
        ledger=self.ledger()
        review={'version':1,'grant_id':new.GRANT_ID,'reviewer':'codex_controller',
                'method':'manual_source_comparison','outcome':outcome,'assessed_call_count':4,
                'fingerprint':new.review_fingerprint(ledger),'snapshot_digest':ledger.data['snapshot_digest'],
                'profile':new.PROFILE,'model_identity':ledger.data['model_identity']}
        review.update(changes)
        old.save(self.current/'first-four-review.json',review)

    def assert_prior_unchanged(self):
        self.assertEqual((self.previous/'acceptance.json').read_bytes(),self.previous_bytes)
        self.assertEqual((self.previous/'source-snapshot.json').read_bytes(),self.previous_snapshot)

    def test_new_chain_clock_snapshot_and_initial_four_hard_gate(self):
        self.run_main()
        ledger=self.ledger();data=ledger.data
        self.assertEqual(len(self.calls),4)
        self.assertEqual((data['version'],data['prior_calls'],data['combined_calls']),(3,60,64))
        self.assertEqual(data['predecessor']['sha256'],hashlib.sha256(self.previous_bytes).hexdigest())
        self.assertEqual(data['predecessor']['deadline'],self.clock-800)
        self.assertEqual(data['started_at'],self.clock)
        self.assertEqual(data['deadline'],self.clock+7200)
        self.assertEqual(data['runs']['primary']['deadline'],self.clock+3600)
        self.assertEqual(data['profile'],editions.PROFILE)
        self.assertEqual(data['model_identity'],'qwen3.5:4b@synthetic')
        self.assertEqual(old.read_snapshot(self.current/'source-snapshot.json')['digest'],data['snapshot_digest'])
        self.assertTrue(all(row['prompt'] and row['schema'] and row['raw'] and row['metrics'] for row in data['calls']))
        with Application(self.current/'isolated-app',now=self.now) as app:
            self.assertEqual(app.con.execute('SELECT job FROM edition_corpora').fetchall(),[('acceptance-v3-primary',)])
        starts=self.server.call_count
        self.run_main()
        self.assertEqual(len(self.calls),4);self.assertEqual(self.server.call_count,starts)
        self.assertEqual(self.ledger().data['review_status'],'pending')
        self.assert_prior_unchanged()

    def test_new_authorization_and_period_clock_precede_snapshot_preparation(self):
        started=self.clock;original=new.bind_predecessor
        def prepare(ledger):
            persisted=json.loads((self.current/'acceptance.json').read_text())
            self.assertEqual(persisted['authorization']['started_at'],started)
            self.assertEqual(persisted['runs']['primary']['deadline'],started+3600)
            self.assertFalse((self.current/'source-snapshot.json').exists())
            self.clock+=11
            return original(ledger)
        with patch.object(new,'bind_predecessor',side_effect=prepare):self.run_main()
        self.assertEqual(self.ledger().data['deadline'],started+7200)
        self.assert_prior_unchanged()

    def test_exact_codex_controller_approval_allows_four_more_without_reset(self):
        self.run_main();before=copy.deepcopy(self.ledger().data)
        self.write_review();self.clock+=1;self.run_main()
        after=self.ledger().data
        self.assertEqual(len(self.calls),8);self.assertEqual(after['combined_calls'],68)
        self.assertEqual(after['calls'][:4],before['calls'])
        self.assertEqual((after['started_at'],after['deadline']), (before['started_at'],before['deadline']))
        self.assertEqual(after['runs']['primary']['deadline'],before['runs']['primary']['deadline'])
        self.assert_prior_unchanged()

    def test_rejected_review_closes_grant_and_cannot_be_reopened(self):
        self.run_main();self.write_review('rejected');starts=self.server.call_count
        self.run_main();self.assertEqual(self.ledger().data['review_status'],'rejected')
        self.write_review('approved');self.run_main()
        self.assertEqual(len(self.calls),4);self.assertEqual(self.server.call_count,starts)
        self.assert_prior_unchanged()

    def test_mismatched_or_public_review_blocks_before_model_startup(self):
        self.run_main();starts=self.server.call_count
        for changes in ({'fingerprint':'changed'},{'profile':'old'},{'model_identity':'wrong'},
                        {'snapshot_digest':'changed'},{'grant_id':'wrong'},{'reviewer':'owner'}):
            with self.subTest(changes=changes):
                self.write_review(**changes);self.run_main()
                self.assertEqual(len(self.calls),4);self.assertEqual(self.server.call_count,starts)
        self.write_review();os.chmod(self.current/'first-four-review.json',0o644)
        with self.assertRaises(ValueError):self.run_main()
        self.assertEqual(self.server.call_count,starts)

    def test_changed_predecessor_or_source_snapshot_refuses_dispatch(self):
        self.run_main();self.write_review();starts=self.server.call_count
        old.save(self.previous/'acceptance.json',{'changed':True})
        with self.assertRaises(ValueError):self.run_main()
        self.assertEqual(len(self.calls),4);self.assertEqual(self.server.call_count,starts)

    def test_missing_current_ledger_cannot_reset_existing_artifacts(self):
        self.run_main();starts=self.server.call_count
        (self.current/'acceptance.json').unlink()
        with self.assertRaises(ValueError):self.run_main()
        self.assertFalse((self.current/'acceptance.json').exists())
        self.assertEqual(len(self.calls),4);self.assertEqual(self.server.call_count,starts)

    def test_dispatch_binds_snapshot_profile_and_installed_model(self):
        self.run_main();self.write_review()
        ledger=self.ledger();self.assertTrue(new.review_gate(ledger))
        data=old.read_snapshot(self.current/'source-snapshot.json')
        with Application(self.current/'isolated-app',now=self.now) as app:
            frozen=editions.lookup(app.con,'acceptance-v3-primary')
        ledger.check_dispatch('primary',data,frozen)
        for field,value in (('profile','old'),('model','qwen3.5:4b@changed')):
            with self.subTest(field=field),self.assertRaises(ValueError):
                ledger.check_dispatch('primary',data,{**frozen,field:value})
        changed=copy.deepcopy(data);changed['items'][0]['description']='Changed synthetic content.'
        changed['digest']=old.snapshot_digest(changed)
        old.save(self.current/'source-snapshot.json',changed)
        with self.assertRaises(ValueError):ledger.check_dispatch('primary',data,frozen)
        starts=self.server.call_count
        with self.assertRaises(ValueError):self.run_main()
        self.assertEqual(self.server.call_count,starts)

    def test_changed_reviewed_raw_record_or_metrics_requires_new_exact_assessment(self):
        self.run_main();self.write_review();starts=self.server.call_count
        ledger=self.ledger();ledger.data['calls'][0]['metrics']['eval_count']+=1;ledger.persist()
        self.run_main()
        self.assertEqual(self.ledger().data['review_status'],'mismatched')
        self.assertEqual(len(self.calls),4);self.assertEqual(self.server.call_count,starts)

    def test_expired_resume_does_not_read_predecessor_snapshot_or_application(self):
        self.run_main();self.clock=self.ledger().data['deadline']+1
        with patch.object(new,'bind_predecessor',side_effect=AssertionError('predecessor read')), \
                patch.object(old,'read_snapshot',side_effect=AssertionError('snapshot read')), \
                patch.object(old,'check_current_approvals',side_effect=AssertionError('approval read')), \
                patch.object(old,'Application',side_effect=AssertionError('application read')):
            self.run_main()
        self.assertEqual(len(self.calls),4)
        self.assertEqual(self.ledger().data['grant_status'],'expired')

    def test_failed_attempts_count_toward_first_four_and_sixty_total(self):
        self.fail_calls=True;self.run_main()
        ledger=self.ledger()
        self.assertEqual(len(self.calls),4)
        self.assertTrue(all(row.get('error_code') for row in ledger.data['calls']))
        self.assertEqual(ledger.data['combined_calls'],64)
        starts=self.server.call_count;self.run_main();self.assertEqual(self.server.call_count,starts)
        ledger.data['calls']=[copy.deepcopy(row) for _ in range(15) for row in ledger.data['calls']]
        for index,row in enumerate(ledger.data['calls'],1):row['index']=index
        ledger.persist()
        self.assertEqual(self.ledger().remaining_calls,0)
        exhausted=self.ledger();exhausted.review_approved=True
        with self.assertRaises(old.AcceptanceCutoff) as caught:
            exhausted.reserve_call('primary',{'error_code':'synthetic'})
        self.assertEqual(caught.exception.code,'attempt_limit')
        self.assertEqual(self.ledger().data['combined_calls'],120)

    def test_grant_flag_fixed_path_and_profile_are_required(self):
        from contextlib import redirect_stderr
        from io import StringIO
        with redirect_stderr(StringIO()):
            with self.assertRaises(SystemExit):new.main(['--run-local'],now=self.now)
            with self.assertRaises(SystemExit):
                new.main(['--run-local','--grant',new.GRANT_ID,'--directory',str(self.root/'alternate')],now=self.now)
        self.assertFalse((self.root/'alternate').exists())
        with patch.object(editions,'PROFILE','old'),self.assertRaises(ValueError):self.run_main()
        self.server.assert_not_called()
