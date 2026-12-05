"""Only actual, exact-plan collection proof admits bundled daily publications."""
import tempfile
import unittest
from pathlib import Path

from radar.app import Application
from radar.channels import publication_channel
from radar.startup import approve_launch_sources


class PublicationQualificationTests(unittest.TestCase):
    def test_launch_only_approves_actual_publications_and_removes_old_failed_grants(self):
        with tempfile.TemporaryDirectory() as d, Application(Path(d)) as app:
            app.approve('razorpay-engineering-rss')
            app.approve('hn')
            self.assertIn('hn', app.approved())
            approve_launch_sources(app, output=lambda _: None)
            self.assertNotIn('razorpay-engineering-rss', app.approved())
            self.assertNotIn('hn', app.approved())
            self.assertIn('simon', app.approved())
            self.assertIn('superlogical-updates-rss', app.approved())
            self.assertEqual(len(app.approved()), 29)
            self.assertEqual(app.attempts, 0)

    def test_unqualified_bundled_channel_cannot_be_fetched_for_a_digest(self):
        with tempfile.TemporaryDirectory() as d, Application(Path(d), transport=lambda *a:self.fail('unqualified fetch')) as app:
            app.approve('razorpay-engineering-rss')
            self.assertFalse(publication_channel('ai-engineering', app.plans['razorpay-engineering-rss']))
            result=app.collect_for_digest('ai-engineering')
            self.assertEqual(result['approved_relevant_channels'], 0)
            self.assertEqual(result['request_count'], 0)

    def test_plan_change_cannot_inherit_old_collection_proof(self):
        from radar.channels import apply_publication_qualifications
        plan={'id':'example','fingerprint':'a'*64,'endpoint':'https://example.org/feed','adapter_id':'rss'}
        proof={'example':{'fingerprint':'a'*64,'endpoint':'https://example.org/feed','adapter':'rss'}}
        self.assertTrue(apply_publication_qualifications({'example':plan},proof)['example']['publication_qualified'])
        changed={**plan,'fingerprint':'b'*64}
        self.assertFalse(apply_publication_qualifications({'example':changed},proof)['example']['publication_qualified'])
        self.assertFalse(apply_publication_qualifications({'example':plan},{})['example']['publication_qualified'])

    def test_default_background_collection_never_dispatches_unqualified_sources(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d, Application(Path(d)) as app:
            app.approve('simon'); app.approve('razorpay-engineering-rss')
            with patch('radar.app.collect_selected', return_value=([], [])) as collected:
                app.run('ai-engineering')
            sources = list(collected.call_args.args[1])
            self.assertIn('simon', sources)
            self.assertNotIn('razorpay-engineering-rss', sources)

    def test_source_backoff_does_not_start_a_robots_request(self):
        with tempfile.TemporaryDirectory() as d, Application(Path(d), now=lambda:100000,
                transport=lambda *a:self.fail('backoff must not make a robots/feed request')) as app:
            app.approve('simon')
            app._state(app.plans['simon']['endpoint'], 'failed', True, 'connection_failure')
            result=app.run('ai-engineering')
            row=next(r for r in result['coverage'] if r['source']=='simon')
            self.assertEqual(row['state'], 'deferred_ttl')
            self.assertEqual(app.attempts, 0)

    def test_collection_receipts_need_real_timezone_aware_dates(self):
        import json
        from radar.channels import load_publication_qualifications
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); (root/'docs').mkdir()
            for stamp in (42, 'invalid', '2026-12-05T12:00:00'):
                document={'schema_version':1,'checked_on':'2026-12-05','entries':[{
                    'source':'fixture','adapter':'rss','fingerprint':'a'*64,'endpoint':'https://example.org/feed',
                    'substantive_dated_items':1,'sample':{'url':'https://example.org/article',
                        'provided_text_characters':100,'published_at':stamp}}]}
                (root/'docs/publication-qualifications.json').write_text(json.dumps(document))
                with self.subTest(date=stamp), self.assertRaises(ValueError):
                    load_publication_qualifications(root)

    def test_unqualified_channels_are_absent_from_normal_source_review(self):
        with tempfile.TemporaryDirectory() as d, Application(Path(d)) as app:
            review=app.preset_review('ai-engineering')
            self.assertEqual(review['channel_count'], 29)
            self.assertNotIn('razorpay-engineering-rss',{p['id'] for p in review['eligible_channels']})
            self.assertEqual(review['blocked_channels']['qualification_required'], 10)
            coverage=app.preset_coverage('ai-engineering')
            self.assertEqual(coverage['validated_channels'], 29)
            self.assertEqual(coverage['policy_eligible_channels'], 39)
            self.assertEqual(coverage['unsupported_or_disabled_channels'], 15)

    def test_imported_primary_radar_cannot_bypass_collection_qualification(self):
        with tempfile.TemporaryDirectory() as d, Application(Path(d)) as app:
            with app.con:
                app.con.execute('UPDATE radar_channel_origin SET mode=? WHERE radar=?',
                                ('imported', 'ai-engineering'))
            app.select_channels('ai-engineering')
            self.assertFalse(publication_channel('ai-engineering', app.plans['razorpay-engineering-rss']))
            self.assertTrue(publication_channel('ai-engineering', app.plans['simon']))
