"""A broken or cooling source must not hold the available newspaper hostage."""
import json
import sqlite3
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from radar import collection_jobs
from radar.telegram_counts import channel_outcome_counts


class ImmediateDigestTests(unittest.TestCase):
    def test_channel_outcomes_are_disjoint_and_plan_scoped(self):
        manifest={name:name for name in ('fetched','fresh_cache','http_304','not_relevant','failed','later','unknown')}
        outcomes={
            'fetched':{'state':'fetched','eligible_identities':['item']},
            'fresh_cache':{'state':'cached','eligible_identities':['item']},
            'http_304':{'state':'unchanged','eligible_identities':['item']},
            'not_relevant':{'state':'unchanged','eligible_identities':[]},
            'failed':{'state':'failed_parse'},
            'later':{'state':'cooldown'},
            'unknown':{'state':'new_state'},
        }
        counts=channel_outcome_counts(manifest,outcomes)
        self.assertEqual(counts,{'requested':7,'fetched_with_relevant_material':1,'cache_reused_with_relevant_material':2,
            'no_relevant_publication':1,'failed':1,'deferred':1,'not_checked':1})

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
        app.con.executemany('INSERT INTO attempts VALUES (?)',[('job',),('job',)])
        result=collection_jobs.advance(app,'job')
        self.assertIsNotNone(result)
        self.assertEqual(result['current_channels'],1)
        self.assertEqual(result['unavailable_channels'],1)
        self.assertEqual(result['deferred_channels'],1)
        self.assertEqual(result['no_new_publications'],0)
        self.assertEqual(result['linked_publications']['pending'],1)
        self.assertEqual(result['collection_request_attempts_for_job'],2)
        self.assertEqual(result['channel_outcome_counts']['requested'],3)
        self.assertEqual(app.con.execute('SELECT state,next_at FROM collection_jobs').fetchone(),('ready_for_analysis',None))
        self.assertEqual(app.run_id,'job')

    def test_shared_endpoint_material_counts_stay_scoped_to_channel(self):
        app=self.app()
        endpoint='https://shared.example/feed'
        app.plans={name:{'endpoint':endpoint,'fingerprint':name} for name in ('good','quiet')}
        app.con.execute("UPDATE collection_jobs SET manifest=?,outcomes='{}' WHERE id='job'",
                        (json.dumps({'good':'good','quiet':'quiet'}),))
        app.collect_for_digest=lambda *a,**kw:{'editorially_excluded_channels':0,'outcomes':[{
            'source':'good','channels':['good','quiet'],'endpoint':endpoint,'state':'fetched','attempts':1,
            'scheduled':True,'parsed':True,'eligible_identities':['news'],
            'eligible_identities_by_channel':{'good':['news'],'quiet':[]}}]}

        result=collection_jobs.advance(app,'job')

        self.assertEqual(result['channel_outcome_counts']['fetched_with_relevant_material'],1)
        self.assertEqual(result['channel_outcome_counts']['no_relevant_publication'],1)
        outcomes=json.loads(app.con.execute("SELECT outcomes FROM collection_jobs WHERE id='job'").fetchone()[0])
        self.assertEqual(outcomes['good']['eligible_identities'],['news'])
        self.assertEqual(outcomes['quiet']['eligible_identities'],[])

    def test_wait_then_resume_keeps_reserved_attempts_cumulative(self):
        app=self.app()
        app.plans={'good':app.plans['good']}
        app.con.execute("UPDATE collection_jobs SET manifest=?,outcomes='{}' WHERE id='job'",
                        (json.dumps({'good':'good'}),))
        frozen={'schema_version':1,'radar':'ai-engineering','preset_version':'fixture-v1',
                'period':'primary','window_start':-86300,'window_end':100,
                'expected_sources':['good'],'plans':[{'source':'good','fingerprint':'good',
                'tier':'core','decision':'due','next_due_at':100,'cache_age_seconds':None}]}
        app.con.execute('INSERT INTO collection_job_snapshots VALUES (?,?)',
                        ('job',json.dumps(frozen,sort_keys=True)))
        calls=[]
        def collect(*args,**kwargs):
            calls.append(1)
            app.con.execute("INSERT INTO attempts VALUES ('job')")
            state='deferred_budget' if len(calls)==1 else 'fetched'
            row={'source':'good','channels':['good'],'endpoint':app.plans['good']['endpoint'],
                 'state':state,'attempts':1 if state=='fetched' else 0,
                 'scheduled':True,'parsed':state=='fetched',
                 'eligible_identities':['story'] if state=='fetched' else []}
            return {'outcomes':[row],'editorially_excluded_channels':0}
        app.collect_for_digest=collect
        first=collection_jobs.advance(app,'job')
        self.assertEqual(first['channel_outcome_counts']['deferred'],1)
        self.assertEqual(first['coverage_snapshot']['outcomes']['good']['state'],'deferred_budget')
        app.con.execute("UPDATE collection_jobs SET state='waiting_for_allowed_requests'")
        resumed=collection_jobs.advance(app,'job')
        self.assertEqual(resumed['channel_outcome_counts']['fetched_with_relevant_material'],1)
        self.assertEqual(resumed['collection_request_attempts_for_job'],2)
        self.assertEqual(resumed['coverage_snapshot']['expected_sources'],['good'])
        self.assertEqual(resumed['coverage_snapshot']['preset_version'],'fixture-v1')
        self.assertEqual(resumed['coverage_snapshot']['window_start'],-86300)
        self.assertEqual(resumed['coverage_snapshot']['window_end'],100)
        self.assertEqual(resumed['coverage_snapshot']['outcomes']['good']['state'],'fetched')
        self.assertEqual(resumed['coverage_snapshot']['outcomes']['good']['fingerprint'],'good')
        history=app.con.execute('SELECT state FROM collection_job_attempts WHERE job=? ORDER BY id',
                                ('job',)).fetchall()
        self.assertEqual(history,[('deferred_budget',),('fetched',)])
        stored=json.loads(app.con.execute('SELECT snapshot FROM collection_job_snapshots WHERE job=?',
                                          ('job',)).fetchone()[0])
        self.assertEqual(stored,frozen)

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
