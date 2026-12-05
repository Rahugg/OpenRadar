"""Internal evidence language is distinct from the published issue language."""
import json
import sqlite3
import unittest
from radar.core import Item
from radar.newspaper import analyze, stage, EditorialFailure, validate_story


class EditorialLanguageTests(unittest.TestCase):
    def test_english_internal_extraction_can_produce_strict_russian_issue(self):
        con=sqlite3.connect(':memory:');self.addCleanup(con.close)
        calls=[]
        def run(prompt):
            data=json.loads(prompt.split('\n')[-1]);ev=data.get('evidence',data);eid=next(iter(ev))
            internal='evidence' not in data
            text='Network access was disabled.' if internal else 'Доступ к сети был отключён.'
            claim={'text':text,'kind':'sourced_fact','evidence':[{'evidence_id':eid,'quote':ev[eid]['text']}]}
            calls.append(internal)
            return json.dumps({'executive_summary':text,'claims':[claim]} if internal else {'category':'security','paragraphs':[claim]},ensure_ascii=False)
        result=analyze(con,[Item('fixture','https://example.org/language','Agent security experiment',description='Network access was disabled.')],
                       model='fixture',language='ru',run=run,budget=3)
        self.assertTrue(result['complete'])
        self.assertEqual(calls,[True,False,False])
        self.assertEqual(result['sections'][0]['paragraphs'],['Доступ к сети был отключён.'])
        self.assertEqual(result['introduction'],'Доступ к сети был отключён.')

    def test_published_english_story_remains_rejected(self):
        ev={'E1':{'text':'Network access was disabled.','url':'https://example.org/a','published_at':None}}
        raw={'category':'security','paragraphs':[{'text':'Network access was disabled.','kind':'claim','evidence':[{'evidence_id':'E1','quote':ev['E1']['text']}]}]}
        with self.assertRaisesRegex(ValueError,'Russian'):validate_story(raw,ev,'ru')

    def test_one_language_repair_consumes_budget_and_only_valid_result_is_cached(self):
        con=sqlite3.connect(':memory:');self.addCleanup(con.close)
        calls=[];budget=[2]
        def run(prompt):
            calls.append(prompt)
            if len(calls)==1:raise ValueError('Russian claim required')
            self.assertIn('Russian',prompt)
            return {'validated':True}
        self.assertEqual(stage(con,'fixture',run,budget,phase='story'),{'validated':True})
        self.assertEqual(len(calls),2)
        self.assertEqual(budget,[0])
        self.assertEqual(con.execute('SELECT count(*) FROM editorial_stages').fetchone()[0],1)
        stage(con,'fixture',lambda p:self.fail('validated cache missed'),[0],phase='story')

    def test_failed_repair_does_not_loop_or_cache_invalid_output(self):
        con=sqlite3.connect(':memory:');self.addCleanup(con.close)
        calls=[];budget=[16]
        def run(prompt):calls.append(prompt);raise ValueError('Russian summary required')
        with self.assertRaises(EditorialFailure):stage(con,'fixture',run,budget,phase='overview')
        self.assertEqual(len(calls),2)
        self.assertEqual(budget,[14])
        self.assertEqual(con.execute('SELECT count(*) FROM editorial_stages').fetchone()[0],0)

    def test_internal_language_relaxation_keeps_factual_validation(self):
        con=sqlite3.connect(':memory:');self.addCleanup(con.close)
        calls=[]
        def run(prompt):
            calls.append(prompt);ev=json.loads(prompt.split('\n')[-1]);eid=next(iter(ev))
            return json.dumps({'executive_summary':'An experiment.','claims':[{'kind':'claim','text':'99 runs.',
                'evidence':[{'evidence_id':eid,'quote':ev[eid]['text']}]}]})
        from radar.newspaper import AnalysisPending
        with self.assertRaises(AnalysisPending):
            analyze(con,[Item('fixture','https://example.org/test','Agent experiment',description='Network access was disabled.')],
                    model='fixture',language='ru',run=run,budget=1)
        cached=json.loads(con.execute('SELECT result FROM editorial_stages').fetchone()[0])
        self.assertEqual(cached['rejected_model_code'],'model_grounding_rejected')
        self.assertEqual(cached['claims'][0]['text'],'Network access was disabled.')
        self.assertEqual(len(calls),1)

    def test_language_retry_cannot_exceed_last_available_generation(self):
        con=sqlite3.connect(':memory:');self.addCleanup(con.close)
        calls=[];budget=[1]
        def run(prompt):calls.append(prompt);raise ValueError('Russian summary required')
        with self.assertRaises(EditorialFailure):stage(con,'fixture',run,budget,phase='story')
        self.assertEqual(len(calls),1)
        self.assertEqual(budget,[0])
