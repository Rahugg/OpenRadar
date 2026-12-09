"""Documented feed access rules, synthetic responses only."""
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from radar.collect import Collector, Response

FEED=b'<rss><channel><item><title>Agent harness experiment</title><link>https://example.org/experiment</link><description>Measured agent tool failures with a verification harness.</description></item></channel></rss>'


class PublicationSourceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name);self.now=[100000.0];self.calls=[]
        guard=patch.object(socket.socket,'connect',side_effect=AssertionError('no live network'))
        guard.start();self.addCleanup(guard.stop)

    def reader(self,robots_status=404,feed_status=200):
        def wire(url,headers):
            self.calls.append(url)
            return Response(robots_status,{'content-type':'text/html'},b'not found') if url.endswith('/robots.txt') else Response(feed_status,{'content-type':'application/rss+xml'},FEED)
        return Collector(self.path/'radar.sqlite3',now=lambda:self.now[0],jitter=lambda:0,
            sleep=lambda s:self.now.__setitem__(0,self.now[0]+s),transport=wire)

    def test_absent_robots_does_not_mark_reviewed_feed_gone(self):
        for status in (404,410):
            with self.subTest(status=status):
                self.path=Path(self.tmp.name)/str(status);self.path.mkdir(mode=0o700)
                with self.reader(status) as reader:
                    reader.approve('simon');items,outcome=reader.collect('simon')
                    self.assertEqual(outcome['state'],'fetched')
                    self.assertEqual(len(items),1)
                    self.assertEqual(reader.attempts,2)
                    self.assertEqual(reader.collect('simon')[1]['state'],'cached')
                    self.assertEqual(reader.attempts,2)

    def test_forbidden_and_unreachable_robots_still_fail_closed(self):
        for status in (401,403,451,500,503):
            with self.subTest(status=status):
                self.path=Path(self.tmp.name)/str(status);self.path.mkdir(mode=0o700)
                with self.reader(status) as reader:
                    reader.approve('simon');items,outcome=reader.collect('simon')
                    self.assertEqual(items,[])
                    self.assertIn(outcome['state'],('restricted','failed'))
                    self.assertEqual(reader.attempts,1)

    def test_missing_feed_is_still_gone(self):
        with self.reader(404,404) as reader:
            reader.approve('simon');items,outcome=reader.collect('simon')
            self.assertEqual(items,[])
            self.assertEqual(outcome['state'],'stale')
            self.assertEqual(outcome['error_code'],'endpoint_not_found')

    def test_old_negative_robots_result_has_bounded_expiry(self):
        with self.reader() as reader:
            reader.approve('simon')
            robots='https://simonwillison.net/robots.txt'
            reader._state(robots,'stale',error_code='endpoint_not_found')
            self.assertEqual(reader.fetch('simon',robots=True).state,'cached')
            self.assertEqual(reader.attempts,0)
            self.now[0]+=21601
            self.assertEqual(reader.fetch('simon',robots=True).state,'fetched')
            self.assertEqual(reader.attempts,1)

    def test_malformed_feed_is_not_reparsed_or_retried_until_review(self):
        body=b'<!DOCTYPE rss [<!ENTITY canary "SYNTHETIC_MALFORMED_FEED_CANARY">]><rss>&canary;'
        def wire(url,headers):
            self.calls.append(url)
            return Response(404,{},b'') if url.endswith('/robots.txt') else Response(200,{
                'content-type':'application/rss+xml','etag':'"malformed-v1"',
                'last-modified':'Tue, 09 Dec 2026 00:00:00 GMT'},body)
        with Collector(self.path/'radar.sqlite3',now=lambda:self.now[0],jitter=lambda:0,
                sleep=lambda s:self.now.__setitem__(0,self.now[0]+s),transport=wire) as reader:
            reader.approve('simon')
            self.assertEqual(reader.collect('simon')[1]['state'],'failed_parse')
            endpoint=reader.plans['simon']['endpoint']
            cache=reader.con.execute(
                'SELECT body,etag,modified FROM fetch_cache WHERE url=?',(endpoint,)
            ).fetchone()
            self.assertEqual(cache,(None,None,None))
            health=reader.con.execute(
                'SELECT state,error_code FROM source_health WHERE url=?',(endpoint,)
            ).fetchone()
            self.assertEqual(health,('stale','invalid_source_payload'))
            self.assertNotIn('SYNTHETIC_MALFORMED_FEED_CANARY','\n'.join(reader.con.iterdump()))
            attempts=reader.attempts
            self.assertEqual(reader.collect('simon')[1]['state'],'stale')
            self.assertEqual(reader.attempts,attempts)
            self.assertEqual(len(self.calls),2)  # only robots and one feed request

    def test_research_batches_and_original_people_are_preserved(self):
        import json
        root=Path(__file__).resolve().parents[1]
        if not (root/'docs/review/publication-research-2026-12-03.json').is_file():
            self.skipTest('private source-research audit records are not part of the public repository')
        ledger=json.loads((root/'docs/review/publication-research-2026-12-03.json').read_text())
        seeds=json.loads((root/'presets/ai-engineering/people.yaml').read_text())['entries']
        original={r['baseline_id'] for r in json.loads((root/'presets/ai-engineering/identity-baseline.json').read_text())['records'] if r['registry']=='people'}
        self.assertEqual({p['record_id'] for p in ledger['people']},original)
        self.assertEqual(len(original),92)
        self.assertTrue(original <= {'people:'+p['id'] for p in seeds})
        self.assertEqual(len(ledger['batches']),6)
        self.assertTrue(all(len(b['documents'])<=20 and len(b['queries'])<=5 for b in ledger['batches']))
        self.assertEqual(sum(len(b['documents']) for b in ledger['batches']),120)
        self.assertEqual(sum(len(b['queries']) for b in ledger['batches']),30)
        self.assertTrue(all(p['review_status']!='queued_for_new_publication_review' for p in ledger['people']))

    def test_added_publication_plans_parse_without_automatic_approval(self):
        import json
        from radar.channels import ADAPTERS
        with self.reader() as reader:
            for ident in ('person-rss-lilian','person-rss-badlogicgames','person-atom-obra','person-atom-dhh',
                          'person-rss-navan','person-rss-birgitta','person-rss-rasbt','martinfowler-publication'):
                plan=reader.plans[ident]
                self.assertEqual(plan['access'],'public_allowed')
                self.assertEqual(reader.gate(ident),'disabled')
                self.assertEqual(len(ADAPTERS[plan['adapter_id']](FEED,plan['record_ids'][0],base_url=plan['endpoint'],warnings=[])),1)
            for ident,actor in (('person-bsky-obra','s.ly'),('person-bsky-antfu7','antfu.me'),
                    ('person-bsky-kelseyhightower','kelseyhightower.com'),('person-bsky-wesbos','wesbos.com'),
                    ('person-bsky-natolambert','natolambert.bsky.social'),('person-bsky-martinfowler','martinfowler.com'),
                    ('person-bsky-jeremyphoward','howard.fm')):
                from test_people_channels import bsky_post
                plan=reader.plans[ident]
                rows=ADAPTERS['bsky_author_feed'](json.dumps({'feed':[bsky_post(handle=actor)]}).encode(),
                    plan['record_ids'][0],base_url=plan['endpoint'],warnings=[])
                self.assertEqual(len(rows),1)
                self.assertEqual(rows[0].author,actor)
                self.assertEqual(reader.gate(ident),'disabled')
            self.assertEqual(reader.plans['martinfowler-publication']['author_record_ids'],[])
            self.assertNotEqual(reader.plans['latent-space-articles']['access'],'public_allowed')
            self.assertEqual(reader.attempts,0)
