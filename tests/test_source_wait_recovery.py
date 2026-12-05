"""Bounded large feeds and terminal source errors; no live network."""
import sqlite3
import tempfile
from pathlib import Path
import unittest
from types import SimpleNamespace

from radar.core import parse_feed
from radar import collection_jobs
from radar.telegram_progress import _waiting_text


class SourceWaitRecoveryTests(unittest.TestCase):
    def test_large_valid_feed_retains_bounded_entries_and_reports_truncation(self):
        body=('<rss><channel>'+''.join(
            f'<item><title>Post {n}</title><link>https://example.org/{n}</link></item>'
            for n in range(112))+'</channel></rss>').encode()
        warnings=[]
        items=parse_feed(body,'fixture',warnings=warnings)
        self.assertEqual(len(items),100)
        self.assertEqual(items[-1].url,'https://example.org/99')
        self.assertIn('feed entries truncated',warnings)
        with self.assertRaises(ValueError):
            parse_feed(body.replace(b'</rss>',b'</broken>'),'fixture')

    def test_permanent_error_and_backoff_do_not_delay_available_digest(self):
        con=sqlite3.connect(':memory:');self.addCleanup(con.close)
        collection_jobs.initialize(con)
        con.execute('CREATE TABLE attempts (run TEXT)')
        con.execute("INSERT INTO collection_jobs VALUES ('job','ai-engineering','primary','ru',100,'collecting',?, '{}',NULL,NULL)",
                    ('{"broken":"fp","waiting":"fp"}',))
        app=SimpleNamespace(con=con,select_channels=lambda radar:None,
            plans={i:{'fingerprint':'fp','endpoint':'https://'+i+'.example/feed'} for i in ('broken','waiting')},
            gate=lambda source:None,now=lambda:100)
        app.collect_for_digest=lambda *a,**kw:{'outcomes':[
            {'endpoint':app.plans['broken']['endpoint'],'scheduled':True,'parsed':False,'attempts':0,'channels':['broken'],'state':'stale','error_code':'invalid_source_payload'},
            {'endpoint':app.plans['waiting']['endpoint'],'scheduled':True,'parsed':False,'attempts':0,'channels':['waiting'],'state':'deferred_ttl','deferral_reason':'source_backoff','next_at':200}]}
        result=collection_jobs.advance(app,'job')
        self.assertEqual(result['unavailable_channels'],1)
        self.assertEqual(result['deferred_channels'],1)
        self.assertEqual(con.execute('SELECT state,next_at FROM collection_jobs').fetchone(),('ready_for_analysis',None))

    def test_source_errors_are_visible_even_during_backoff(self):
        text=_waiting_text({'stage':'incomplete','sources':[
            {'source':'fixture','reason':'source_backoff','error_code':'unexpected_content_type'}]},None,'ru')
        self.assertIn('unexpected_content_type',text)
        self.assertNotIn('Продолжу автоматически',text)

    def test_lethain_uses_publisher_announced_feed_without_autoapproval(self):
        from radar.collect import Collector
        with tempfile.TemporaryDirectory() as tmp:
            with Collector(Path(tmp)/'state.sqlite3') as reader:
                self.assertEqual(reader.plans['person-rss-lethain']['endpoint'],'https://lethain.com/feeds.xml')
                self.assertNotIn('person-rss-lethain',reader.approved())

    def test_collector_reports_large_feed_as_bounded_success(self):
        from radar.collect import Collector, Response
        body=('<rss><channel>'+''.join(
            f'<item><title>Post {n}</title><link>https://example.org/{n}</link></item>'
            for n in range(112))+'</channel></rss>').encode()
        clock=[100000.0]
        def wire(url,headers):
            if url.endswith('/robots.txt'):
                return Response(200,{'content-type':'text/plain'},b'User-agent: *\nAllow: /')
            return Response(200,{'content-type':'application/rss+xml'},body)
        with tempfile.TemporaryDirectory() as tmp:
            with Collector(Path(tmp)/'state.sqlite3',transport=wire,now=lambda:clock[0],
                           jitter=lambda:0,sleep=lambda s:clock.__setitem__(0,clock[0]+s)) as reader:
                reader.approve('simon')
                items,outcome=reader.collect('simon')
                self.assertEqual(len(items),100)
                self.assertEqual(outcome['state'],'fetched')
                self.assertEqual(outcome['invalid_entries'],0)
                self.assertTrue(outcome['feed_truncated'])
                self.assertEqual(reader.attempts,2)
