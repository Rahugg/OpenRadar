"""Reviewed engineering feed declarations and launch behavior, synthetic RSS only."""
import tempfile
import unittest
from pathlib import Path

from radar.app import Application
from radar.channels import ADAPTERS, policy_state
from radar.startup import approve_launch_sources

EXPECTED = {
    'cloudflare-blog-rss': 'https://blog.cloudflare.com/rss/',
    'stripe-dev-rss': 'https://stripe.dev/blog/feed',
    'netflix-tech-rss': 'https://netflixtechblog.com/feed',
    'meta-engineering-rss': 'https://engineering.fb.com/feed/',
    'zerodha-tech-rss': 'https://zerodha.tech/index.xml',
    'razorpay-engineering-rss': 'https://engineering.razorpay.com/feed',
    'mitchell-writing-rss': 'https://mitchellh.com/feed.xml',
    'superlogical-updates-rss': 'https://www.superlogical.com/updates/rss.xml',
}


class EngineeringSourceTests(unittest.TestCase):
    def test_offered_feeds_have_exact_reviewed_scope_parse_and_launch_approval(self):
        body = (b'<rss version="2.0"><channel><title>Synthetic engineering publisher</title>'
                b'<item><title>Improving retry budgets</title><link>https://example.org/engineering</link>'
                b'<pubDate>Fri, 04 Dec 2026 12:00:00 GMT</pubDate>'
                b'<description>A synthetic case study compares timeout budgets and retry jitter under load.</description>'
                b'</item></channel></rss>')
        with tempfile.TemporaryDirectory() as d, Application(Path(d), transport=lambda *a: self.fail('network')) as app:
            for ident, endpoint in EXPECTED.items():
                with self.subTest(source=ident):
                    self.assertTrue(ident in app.plans, ident)
                    plan = app.plans[ident]
                    self.assertEqual(plan['endpoint'], endpoint)
                    self.assertEqual(policy_state(plan), 'unavailable' if ident == 'netflix-tech-rss' else None)
                    self.assertFalse(plan.get('article_paths'))
                    parsed = ADAPTERS[plan['adapter_id']](body, plan['record_ids'][0])
                    self.assertEqual(parsed[0].title, 'Improving retry budgets')
                    self.assertIn('retry jitter', parsed[0].description)
            approve_launch_sources(app, output=lambda _: None)
            self.assertTrue((set(EXPECTED) - {'netflix-tech-rss','razorpay-engineering-rss','mitchell-writing-rss'}) <= set(app.approved()))
            self.assertNotIn('netflix-tech-rss', app.approved())
            self.assertNotIn('razorpay-engineering-rss', app.approved())
            self.assertNotIn('mitchell-writing-rss', app.approved())
            self.assertEqual(app.attempts, 0)

    def test_unresolved_requested_blogs_remain_distinct_research_candidates(self):
        import json
        with tempfile.TemporaryDirectory() as d, Application(Path(d)) as app:
            bundle = json.loads(app.con.execute('SELECT bundle FROM radars WHERE id=?', ('ai-engineering',)).fetchone()[0])
            ids = {p['id'] for p in bundle['sources']['entries']}
            for ident in ('src-aws-builders-library', 'src-discord-engineering', 'src-uber-engineering', 'src-swiggy-bytes'):
                self.assertIn(ident, ids)
                self.assertFalse(any('sources:' + ident in p['record_ids'] for p in app.plans.values()))
