"""A broken or cooling source must not hold the available newspaper hostage."""
import json
import sqlite3
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from radar import collection_jobs


class ImmediateDigestTests(unittest.TestCase):
    def app(self):
        con=sqlite3.connect(':memory:');self.addCleanup(con.close)
        collection_jobs.initialize(con)
        con.execute('CREATE TABLE attempts (run TEXT)')
        plans={i:{'endpoint':'https://'+i+'.example/feed','fingerprint':i} for i in ('good','broken','cooling')}
        manifest={i:i for i in plans}
        con.execute('INSERT INTO collection_jobs VALUES (?,?,?,?,?,?,?,?,?,?)',
                    ('job','ai-engineering','primary','ru',100,'collecting',json.dumps(manifest),'{}',None,None))
        outcomes=[{'source':i,'channels':[i],'endpoint':p['endpoint'],'state':s,'attempts':a,
                   'scheduled':True,'parsed':s=='fetched','eligible_identities':['news'] if s=='fetched' else [],
                   **extra} for (i,p),(s,a,extra) in zip(plans.items(),[
                       ('fetched',1,{}),('failed_parse',1,{'error_code':'invalid_source_payload'}),
                       ('cooldown',0,{'deferral_reason':'source_backoff','next_at':18100})])]
        result={'outcomes':outcomes,'editorially_excluded_channels':0,'cooldown_channels':1,
                'linked_publications':{'pending':1,'next_at':18100}}
        app=SimpleNamespace(con=con,plans=plans,now=lambda:100,select_channels=lambda radar:None,
                            gate=lambda source:None,collect_for_digest=lambda *a,**kw:dict(result))
        return app

    def test_available_news_proceeds_with_honest_failed_and_deferred_counts(self):
        app=self.app()
        result=collection_jobs.advance(app,'job')
        self.assertIsNotNone(result)
        self.assertEqual(result['current_channels'],1)
        self.assertEqual(result['unavailable_channels'],1)
        self.assertEqual(result['deferred_channels'],1)
        self.assertEqual(result['no_new_publications'],0)
        self.assertEqual(result['linked_publications']['pending'],1)
        self.assertEqual(app.con.execute('SELECT state,next_at FROM collection_jobs').fetchone(),('ready_for_analysis',None))
        self.assertEqual(app.run_id,'job')

    def test_old_source_wait_is_woken_without_resetting_health_or_budget(self):
        app=self.app();app.scope='ai-engineering'
        app.con.execute("UPDATE collection_jobs SET state='waiting_for_allowed_requests',next_at=18100")
        with patch('radar.source_checks.reusable',return_value=None):
            collection_jobs.wake_reusable_checks(app)
        self.assertEqual(app.con.execute('SELECT next_at FROM collection_jobs').fetchone(),(100,))

    def test_changed_approval_fails_closed(self):
        app=self.app();app.plans['good']['fingerprint']='changed'
        self.assertIsNone(collection_jobs.advance(app,'job'))
        self.assertEqual(app.con.execute('SELECT state FROM collection_jobs').fetchone(),('incomplete',))
