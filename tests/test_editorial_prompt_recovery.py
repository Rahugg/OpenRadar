"""Synthetic-only prompt-contamination and explicit acceptance migration checks."""
import json
import sqlite3
import unittest
from unittest.mock import patch

from radar import editions
from radar.core import Item
from radar.newspaper import AnalysisPending, EditorialFailure, RUSSIAN_GUIDANCE


OLD_PROFILE='durable-edition-6-source-fragments'


def output(text, ids=('E1',)):
    paragraph={'text':text,'kind':'claim','evidence_ids':list(ids)}
    return json.dumps({'category':'research','paragraphs':[paragraph], 'claims':[paragraph],
                       'limitations':[], 'unknowns':[]})


class EditorialPromptRecoveryTests(unittest.TestCase):
    def validate(self, source, text):
        return editions._validate(output(text),{'E1':{'text':source,'url':'https://example.org/fixture',
                                                     'published_at':None}},'ru','story')

    def test_rejects_observed_instruction_derived_claims(self):
        cases=(
            ('Recent works developed barrier methods for robotic systems. We propose an Actor-Critic framework. '
             'Simulations show obstacle avoidance.',
             'Рабочие системы не проверяли методы управления на основе барьерных функций для обеспечения безопасности в робототехнике.'),
            ('The harnesses achieve 69.3% vs 70.6% and use over 12x fewer inference tokens. The gap is procedural, not perceptual.',
             'Исследование не проверяло общую надёжность рабочих систем или производственную среду.'),
            ('The team evaluated a robotic controller in simulation.',
             'Авторы проверили контроллер в производственной среде.'),
            ('The team evaluated a robotic controller in simulation.',
             'Результаты получили независимое подтверждение.'),
        )
        for source,text in cases:
            with self.subTest(text=text),self.assertRaisesRegex(EditorialFailure,'model_grounding_rejected'):
                self.validate(source,text)

    def test_keeps_supported_testing_and_other_legitimate_limitations(self):
        cases=(
            ('We did not test production systems or general reliability.',
             'Авторы не проверяли общую надёжность рабочих систем.'),
            ('The authors tested the controller in a production environment.',
             'Авторы проверили контроллер в производственной среде.'),
            ('No independent confirmation of these results is available.',
             'Независимое подтверждение результатов отсутствует.'),
            ('The financial QA benchmark measures repeatability, not measurement validity.',
             'Финансовый тест измеряет повторяемость, а не валидность измерений.'),
            ('The benchmark does not test measurement validity.',
             'Тест не проверяет валидность измерений.'),
            ('Авторы не проверяли контроллер на реальном оборудовании.',
             'Авторы не проверяли контроллер на реальном оборудовании.'),
        )
        for source,text in cases:
            with self.subTest(text=text):self.assertTrue(self.validate(source,text))

    def test_prompt_has_no_imported_prose_examples_and_preserves_exact_evidence(self):
        evidence={'E1':{'text':'Synthetic complete evidence. '*100,'url':'https://example.org/fixture'}}
        prompt=editions._prompt(evidence,language='ru',period='primary',phase='story',correction=None)
        self.assertNotIn(RUSSIAN_GUIDANCE,prompt)
        self.assertNotIn('Рабочие системы',prompt)
        self.assertNotIn('Исследование не проверяло',prompt)
        self.assertEqual(json.loads(prompt.split('\n',1)[1])['evidence']['E1']['text'],evidence['E1']['text'])

    def fixture(self, job='acceptance-v2-primary'):
        # Historical 6->7 interface remains guarded; current profile 8 cannot use it.
        self.enterContext(patch.object(editions,'PROFILE','durable-edition-7-source-fragments'))
        con=sqlite3.connect(':memory:');self.addCleanup(con.close)
        items=[Item('fixture',f'https://example.org/{n}',f'Synthetic study {n}',
                    description='The authors describe a proposed method.') for n in range(5)]
        calls=[]
        with patch.object(editions,'PROFILE',OLD_PROFILE):
            frozen=editions.freeze(con,job,radar='ai-engineering',period='primary',language='ru',
                                   items=items,approvals={'fixture':'preserved'},now=lambda:1000)
            def run(prompt,schema,timeout):
                calls.append(prompt)
                ids=json.loads(prompt.split('\n',1)[1])['evidence']
                return output('Авторы описали предложенный метод.' if len(calls)<=2 else 'Авторы проверили 99 методов.',ids)
            with self.assertRaises(AnalysisPending):
                editions.analyze(con,job,model='fixture@digest',language='ru',period='primary',run=run,now=lambda:1000)
        self.assertEqual(len(calls),4)
        return con,job,frozen

    def migrate(self, con, job, frozen):
        return editions.migrate_acceptance_profile(con,job,expected_corpus_hash=frozen['corpus_hash'],
                                                   expected_model='fixture@digest',now=lambda:1010)

    def test_migration_preserves_history_counts_deadlines_results_and_is_idempotent(self):
        con,job,frozen=self.fixture()
        before=editions.lookup(con,job);attempts=editions._attempts(con,job)
        cache=con.execute('SELECT * FROM edition_story_cache').fetchall()
        self.migrate(con,job,frozen)
        after=editions.lookup(con,job)
        self.assertEqual({k:v for k,v in before.items() if k!='profile'},
                         {k:v for k,v in after.items() if k!='profile'})
        self.assertEqual(after['profile'],'durable-edition-7-source-fragments')
        rows=editions._attempts(con,job)
        self.assertEqual(editions._charged(rows),4)
        self.assertEqual([r['status'] for r in rows],['invalidated','invalidated','failed','failed'])
        self.assertEqual([r['result'] for r in rows],[r['result'] for r in attempts])
        self.assertEqual(json.loads(con.execute('SELECT attempts FROM edition_profile_migrations').fetchone()[0]),attempts)
        self.assertEqual(con.execute('SELECT * FROM edition_story_cache').fetchall(),cache)
        audit=con.execute('SELECT * FROM edition_profile_migrations').fetchall()
        self.migrate(con,job,frozen)
        self.assertEqual(editions._attempts(con,job),rows)
        self.assertEqual(con.execute('SELECT * FROM edition_profile_migrations').fetchall(),audit)
        self.assertEqual(editions.preflight(con,job,now=lambda:1010)['attempts_total'],4)
        calls=[]
        def valid(prompt,schema,timeout):
            calls.append(prompt)
            return output('Авторы описали предложенный метод.',json.loads(prompt.split('\n',1)[1])['evidence'])
        with self.assertRaises(AnalysisPending):
            editions.analyze(con,job,model='fixture@digest',language='ru',period='primary',run=valid,now=lambda:1010)
        report=editions.analyze(con,job,model='fixture@digest',language='ru',period='primary',run=valid,now=lambda:1010)
        self.assertEqual(report['attempts_total'],4+len(calls))
        self.assertTrue(all(len(history)<=2 for history in editions._latest(editions._attempts(con,job)).values()))
        self.assertEqual(editions.lookup(con,job)['deadline'],before['deadline'])

    def test_migration_rejects_running_finished_saved_wrong_model_and_other_jobs(self):
        for failure in ('running','finished','saved','model','job','profile'):
            with self.subTest(failure=failure):
                con,job,frozen=self.fixture(job='ordinary-job' if failure=='job' else 'acceptance-v2-primary')
                with con:
                    if failure=='running':con.execute("UPDATE edition_attempts SET status='running' WHERE number=4")
                    if failure=='finished':con.execute('UPDATE edition_corpora SET finished_at=1001')
                    if failure=='saved':
                        con.execute('CREATE TABLE digest_article_jobs(job TEXT,report INTEGER)')
                        con.execute('INSERT INTO digest_article_jobs VALUES (?,1)',(job,))
                    if failure=='model':con.execute("UPDATE edition_corpora SET model='other@digest'")
                    if failure=='profile':con.execute("UPDATE edition_corpora SET profile='unreviewed'")
                before=editions._attempts(con,job)
                with self.assertRaisesRegex(EditorialFailure,'edition_profile_migration_rejected'):
                    self.migrate(con,job,frozen)
                self.assertEqual(editions._attempts(con,job),before)

    def test_normal_analysis_does_not_silently_migrate_profile_six(self):
        con,job,_=self.fixture()
        with self.assertRaisesRegex(EditorialFailure,'edition_model_profile_mismatch'):
            editions.analyze(con,job,model='fixture@digest',language='ru',period='primary',run=None,now=lambda:1010)
        self.assertEqual(editions.lookup(con,job)['profile'],OLD_PROFILE)

    def test_migration_does_not_grant_third_attempt_or_charge_old_cache_reuse(self):
        con,job,frozen=self.fixture()
        first=editions._attempts(con,job)[0]
        with con:
            con.execute("""INSERT INTO edition_attempts(job,number,unit,phase,started_at,lease_until,status,finished_at,result)
                           VALUES (?,5,?,'story',1001,1002,'checked',1001,?)""",(job,first['unit'],first['result']))
            con.execute("UPDATE edition_attempts SET status='reused' WHERE number=2")
        charged=editions._charged(editions._attempts(con,job))
        self.migrate(con,job,frozen)
        attempts=editions._attempts(con,job)
        self.assertEqual(editions._charged(attempts),charged)
        self.assertEqual(attempts[1]['status'],'invalidated_reused')
        units,_=editions._plan(frozen['items'])
        self.assertEqual(editions._choose([units[0]],editions._latest(attempts)),(None,None))

    def test_migration_rolls_back_audit_and_invalidations_when_profile_update_fails(self):
        con,job,frozen=self.fixture()
        before=editions._attempts(con,job)
        with con:
            con.execute("""CREATE TRIGGER synthetic_abort BEFORE UPDATE OF profile ON edition_corpora
                           BEGIN SELECT RAISE(ABORT,'synthetic transaction failure'); END""")
        with self.assertRaisesRegex(sqlite3.IntegrityError,'synthetic transaction failure'):
            self.migrate(con,job,frozen)
        self.assertEqual(editions._attempts(con,job),before)
        self.assertEqual(editions.lookup(con,job)['profile'],OLD_PROFILE)
        self.assertIsNone(con.execute("SELECT 1 FROM sqlite_master WHERE name='edition_profile_migrations'").fetchone())
