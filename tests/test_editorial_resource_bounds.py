"""Bounded output contracts and cooling intervals; no real inference."""
import sqlite3
import unittest
from radar.newspaper import output_schema, stage, EditorialFailure

class ResourceBoundsTests(unittest.TestCase):
    def test_story_schema_is_compact_enough_for_existing_output_budget(self):
        schema=output_schema({'E1':{},'E2':{},'E3':{}},'story')
        paragraphs=schema['properties']['paragraphs']
        self.assertLessEqual(paragraphs['maxItems'],2)
        fields=paragraphs['items']['properties']
        self.assertLessEqual(fields['text']['maxLength'],320)
        self.assertLessEqual(fields['evidence']['maxItems'],3)
        self.assertLessEqual(fields['evidence']['items']['properties']['quote']['maxLength'],120)

    def test_truncated_story_gets_one_compact_attempt_without_larger_allowance(self):
        con=sqlite3.connect(':memory:');self.addCleanup(con.close)
        calls=[];budget=[2]
        def run(prompt):
            calls.append(prompt)
            if len(calls)==1:raise ValueError('local generation output budget exhausted')
            self.assertIn('short',prompt.lower())
            self.assertIn('quote',prompt.lower())
            return {'validated':True}
        self.assertEqual(stage(con,'fixture',run,budget,phase='story'),{'validated':True})
        self.assertEqual(budget,[0]);self.assertEqual(len(calls),2)

    def test_second_truncation_is_not_accepted_or_retried_forever(self):
        con=sqlite3.connect(':memory:');self.addCleanup(con.close)
        calls=[];budget=[16]
        def run(prompt):calls.append(prompt);raise ValueError('local generation output budget exhausted')
        with self.assertRaises(EditorialFailure):stage(con,'fixture',run,budget,phase='overview')
        self.assertEqual(len(calls),2);self.assertEqual(budget,[14])
        self.assertEqual(con.execute('SELECT count(*) FROM editorial_stages').fetchone()[0],0)

    def test_default_pass_limits_and_pause_avoid_sixteen_call_bursts(self):
        import inspect
        from radar.newspaper import analyze,DEFAULT_PASS_GENERATIONS,ANALYSIS_PAUSE_SECONDS
        self.assertEqual(DEFAULT_PASS_GENERATIONS,4)
        self.assertEqual(inspect.signature(analyze).parameters['budget'].default,4)
        self.assertGreaterEqual(ANALYSIS_PAUSE_SECONDS,60)

    def test_analysis_pause_is_not_reported_as_source_budget_wait(self):
        from radar.telegram_progress import _waiting_text
        text=_waiting_text({'stage':'blocked','kind':'digest','reason_code':'analysis_pause','next_at':1000},None,'ru')
        self.assertIn('анализ',text.lower())
        self.assertNotIn('проверки источников',text)
