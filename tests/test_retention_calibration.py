"""Synthetic per-source-ID retention across complete publication paragraphs."""
import json
import sqlite3
import unittest
from contextlib import closing
from unittest.mock import patch

from radar import editions
from radar.core import Item
from radar.newspaper import EditorialFailure


SOURCE=('The method is a decoder. Accuracy was 90% versus 80% for the baseline, '
        'only under controlled conditions.')
BACKGROUND='Предложенный метод представляет собой декодер.'
RESULT='Только в контролируемых условиях точность составила 90% против 80% у базовой модели.'


class RetentionCalibrationTests(unittest.TestCase):
    def engine(self, sources, paragraphs):
        con=self.enterContext(closing(sqlite3.connect(':memory:')))
        items=[Item('fixture','https://example.org/'+('first' if index==0 else 'second'),'Synthetic retention',
                    author='Synthetic Researchers',description=source)
               for index,source in enumerate(sources)]
        # Explicit publication reference keeps the two distinct source IDs in
        # one durable story unit. No URL is fetched by these fixtures.
        if len(items)>1:
            items[0]=Item('fixture',items[0].url,items[0].title,author=items[0].author,
                          description=items[0].description+' '+items[1].url)
        frozen=editions.freeze(con,'fixture',radar='fixture',period='primary',language='ru',
                               items=items,now=lambda:1000)
        calls=[]
        def run(prompt,schema,timeout):
            request=json.loads(prompt.split('\n',1)[1]);calls.append(request['phase'])
            evidence=request['evidence']
            if request['phase']=='story':
                ids={index:next(eid for eid,entry in evidence.items() if entry['url']==item.url)
                     for index,item in enumerate(items)}
                output=[{'text':text,'kind':'sourced_fact','evidence_ids':[ids[index]]}
                        for index,text in paragraphs]
            else:
                output=[{'text':text,'kind':'sourced_fact','evidence_ids':list(evidence)}
                        for _,text in paragraphs]
            return json.dumps({'category':'research','paragraphs':output, 'claims':output,
                               'limitations':[], 'unknowns':[]})
        result=editions.analyze(con,'fixture',model='fixture',language='ru',period='primary',
                                run=run,now=lambda:1000)
        after=editions.lookup(con,'fixture')
        for key in ('corpus_hash','started_at','deadline','items'):
            self.assertEqual(after[key],frozen[key])
        return con,calls,result

    def accepted(self, sources, paragraphs):
        con,calls,result=self.engine(sources,paragraphs)
        self.assertTrue(result['complete'],result['omissions'])
        self.assertEqual(calls,['story','overview'])
        self.assertEqual(result['sections'][0]['paragraphs'],[text for _,text in paragraphs])
        self.assertEqual(con.execute("SELECT count(*) FROM edition_attempts WHERE status='checked'").fetchone()[0],2)
        self.assertEqual(con.execute('SELECT count(*) FROM edition_story_cache').fetchone()[0],1)

    def rejected(self, sources, paragraphs):
        con,calls,result=self.engine(sources,paragraphs)
        self.assertFalse(result['complete'])
        self.assertEqual(calls,['story','story'])
        self.assertEqual(result['attempts_total'],2)
        self.assertEqual(result['sections'],[])
        self.assertTrue(result['omissions'])
        self.assertTrue(all(row['reason']=='model_grounding_rejected' for row in result['omissions']))
        self.assertEqual(con.execute("SELECT count(*) FROM edition_attempts WHERE status IN ('checked','reused')").fetchone()[0],0)
        self.assertEqual(con.execute('SELECT count(*) FROM edition_story_cache').fetchone()[0],0)

    def test_exact_background_and_qualified_comparison_publish_and_cache(self):
        self.accepted([SOURCE],[(0,BACKGROUND),(0,RESULT)])

    def test_negation_can_be_retained_in_another_paragraph_citing_same_id(self):
        self.accepted(['The method is a decoder. The method does not improve model accuracy.'],[
            (0,BACKGROUND),(0,'Метод не повышает точность модели.')])

    def test_missing_quantity_baseline_or_qualification_still_rejects(self):
        for text in (
            'Только в контролируемых условиях точность составила 80% у базовой модели.',
            'Только в контролируемых условиях точность составила 90% у базовой модели.',
            'Только в контролируемых условиях точность составила 90% против 80%.',
            'Только в указанных условиях точность составила 90% против 80% у базовой модели.',
            'В контролируемых условиях точность составила 90% против 80% у базовой модели.',
            'Точность составила 90% против 80% у базовой модели.',
        ):
            with self.subTest(text=text):self.rejected([SOURCE],[(0,BACKGROUND),(0,text)])

    def test_ordinary_negation_reversal_still_rejects(self):
        self.rejected(['The method does not improve model accuracy.'],[
            (0,'Метод повышает точность модели.')])

    def test_other_source_id_cannot_supply_lost_negation(self):
        self.rejected(['The first method does not improve accuracy.',
                       'The second method does not improve accuracy.'],[
            (0,'Первый метод повышает точность модели.'),
            (1,'Второй метод не повышает точность модели.')])

    def test_other_source_id_cannot_supply_lost_comparison_or_conditions(self):
        self.rejected([SOURCE,SOURCE],[(0,BACKGROUND),(1,RESULT)])

    def test_other_source_id_cannot_license_unsupported_per_claim_number(self):
        self.rejected(['The first method processed 12 examples.','The second method processed 99 examples.'],[
            (0,'Первый метод обработал 99 примеров.'),(1,'Второй метод обработал 99 примеров.')])

    def test_current_profile_refuses_old_nine_without_mutation(self):
        self.assertEqual(editions.PROFILE,'durable-edition-16-story-centered-deterministic-material-order')
        self.assertEqual(editions.PROFILE,'durable-edition-16-story-centered-deterministic-material-order')
        with closing(sqlite3.connect(':memory:')) as con:
            with patch.object(editions,'PROFILE','durable-edition-9-publication-contract'):
                editions.freeze(con,'old',radar='fixture',period='primary',language='ru',items=[],now=lambda:1000)
            before=list(con.iterdump())
            with self.assertRaisesRegex(EditorialFailure,'edition_model_profile_mismatch'):
                editions.analyze(con,'old',model='fixture',language='ru',period='primary',run=None,now=lambda:1000)
            self.assertEqual(list(con.iterdump()),before)
