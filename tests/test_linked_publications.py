"""Synthetic scope-controlled HTML requests; no public endpoint smoke."""
import copy
import hashlib
import json
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from radar.collect import Collector
from radar.core import Item
from radar.net import Response

PAGE=b'<html><head><meta name="author" content="Synthetic Researcher"><meta property="article:published_time" content="2026-12-03T00:00:00Z"></head><body><nav>Ignore navigation</nav><article><h1>Agent isolation experiment</h1><p>We measured agent behavior in an isolated environment. No practical cryptographic attack was demonstrated.</p><p>Network access was disabled during all trials. The result does not establish production safety.</p></article><script>never_execute()</script></body></html>'
URL='https://publication.example/articles/experiment'


class LinkedPublicationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.clock=[100000.0];self.calls=[]
        guard=patch.object(socket.socket,'connect',side_effect=AssertionError('no live network'))
        guard.start();self.addCleanup(guard.stop)

    def reader(self,scope=True,robots=404,status=200):
        def wire(url,headers):
            self.calls.append(url)
            return Response(robots,{'content-type':'text/plain'},b'User-agent: *\nDisallow: /articles/') if url.endswith('/robots.txt') else Response(status,{'content-type':'text/html'},PAGE)
        reader=Collector(Path(self.tmp.name)/'data.sqlite3',transport=wire,now=lambda:self.clock[0],jitter=lambda:0,sleep=lambda seconds:self.clock.__setitem__(0,self.clock[0]+seconds))
        plan=copy.deepcopy(reader.plans['simon'])
        plan.update(endpoint='https://publication.example/feed.xml',service='publication.example',author_record_ids=[],record_ids=['sources:src-008'])
        if scope:plan.update(article_paths=['/articles/'],article_policy_evidence=['https://publication.example/collection-policy'])
        plan['fingerprint']=hashlib.sha256(json.dumps(plan,sort_keys=True).encode()).hexdigest()
        reader.plans={'fixture':{**plan,'id':'fixture'}}
        reader.approve('fixture')
        return reader

    def propose(self,reader,url=URL):
        from radar.discovery import proposals
        parent=Item('sources:src-008',url,'Synthetic article',published_at='2026-12-03T00:00:00Z',description='Original engineering analysis with substantive content.',external_id='fixture-parent',channel_provenance=(('fixture','sources:src-008',False),))
        reader.store.save_items([parent])
        proposals(reader,[parent])

    def test_unscoped_or_unobserved_target_never_dispatches(self):
        with self.reader(scope=False) as reader:
            self.propose(reader)
            with self.assertRaises(ValueError):reader.fetch('fixture',article_url=URL)
            self.assertEqual(reader.attempts,0)
        with self.reader() as reader:
            with self.assertRaises(ValueError):reader.fetch('fixture',article_url=URL)
            self.assertEqual(reader.attempts,0)

    def test_scoped_observed_page_uses_governor_cache_and_article_parser(self):
        from radar.publications import parse_article
        with self.reader() as reader:
            self.propose(reader)
            result=reader.fetch('fixture',article_url=URL)
            self.assertEqual(result.state,'fetched')
            self.assertEqual(reader.attempts,2)
            item=parse_article(result.body,'sources:src-008',URL)
            self.assertEqual(item.author,'Synthetic Researcher')
            self.assertIn('No practical cryptographic attack',item.description)
            self.assertNotIn('never_execute',item.description)
            self.assertNotIn('Ignore navigation',item.description)
            self.assertEqual(reader.fetch('fixture',article_url=URL).state,'cached')
            self.assertEqual(reader.attempts,2)

    def test_scope_rejects_cross_host_traversal_and_account_paths(self):
        from radar.publications import scope_allows
        with self.reader() as reader:
            plan=reader.plans['fixture']
            for target in ('https://other.example/articles/a','https://publication.example/articles/%2e%2e/admin',
                    'https://publication.example/articles/../admin','https://publication.example/articles/a?token=x',
                    'https://publication.example/articles/admin/a'):
                self.assertFalse(scope_allows(plan,target))

    def test_robots_article_path_denial_is_checked_before_page_request(self):
        with self.reader(robots=200) as reader:
            self.propose(reader)
            result=reader.fetch('fixture',article_url=URL)
            self.assertEqual(result.state,'restricted')
            self.assertEqual(reader.attempts,1)
            self.assertEqual(len(self.calls),1)

    def test_declared_html_gate_or_missing_article_is_not_bypassed(self):
        from radar.publications import parse_article
        for body in (b'<html><body>Login to continue</body></html>',b'<article><h1>Subscribe</h1><p>Subscribe to continue reading.</p></article>'):
            with self.assertRaises(ValueError):parse_article(body,'fixture',URL)

    def test_queue_persists_success_and_does_not_repeat_on_resume(self):
        from datetime import datetime, timezone
        from radar.publications import collect_linked
        end=datetime(2026,12,4,tzinfo=timezone.utc).timestamp()
        with self.reader() as reader:
            self.propose(reader)
            items,result=collect_linked(reader,start=end-86400,end=end)
            self.assertEqual(len(items),1)
            self.assertEqual(result['attempts'],2)
            self.assertEqual(result['pending'],0)
            self.assertTrue(all(not author for _,_,author in items[0].channel_provenance))
            _,again=collect_linked(reader,start=end-86400,end=end)
            self.assertEqual(again['attempts'],0)
            self.assertEqual(reader.con.execute('SELECT state FROM linked_article_checks').fetchone()[0],'fetched')

    def test_zero_page_allowance_keeps_queue_pending_without_requests(self):
        from datetime import datetime, timezone
        from radar.publications import collect_linked
        end=datetime(2026,12,4,tzinfo=timezone.utc).timestamp()
        with self.reader() as reader:
            self.propose(reader)
            items,result=collect_linked(reader,start=end-86400,end=end,limit=0)
            self.assertEqual(items,[])
            self.assertEqual(result['pending'],1)
            self.assertEqual(reader.attempts,0)
            self.assertGreater(result['next_at'],reader.now())

    def test_expired_parent_and_changed_fingerprint_do_not_dispatch(self):
        from datetime import datetime, timezone
        from radar.publications import collect_linked
        end=datetime(2026,12,4,tzinfo=timezone.utc).timestamp()
        with self.reader() as reader:
            self.propose(reader)
            _,result=collect_linked(reader,start=end+86400,end=end+172800)
            self.assertEqual(result['attempts'],0)
            reader.plans['fixture']['fingerprint']='changed'
            _,result=collect_linked(reader,start=end-86400,end=end)
            self.assertEqual(result['attempts'],0)

    def test_code_literals_and_relative_references_survive_html_parsing(self):
        from radar.publications import parse_article
        body=PAGE.replace(b'</article>',b'<pre>Generic&lt;T&gt; keeps exact type parameters in the experiment.</pre><a href="/articles/related">Related analysis</a></article>')
        item=parse_article(body,'fixture',URL)
        self.assertIn('Generic<T>',item.description)
        self.assertIn('https://publication.example/articles/related',item.description)

    def test_full_article_wins_over_teaser_regardless_of_observation_order(self):
        from radar.core import ranked_items
        from dataclasses import replace
        teaser=Item('fixture',URL,'Experiment',description='Short teaser')
        article=replace(teaser,description='Complete original engineering analysis. '*20)
        self.assertEqual(ranked_items([article,teaser],[],limit=1)[0],article)
        self.assertEqual(ranked_items([teaser,article],[],limit=1)[0],article)

    def test_pending_article_does_not_delay_available_digest_and_preserves_run_identity(self):
        import sqlite3
        from types import SimpleNamespace
        from radar import collection_jobs
        con=sqlite3.connect(':memory:');self.addCleanup(con.close)
        collection_jobs.initialize(con)
        con.execute('CREATE TABLE attempts (run TEXT)')
        con.execute("INSERT INTO collection_jobs VALUES ('fixed-job','ai-engineering','primary','ru',1,'collecting','{}','{}',NULL,NULL)")
        from radar.publications import initialize as initialize_publications
        initialize_publications(con)
        con.execute('CREATE TABLE items (identity TEXT,url TEXT,title TEXT,source TEXT,published_at TEXT,submitted_at TEXT,retrieved_at TEXT,version TEXT)')
        con.execute('CREATE TABLE observations (identity TEXT,source TEXT,title TEXT,author TEXT,published_at TEXT,submitted_at TEXT,description TEXT,first_retrieved_at TEXT,retrieved_at TEXT)')
        con.execute("INSERT INTO items VALUES ('parent','https://publisher.example/story','Story','publisher','1970-01-01T00:00:00+00:00',NULL,'1970-01-01T00:00:00+00:00','v1')")
        con.execute("INSERT INTO observations VALUES ('parent','publisher','Story','','1970-01-01T00:00:00+00:00',NULL,'body','1970-01-01T00:00:00+00:00','1970-01-01T00:00:00+00:00')")
        con.execute("INSERT INTO article_scope_proofs VALUES ('ai-engineering','fixture','fixture-v1','https://publisher.example/story','https://publisher.example/article/',0)")
        con.execute("INSERT INTO linked_article_checks VALUES ('ai-engineering','fixture','fixture-v1','https://publisher.example/article/','pending',1,40,NULL)")
        app=SimpleNamespace(con=con,plans={'fixture':{'fingerprint':'fixture-v1'}},scope='ai-engineering',
            select_channels=lambda radar:None,approved=lambda:['fixture'],gate=lambda source:None,now=lambda:10,
            collect_for_digest=lambda *args,**kwargs:self.fail('terminal job must not re-enter source collection'))
        future=collection_jobs.advance(app,'fixed-job')
        self.assertEqual(future['linked_publications']['pending'],1)
        self.assertEqual(future['linked_publications']['next_at'],40)
        self.assertEqual(con.execute('SELECT next_at FROM linked_article_checks').fetchone(),(40,))
        con.execute('UPDATE linked_article_checks SET next_at=5')
        due=collection_jobs.advance(app,'fixed-job')
        self.assertEqual(due['linked_publications']['pending'],1)
        self.assertEqual(due['linked_publications']['next_at'],5)
        self.assertEqual(con.execute('SELECT next_at FROM linked_article_checks').fetchone(),(5,))
        self.assertEqual(app.run_id,'fixed-job')
        self.assertEqual(con.execute('SELECT state,next_at FROM collection_jobs').fetchone(),('ready_for_analysis',None))
