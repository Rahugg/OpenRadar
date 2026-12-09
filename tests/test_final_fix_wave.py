"""Synthetic integrated publication and deadline handoff regressions."""
import json
import sqlite3
import threading
import unittest
from contextlib import closing
from unittest.mock import patch

from radar import editions
from radar.newspaper import EditorialFailure
import test_digest_recovery_review as recovery


def output(text, ids, kind='sourced_fact'):
    paragraph={'text':text,'kind':kind,'evidence_ids':list(ids)}
    return json.dumps({'category':'research','paragraphs':[paragraph], 'claims':[paragraph],
                       'limitations':[], 'unknowns':[]})


class PublicationContractTests(unittest.TestCase):
    def validate(self, source, text, kind='sourced_fact'):
        return editions._validate(output(text,['E1'],kind),{'E1':{'text':source,'url':'https://example.org/fixture',
                                                               'published_at':None}},'ru','story')

    def test_negation_comparison_and_conditions_cannot_disappear(self):
        for source,text in (
            ('The method does not improve model accuracy.','Метод повышает точность модели.'),
            ('Accuracy was 90% versus 80% for the baseline, only under controlled conditions.','Метод улучшает точность модели.'),
            ('Accuracy was 90% versus 80% for the baseline, only under controlled conditions.','Точность составила 90% против 80% у базовой модели.'),
        ):
            with self.subTest(text=text),self.assertRaises(EditorialFailure):self.validate(source,text)

    def test_supported_negation_comparison_and_condition_survive(self):
        for source,text in (
            ('The method does not improve model accuracy.','Метод не повышает точность модели.'),
            ('Accuracy was 90% versus 80% for the baseline, only under controlled conditions.',
             'Точность составила 90% против 80% у базовой модели только в контролируемых условиях.'),
        ):
            with self.subTest(text=text):self.assertTrue(self.validate(source,text))

    def test_clipped_and_first_person_results_never_become_checked_cached_or_overview(self):
        cases=(('Baseline models often underperform the proposed method.','Базовые модели часто уступ'),
               ('We present a method for efficient model training.','Мы представляем метод эффективного обучения моделей.'),
               ('The method does not improve model accuracy.','Метод повышает точность модели.'))
        for source,text in cases:
            for metrics in ({'done_reason':'stop'},{}):
                with self.subTest(text=text,metrics=metrics),closing(sqlite3.connect(':memory:')) as con:
                    editions.freeze(con,'fixture',radar='fixture',period='primary',language='ru',
                        items=[recovery.Item('fixture','https://example.org/fixture','Synthetic',description=source)],now=lambda:1000)
                    phases=[]
                    def run(prompt,schema,timeout):
                        request=json.loads(prompt.split('\n',1)[1]);phases.append(request['phase'])
                        return {'raw':output(text,request['evidence']),'metrics':metrics}
                    result=editions.analyze(con,'fixture',model='fixture',language='ru',period='primary',run=run,now=lambda:1000)
                    self.assertFalse(result['complete']);self.assertEqual(result['sections'],[])
                    self.assertEqual(phases,['story','story']);self.assertEqual(result['attempts_total'],2)
                    self.assertTrue(result['omissions'])
                    self.assertEqual(con.execute("SELECT count(*) FROM edition_attempts WHERE status IN ('checked','reused')").fetchone()[0],0)
                    self.assertEqual(con.execute('SELECT count(*) FROM edition_story_cache').fetchone()[0],0)

    def test_finished_third_person_and_source_classification(self):
        result=self.validate('We present a method for efficient model training.',
                             'Авторы представили метод эффективного обучения моделей.')
        self.assertNotEqual(result['claims'][0]['kind'],'opinion')
        measured=self.validate('The authors measured model accuracy on a benchmark.',
                               'Авторы измерили точность модели на тестовом наборе.','opinion')
        self.assertEqual(measured['claims'][0]['kind'],'sourced_fact')
        opinion=self.validate('The author believes this method is promising.',
                              'По мнению автора, метод выглядит перспективным.','sourced_fact')
        self.assertEqual(opinion['claims'][0]['kind'],'opinion')
        with self.assertRaises(EditorialFailure):
            self.validate('The author believes this method is promising.','Метод доказал свою эффективность.')

    def test_cited_passive_reporting_cannot_invent_subjectivity(self):
        self.assertTrue(self.validate('We present a method for efficient training.',
                                     'Представлен метод эффективного обучения.'))
        with self.assertRaises(EditorialFailure):
            self.validate('The authors measured model accuracy on a benchmark.',
                          'По мнению авторов, тест доказывает эффективность модели.','opinion')

    def test_personal_verification_cannot_be_assigned_to_a_tool(self):
        source="AI Studio ran Google searches. I've checked and they are all correct."
        with self.assertRaises(EditorialFailure):
            self.validate(source,'AI Studio выполнила поиск и подтвердила корректность данных.')
        self.assertTrue(self.validate(source,'AI Studio выполнила поиск; автор проверил корректность данных.'))

    def test_current_profile_keeps_old_seven_history_and_refuses_old_migration(self):
        self.assertEqual(editions.PROFILE,'durable-edition-16-story-centered-deterministic-material-order')
        self.assertEqual(editions.PROFILE,'durable-edition-16-story-centered-deterministic-material-order')
        with closing(sqlite3.connect(':memory:')) as con:
            with patch.object(editions,'PROFILE','durable-edition-7-source-fragments'):
                frozen=editions.freeze(con,'acceptance-v2-primary',radar='ai-engineering',period='primary',
                    language='ru',items=[recovery.Item('fixture','https://example.org/fixture','Synthetic',
                    description='The authors measured accuracy.')],now=lambda:1000)
                def run(prompt,schema,timeout):
                    return output('Авторы измерили точность модели.',json.loads(prompt.split('\n',1)[1])['evidence'])
                editions.analyze(con,'acceptance-v2-primary',model='fixture',language='ru',period='primary',run=run,now=lambda:1000)
            before=con.iterdump();snapshot=list(before)
            with self.assertRaises(EditorialFailure):
                editions.analyze(con,'acceptance-v2-primary',model='fixture',language='ru',period='primary',run=None,now=lambda:1000)
            with self.assertRaises(EditorialFailure):
                editions.migrate_acceptance_profile(con,'acceptance-v2-primary',expected_corpus_hash=frozen['corpus_hash'],
                                                     expected_model='fixture',now=lambda:1001)
            self.assertEqual(list(con.iterdump()),snapshot)
            with patch.object(editions,'PROFILE','durable-edition-6-source-fragments'):
                old=editions.freeze(con,'acceptance-v2-weekly',radar='ai-engineering',period='weekly',language='ru',items=[],now=lambda:1000)
            snapshot=list(con.iterdump())
            with self.assertRaises(EditorialFailure):
                editions.migrate_acceptance_profile(con,'acceptance-v2-weekly',expected_corpus_hash=old['corpus_hash'],
                                                     expected_model='fixture',now=lambda:1001)
            self.assertEqual(list(con.iterdump()),snapshot)


class IntegratedPathTests(unittest.TestCase):
    setUp=recovery.RecoveryTests.setUp
    seed=recovery.RecoveryTests.seed
    wire=recovery.RecoveryTests.wire
    digest=recovery.RecoveryTests.digest
    setup_cooling_job=recovery.RecoveryTests.setup_cooling_job

    def test_saved_only_prepare_freezes_known_counts_and_marks_freshness_unknown(self):
        self.seed('a');self.seed('b')
        with self.assertRaises(recovery.AnalysisPending):self.digest(analysis_budget=1)
        frozen=editions.lookup(self.app.con,self.digest_id)
        self.seed('late');self.now+=30
        result=self.digest();article=result['article'];counts=article['coverage']
        self.assertEqual(article['material_count'],2)
        self.assertEqual(counts['eligible_materials'],2)
        self.assertEqual(counts['approved_relevant_channels'],1)
        self.assertIsNone(counts['current_channels'])
        self.assertIn('не проверялась',article['markdown'])
        self.assertIn('Конец отчётного периода',article['markdown'])
        self.assertIn('Сформировано',article['markdown'])
        self.assertEqual(editions.lookup(self.app.con,self.digest_id)['corpus_hash'],frozen['corpus_hash'])

    def test_analysis_omissions_keep_material_ranges_and_overview(self):
        self.seed('a','A technical AI model benchmark tested 12 samples. '*100)
        self.seed('b')
        article=self.digest(analysis_budget=1,analysis_max_attempts=1)['article']
        omissions=article['analysis']['omissions']
        source_omissions=[row for row in omissions if row['url']]
        overview_omissions=[row for row in omissions if not row['url']]
        self.assertEqual(len(source_omissions),2)
        self.assertEqual(len(overview_omissions),1)
        self.assertGreater(max(len(row['ranges']) for row in source_omissions),1)
        self.assertTrue(all(row.get('story_parts') for row in source_omissions))
        self.assertEqual(article['analysis_omitted_material_count'],2)
        self.assertEqual(article['outside_selection_material_count'],0)
        self.assertEqual(article['omitted_material_count'],0)

    def test_poll_hands_off_ready_daily_before_deadline_while_other_worker_busy(self):
        from radar.delivery import run_telegram_bot
        worker,due=self.setup_cooling_job()
        for entry in worker._resume_timers.values():entry[1].cancel()
        release=threading.Event()
        worker.thread=threading.Thread(target=lambda:release.wait(5));worker.thread.start()
        self.addCleanup(lambda:(release.set(),worker.thread.join(1)))
        deadline=editions.lookup(self.app.con,'cooling')['deadline'];sent=[]
        def telegram(url,payload,**kwargs):
            if url.endswith('/getUpdates'):
                self.now+=payload['timeout']
                if self.now>=due:
                    worker._finalize_at_deadline('cooling','ai-engineering',deadline)
                return 200,b'{"ok":true,"result":[]}'
            if url.endswith('/sendRichMessage'):
                sent.append(self.now);self.assertTrue(worker.busy)
            return 200,b'{"ok":true,"result":{"message_id":11}}'
        self.now=due-1
        run_telegram_bot(self.app,token='123456:SYNTHETIC_recovery',allowed_chat_id='7',allowed_user_id='7',
                         collection=worker,transport=telegram,poll_timeout=50,max_polls=3,clock=lambda:self.now,
                         sleep=lambda seconds:setattr(self,'now',self.now+seconds))
        self.assertTrue(sent);self.assertLess(sent[0],deadline)
        self.assertEqual(len(self.calls),1)

    def test_idle_poll_is_bounded_by_frozen_cutoff(self):
        from radar.delivery import run_telegram_bot
        worker,due=self.setup_cooling_job()
        for entry in worker._resume_timers.values():entry[1].cancel()
        deadline=editions.lookup(self.app.con,'cooling')['deadline'];sent=[]
        def telegram(url,payload,**kwargs):
            if url.endswith('/getUpdates'):
                self.now+=payload['timeout']
                if self.now>=due:worker._finalize_at_deadline('cooling','ai-engineering',deadline)
                return 200,b'{"ok":true,"result":[]}'
            if url.endswith('/sendRichMessage'):sent.append(self.now)
            return 200,b'{"ok":true,"result":{"message_id":11}}'
        self.now=due-1
        with patch.object(worker,'tick',return_value=False):
            run_telegram_bot(self.app,token='123456:SYNTHETIC_recovery',allowed_chat_id='7',allowed_user_id='7',
                             collection=worker,transport=telegram,poll_timeout=50,max_polls=3,clock=lambda:self.now,
                             sleep=lambda seconds:setattr(self,'now',self.now+seconds))
        self.assertTrue(sent);self.assertLess(sent[0],deadline)
