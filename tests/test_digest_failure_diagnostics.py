"""Failure metadata only: no model/source/network calls."""
import sqlite3
import unittest

class DigestFailureTests(unittest.TestCase):
    def test_stage_failure_is_classified_without_retaining_source_or_provider_text(self):
        from radar.newspaper import stage, EditorialFailure
        con=sqlite3.connect(':memory:');self.addCleanup(con.close)
        def invalid(prompt):raise ValueError('ungrounded quote for SECRET_SOURCE_TEXT')
        with self.assertRaises(EditorialFailure) as raised:
            stage(con,'PRIVATE_PROMPT',invalid,[1],phase='extraction')
        self.assertEqual(raised.exception.code,'model_grounding_rejected')
        self.assertEqual(raised.exception.phase,'extraction')
        self.assertNotIn('SECRET',str(raised.exception))
        self.assertEqual(con.execute('SELECT count(*) FROM editorial_stages').fetchone()[0],0)

    def test_output_budget_has_distinct_code(self):
        from radar.newspaper import stage, EditorialFailure
        con=sqlite3.connect(':memory:');self.addCleanup(con.close)
        def exhausted(prompt):raise ValueError('local generation output budget exhausted')
        with self.assertRaises(EditorialFailure) as raised:stage(con,'fixture',exhausted,[1],phase='extraction')
        self.assertEqual(raised.exception.code,'model_output_limit')

    def test_background_retains_failure_code_but_never_exception_contents(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from radar.app import Application
        from radar.background import BackgroundCollection
        from radar.newspaper import EditorialFailure
        with tempfile.TemporaryDirectory() as tmp, Application(Path(tmp)/'data') as app:
            worker=BackgroundCollection(app);self.addCleanup(worker.close)
            with patch('radar.background.collection_jobs.advance',return_value={}),patch.object(Application,'digest',side_effect=EditorialFailure('model_output_limit','extraction')):
                self.assertTrue(worker.request_digest('ai-engineering','primary'))
                worker.thread.join(5)
                self.assertFalse(worker.busy)
            row=app.con.execute('SELECT code,phase FROM digest_failures').fetchone()
            self.assertEqual(row,('model_output_limit','extraction'))
            events=worker.drain()
            failed=next(e for e in events if e['stage']=='failed')
            self.assertEqual(failed['error_code'],'model_output_limit')
            self.assertFalse(any(e['stage']=='completed' for e in events))
            self.assertEqual(app.con.execute('SELECT state FROM collection_jobs').fetchone()[0],'incomplete')

    def test_telegram_and_console_show_safe_code_and_reject_arbitrary_details(self):
        from radar.telegram_progress import ProgressPanel
        from types import SimpleNamespace
        panel=ProgressPanel(SimpleNamespace(busy=False),'fixture','42',transport=lambda *args:None,clock=lambda:0)
        event={'kind':'digest','stage':'failed','error_code':'model_output_limit','error_phase':'extraction'}
        panel.pending=event
        self.assertIn('model_output_limit',panel.status_line())
        self.assertIn('обрезан',panel._failure_detail(event,'ru'))
        self.assertEqual(panel._failure_detail({**event,'error_code':'PRIVATE_SECRET'}),'')
