"""Synthetic source-voice calibration; no actual model or source operations."""
import json
import sqlite3
import unittest
from contextlib import closing
from unittest.mock import patch

from radar import editions
from radar.core import Item
from radar.newspaper import EditorialFailure


class AttributionCalibrationTests(unittest.TestCase):
    def analyze(self, source, texts, *, language='ru'):
        con=self.enterContext(closing(sqlite3.connect(':memory:')))
        item=Item('fixture','https://example.org/calibration','Synthetic research',
                  author='Synthetic Researchers',description=source)
        editions.freeze(con,'fixture',radar='fixture',period='primary',language=language,
                        items=[item],now=lambda:1000)
        calls=[]
        def run(prompt,schema,timeout):
            request=json.loads(prompt.split('\n',1)[1]);calls.append(request['phase'])
            paragraphs=[
                {'text':text,'kind':'sourced_fact','evidence_ids':list(request['evidence'])}
                for text in texts]
            return json.dumps({'category':'research','paragraphs':paragraphs, 'claims':paragraphs,
                               'limitations':[], 'unknowns':[]})
        result=editions.analyze(con,'fixture',model='fixture',language=language,period='primary',
                                run=run,now=lambda:1000)
        return con,calls,result

    def assert_checked(self, source, texts):
        con,calls,result=self.analyze(source,texts)
        self.assertTrue(result['complete'],result['omissions'])
        self.assertEqual(calls,['story','overview'])
        self.assertEqual(result['sections'][0]['paragraphs'],texts)
        self.assertEqual(result['sections'][0]['sources'][0]['label'],'Synthetic Researchers')
        self.assertEqual(result['sections'][0]['sources'][0]['url'],'https://example.org/calibration')
        self.assertEqual(con.execute("SELECT count(*) FROM edition_attempts WHERE status='checked'").fetchone()[0],2)
        self.assertEqual(con.execute('SELECT count(*) FROM edition_story_cache').fetchone()[0],1)
        return result

    def assert_rejected(self, source, texts, *, language='ru'):
        con,calls,result=self.analyze(source,texts,language=language)
        self.assertFalse(result['complete'])
        self.assertEqual(calls,['story','story'])
        self.assertEqual(result['attempts_total'],2)
        self.assertEqual(result['sections'],[])
        self.assertEqual(result['omissions'][0]['reason'],'model_grounding_rejected')
        self.assertEqual(con.execute("SELECT count(*) FROM edition_attempts WHERE status IN ('checked','reused')").fetchone()[0],0)
        self.assertEqual(con.execute('SELECT count(*) FROM edition_story_cache').fetchone()[0],0)

    def test_found_verbs_are_third_person_and_publish(self):
        for source,text in (
            ('Researchers found a method for efficient model training.',
             'Исследователи нашли метод эффективного обучения моделей.'),
            ('A researcher found a method for efficient model training.',
             'Исследователь нашёл метод эффективного обучения моделей.'),
            ('A solution was found during the experiment.','В эксперименте нашлось решение задачи.'),
            ('Solutions were found during the experiment.','В эксперименте нашлись решения задачи.'),
        ):
            with self.subTest(text=text):self.assert_checked(source,[text])

    def test_actual_first_person_and_possessives_still_reject(self):
        source='We present our method and our results.'
        for text in ('Наш метод ускоряет обучение моделей.','Наши результаты описывают обучение моделей.',
                     'Мы представляем метод обучения моделей.','Авторы описали возможности нашего метода.',
                     'Авторы описали преимущества нашей методики.'):
            with self.subTest(text=text):self.assert_rejected(source,[text])
        for text in ('We present a method for model training.','Our method accelerates model training.'):
            with self.subTest(text=text):self.assert_rejected(source,[text],language='en')

    def test_shared_fragment_background_and_attributed_result_publish(self):
        self.assert_checked('Agents expose attack surfaces. We evaluate nine surfaces.',[
            'Агенты создают поверхности атаки.','Авторы оценили девять поверхностей атаки.'])

    def test_cited_third_person_method_and_passive_research_publish(self):
        for text in ('Метод предназначен для эффективного обучения моделей.',
                     'Представлен метод эффективного обучения моделей.'):
            with self.subTest(text=text):
                self.assert_checked('We present a method for efficient model training.',[text])

    def test_attributed_story_does_not_admit_first_person_in_another_paragraph(self):
        self.assert_rejected('Agents expose attack surfaces. We evaluate nine surfaces.',[
            'Агенты создают поверхности атаки.','Мы оценили девять поверхностей атаки.'])

    def test_opinion_and_personal_verification_keep_separate_actor_checks(self):
        source='We believe this method is promising.'
        result=self.assert_checked(source,['По мнению авторов, метод выглядит перспективным.'])
        self.assertEqual(result['sections'][0]['claims'][0]['kind'],'opinion')
        self.assert_rejected(source,['Метод доказал свою эффективность.'])
        source="AI Studio ran Google searches. I've checked and they are all correct."
        self.assert_checked(source,['AI Studio выполнила поиск; автор проверил корректность данных.'])
        self.assert_rejected(source,['AI Studio выполнила поиск и подтвердила корректность данных.'])

    def test_current_profile_refuses_profile_eight_without_mutation(self):
        self.assertEqual(editions.PROFILE,'durable-edition-16-story-centered-deterministic-material-order')
        self.assertEqual(editions.PROFILE,'durable-edition-16-story-centered-deterministic-material-order')
        with closing(sqlite3.connect(':memory:')) as con:
            with patch.object(editions,'PROFILE','durable-edition-8-publication-contract'):
                editions.freeze(con,'old',radar='fixture',period='primary',language='ru',
                                items=[],now=lambda:1000)
            before=list(con.iterdump())
            with self.assertRaisesRegex(EditorialFailure,'edition_model_profile_mismatch'):
                editions.analyze(con,'old',model='fixture',language='ru',period='primary',run=None,now=lambda:1000)
            self.assertEqual(list(con.iterdump()),before)
