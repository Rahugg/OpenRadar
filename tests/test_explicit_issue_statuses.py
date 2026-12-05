import json
import sqlite3
import unittest
from types import SimpleNamespace

from radar import articles
from radar.article_delivery import settle


class ExplicitIssueStatusTests(unittest.TestCase):
    def test_collection_and_editorial_statuses_are_independent(self):
        collection = {'channel_outcome_counts': {
            'requested': 2, 'fetched_with_relevant_material': 1,
            'cache_reused_with_relevant_material': 0,
            'no_relevant_publication': 0, 'failed': 1, 'deferred': 0,
            'not_checked': 0,
        }}
        complete_editorial = {'complete': True, 'sections': [{'title': 'Checked story'}], 'omissions': []}

        self.assertEqual(articles._collection_status(collection), 'partial')
        self.assertEqual(articles._editorial_status(complete_editorial), 'complete')

    def test_checked_empty_result_is_complete_and_failed_analysis_is_distinct(self):
        collection = {'channel_outcome_counts': {
            'requested': 2, 'fetched_with_relevant_material': 0,
            'cache_reused_with_relevant_material': 1,
            'no_relevant_publication': 1, 'failed': 0, 'deferred': 0,
            'not_checked': 0,
        }}

        self.assertEqual(articles._collection_status(collection), 'complete')
        self.assertEqual(articles._editorial_status({'complete': True, 'sections': [], 'omissions': []}), 'complete')
        self.assertEqual(articles._editorial_status({'complete': False, 'sections': [], 'omissions': []}), 'failed')
        self.assertEqual(articles._collection_status(None), 'not_run')
        self.assertEqual(articles._editorial_status(None), 'not_run')

    def test_missing_requested_outcome_is_not_complete(self):
        collection = {'approved_relevant_channels': 2, 'outcomes': [
            {'state': 'fetched', 'endpoint': 'https://one.example/feed'}
        ]}
        self.assertEqual(articles._collection_status(collection), 'partial')

    def test_deadline_omissions_keep_partial_status(self):
        hierarchy = {'complete': False, 'sections': [{'title': 'Checked'}], 'omissions': [
            {'identity': 'item-b', 'url': 'https://example.org/b', 'ranges': [[10, 40]], 'reason': 'deadline'}
        ]}
        self.assertEqual(articles._editorial_status(hierarchy), 'partial')
        self.assertEqual(hierarchy['omissions'][0], {
            'identity': 'item-b', 'url': 'https://example.org/b', 'ranges': [[10, 40]], 'reason': 'deadline'
        })

    def test_ambiguous_outbox_settlement_persists_without_reclassifying_issue(self):
        con = sqlite3.connect(':memory:')
        con.execute('CREATE TABLE reports (id INTEGER PRIMARY KEY, created_at TEXT, markdown TEXT)')
        con.execute('CREATE TABLE report_runs (report INTEGER, radar TEXT, coverage TEXT)')
        articles.initialize(con)
        article = {
            'radar': 'test', 'period': 'primary', 'language': 'en',
            'generated_at': '2026-12-06T00:00:00+00:00', 'markdown': 'Issue',
            'collection_status': 'partial', 'editorial_status': 'complete',
            'delivery_status': 'not_attempted',
        }
        saved = articles._save_article(con, article, 'cache-key', delivery_job='job', delivery_chat='7')
        report = saved['report_id']
        app = SimpleNamespace(con=con)

        settle(app, 'job', '7', 'unknown')
        row = con.execute('SELECT article FROM digest_articles WHERE report=?', (report,)).fetchone()
        stored = json.loads(row[0])
        self.assertEqual(stored['collection_status'], 'partial')
        self.assertEqual(stored['editorial_status'], 'complete')
        self.assertEqual(stored['delivery_status'], 'unknown')
        self.assertEqual(con.execute('SELECT status FROM digest_delivery_outbox WHERE job=?', ('job',)).fetchone()[0], 'unknown')
        self.assertEqual(articles._delivery_status('cancelled'), 'not_attempted')

    def test_legacy_migration_preserves_complete_corpus_and_marks_ambiguous_delivery(self):
        con = sqlite3.connect(':memory:')
        con.execute('CREATE TABLE reports (id INTEGER PRIMARY KEY, created_at TEXT, markdown TEXT)')
        con.execute('CREATE TABLE digest_articles (report INTEGER PRIMARY KEY, radar TEXT, period TEXT, language TEXT, cache_key TEXT, article TEXT)')
        con.execute('CREATE TABLE digest_delivery_outbox (job TEXT PRIMARY KEY, report INTEGER, chat TEXT, status TEXT)')
        con.execute('CREATE TABLE digest_article_jobs (job TEXT PRIMARY KEY, report INTEGER)')
        con.execute('CREATE TABLE article_delivery (report INTEGER, chat TEXT, part INTEGER, status TEXT, method TEXT, message_id INTEGER)')
        old = {'coverage': {'preliminary': True, 'editorial_incomplete': False, 'current_channels': 2},
               'analysis': {'complete_corpus_processed': True, 'omissions': []}, 'mode': 'full'}
        con.execute('INSERT INTO digest_articles VALUES (?,?,?,?,?,?)', (4,'test','primary','en','old',json.dumps(old)))
        con.execute('INSERT INTO digest_delivery_outbox VALUES (?,?,?,?)', ('old-job',4,'7','unknown'))

        articles.initialize(con)
        migrated = json.loads(con.execute('SELECT article FROM digest_articles WHERE report=4').fetchone()[0])
        self.assertEqual(migrated['collection_status'], 'partial')
        self.assertEqual(migrated['editorial_status'], 'complete')
        self.assertEqual(migrated['delivery_status'], 'unknown')
        self.assertTrue(migrated['coverage']['preliminary'])

    def test_legacy_preliminary_from_editorial_gap_does_not_corrupt_collection_status(self):
        con = sqlite3.connect(':memory:')
        con.execute('CREATE TABLE reports (id INTEGER PRIMARY KEY, created_at TEXT, markdown TEXT)')
        con.execute('CREATE TABLE digest_articles (report INTEGER PRIMARY KEY, radar TEXT, period TEXT, language TEXT, cache_key TEXT, article TEXT)')
        con.execute('CREATE TABLE digest_delivery_outbox (job TEXT PRIMARY KEY, report INTEGER, chat TEXT, status TEXT)')
        con.execute('CREATE TABLE digest_article_jobs (job TEXT PRIMARY KEY, report INTEGER)')
        con.execute('CREATE TABLE article_delivery (report INTEGER, chat TEXT, part INTEGER, status TEXT, method TEXT, message_id INTEGER)')
        old = {'coverage': {'preliminary': True, 'editorial_incomplete': True,
                            'current_channels': 4, 'approved_relevant_channels': 4,
                            'failed': 0, 'deferred': 0},
               'analysis': {'complete_corpus_processed': False, 'omissions': [{'identity': 'item-b'}]},
               'mode': 'full'}
        con.execute('INSERT INTO digest_articles VALUES (?,?,?,?,?,?)', (5,'test','primary','en','legacy-editorial',json.dumps(old)))

        articles.initialize(con)
        migrated = json.loads(con.execute('SELECT article FROM digest_articles WHERE report=5').fetchone()[0])
        self.assertEqual(migrated['collection_status'], 'complete')
        self.assertEqual(migrated['editorial_status'], 'partial')

    def test_legacy_complete_flag_without_collection_evidence_stays_conservative(self):
        con = sqlite3.connect(':memory:')
        con.execute('CREATE TABLE reports (id INTEGER PRIMARY KEY, created_at TEXT, markdown TEXT)')
        con.execute('CREATE TABLE digest_articles (report INTEGER PRIMARY KEY, radar TEXT, period TEXT, language TEXT, cache_key TEXT, article TEXT)')
        con.execute('CREATE TABLE digest_delivery_outbox (job TEXT PRIMARY KEY, report INTEGER, chat TEXT, status TEXT)')
        con.execute('CREATE TABLE digest_article_jobs (job TEXT PRIMARY KEY, report INTEGER)')
        con.execute('CREATE TABLE article_delivery (report INTEGER, chat TEXT, part INTEGER, status TEXT, method TEXT, message_id INTEGER)')
        old = {'coverage': {'preliminary': False},
               'analysis': {'complete_corpus_processed': True, 'omissions': []}, 'mode': 'full'}
        con.execute('INSERT INTO digest_articles VALUES (?,?,?,?,?,?)', (6,'test','primary','en','legacy-ambiguous',json.dumps(old)))

        articles.initialize(con)
        migrated = json.loads(con.execute('SELECT article FROM digest_articles WHERE report=6').fetchone()[0])
        self.assertEqual(migrated['collection_status'], 'not_run')


if __name__ == '__main__':
    unittest.main()
