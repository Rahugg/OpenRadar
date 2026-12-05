"""Rejected intermediate model claims never replace original evidence."""
import json
import sqlite3
import unittest
from radar.core import Item
from radar.newspaper import analyze, EditorialFailure


class SourceFallbackTests(unittest.TestCase):
    def setUp(self):
        self.con=sqlite3.connect(':memory:');self.addCleanup(self.con.close)
        self.item=Item('fixture','https://example.org/experiment','Agent isolation experiment',description='In 64 runs, network access was disabled. Production systems were not tested.')

    def runner(self,calls):
        def run(prompt):
            data=json.loads(prompt.split('\n')[-1]);ev=data.get('evidence',data);eid=next(iter(ev));calls.append(data)
            if 'evidence' not in data:
                return json.dumps({'executive_summary':'Invented extraction.','claims':[{'kind':'claim','text':'999 successful production runs.',
                    'evidence':[{'evidence_id':eid,'quote':'Invented quotation.'}]}]})
            claim={'kind':'claim','text':'В 64 запусках сеть была отключена. Рабочие системы не проверяли.',
                   'evidence':[{'evidence_id':eid,'quote':ev[eid]['text']}]}
            return json.dumps({'category':'security','paragraphs':[claim]},ensure_ascii=False)
        return run

    def test_rejected_extraction_continues_with_exact_source_not_model_invention(self):
        calls=[]
        result=analyze(self.con,[self.item],model='fixture',language='ru',run=self.runner(calls),budget=3)
        self.assertTrue(result['complete'])
        self.assertEqual(result['source_fragment_fallbacks'],1)
        self.assertEqual(len(calls),3)
        story_evidence=json.dumps(calls[1])
        self.assertIn(self.item.description,story_evidence)
        self.assertNotIn('999',story_evidence)
        self.assertNotIn('Invented',story_evidence)

    def test_rejected_extraction_is_not_regenerated_on_resume(self):
        from radar.newspaper import AnalysisPending
        calls=[];run=self.runner(calls)
        with self.assertRaises(AnalysisPending):analyze(self.con,[self.item],model='fixture',language='ru',run=run,budget=1)
        result=analyze(self.con,[self.item],model='fixture',language='ru',run=run,budget=2)
        self.assertTrue(result['complete'])
        self.assertEqual(len(calls),3)
        self.assertEqual(result['source_fragment_fallbacks'],1)

    def test_invalid_final_story_still_blocks_publication(self):
        calls=[];normal=self.runner(calls)
        def run(prompt):
            data=json.loads(prompt.split('\n')[-1])
            if 'evidence' not in data:return normal(prompt)
            eid=next(iter(data['evidence']))
            return json.dumps({'category':'security','paragraphs':[{'kind':'claim','text':'999 успешных запусков.',
                'evidence':[{'evidence_id':eid,'quote':'Fabricated quote.'}]}]},ensure_ascii=False)
        with self.assertRaises(EditorialFailure) as raised:
            analyze(self.con,[self.item],model='fixture',language='ru',run=run,budget=3)
        self.assertEqual(raised.exception.phase,'story')
        self.assertEqual(raised.exception.code,'model_grounding_rejected')

    def test_final_evidence_repair_is_bounded_and_still_validated(self):
        from radar.newspaper import stage
        calls=[];budget=[2]
        def run(prompt):
            calls.append(prompt)
            if len(calls)==1:raise ValueError('ungrounded quote for SECRET_SOURCE')
            self.assertIn('exact contiguous source quotes',prompt)
            self.assertNotIn('SECRET_SOURCE',prompt)
            return {'validated':True}
        self.assertEqual(stage(self.con,'fixture',run,budget,phase='story'),{'validated':True})
        self.assertEqual(len(calls),2)
        self.assertEqual(budget,[0])

    def test_second_final_grounding_failure_never_becomes_source_fallback(self):
        from radar.newspaper import stage
        calls=[];budget=[16]
        def run(prompt):calls.append(prompt);raise ValueError('unsupported numerical claim')
        with self.assertRaises(EditorialFailure):stage(self.con,'fixture',run,budget,phase='overview')
        self.assertEqual(len(calls),2)
        self.assertEqual(budget,[14])
        self.assertEqual(self.con.execute('SELECT count(*) FROM editorial_stages').fetchone()[0],0)

    def test_failed_digest_does_not_tell_user_to_keep_waiting_during_worker_exit(self):
        from types import SimpleNamespace
        from radar.telegram_progress import ProgressPanel
        event={'stage':'failed','kind':'digest','error_code':'model_grounding_rejected','error_phase':'story'}
        calls=[]
        def transport(url,payload,timeout=25):
            calls.append(payload)
            return 200,json.dumps({'ok':True,'result':{'message_id':7}}).encode()
        worker=SimpleNamespace(busy=True,drain=lambda:[event])
        panel=ProgressPanel(worker,'123456:SYNTHETIC_progress','42',transport=transport,clock=lambda:0)
        panel.refresh()
        self.assertNotIn('Please wait',calls[-1]['text'])
        buttons=[b['callback_data'] for row in calls[-1]['reply_markup']['inline_keyboard'] for b in row]
        self.assertNotIn('cancel-task',buttons)
