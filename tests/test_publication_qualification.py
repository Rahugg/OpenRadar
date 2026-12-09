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

    def test_manual_approval_cannot_dispatch_unqualified_publication(self):
        calls=[]
        def transport(*args):
            calls.append(args)
            self.fail('unqualified publication reached transport')
        with tempfile.TemporaryDirectory() as d, Application(Path(d), transport=transport) as app:
            app.approve('razorpay-engineering-rss')
            result=app.fetch('razorpay-engineering-rss')
            self.assertEqual(result.state, 'qualification_required')
            self.assertEqual(calls, [])
            self.assertEqual(app.attempts, 0)

    def test_plan_change_cannot_inherit_old_collection_proof(self):
        from radar.channels import apply_publication_qualifications
        plan={'id':'example','fingerprint':'a'*64,'endpoint':'https://example.org/feed','adapter_id':'rss'}
        proof={'example':{'fingerprint':'a'*64,'endpoint':'https://example.org/feed','adapter':'rss'}}
        self.assertTrue(apply_publication_qualifications({'example':plan},proof)['example']['publication_qualified'])
        for changed in ({**plan,'fingerprint':'b'*64},
                        {**plan,'endpoint':'https://example.org/other'},
                        {**plan,'adapter_id':'atom'}):
            with self.subTest(changed=changed):
                self.assertFalse(apply_publication_qualifications(
                    {'example':changed},proof)['example']['publication_qualified'])
        self.assertFalse(apply_publication_qualifications({'example':plan},{})['example']['publication_qualified'])

    def test_discovery_scoped_plan_is_not_granted_by_launch_approval(self):
        from radar.startup import approve_launch_sources
        with tempfile.TemporaryDirectory() as d, Application(Path(d)) as app:
            row = next(row for row in app.reviewed['channels']['entries'] if row['id'] == 'simon')
            original_priority = row['priority']
            row['priority'] = 'discovery'
            try:
                app.select_channels('ai-engineering')
                plan = app.plans['simon']
                self.assertFalse(publication_channel('ai-engineering', plan))
                summary = approve_launch_sources(app, output=lambda _: None)
                self.assertNotIn('simon', app.approved())
                self.assertEqual(summary['unqualified_plans'], 10)
                self.assertEqual(app.attempts, 0)
            finally:
                row['priority'] = original_priority

    def test_review_outcomes_reconcile_every_eligible_exact_plan_without_guessing_missing_results(self):
        import json
        from radar.channels import editorial_channel, policy_state, load_publication_qualifications
        with tempfile.TemporaryDirectory() as d, Application(Path(d)) as app:
            app.select_channels('ai-engineering')
            manifest=json.loads((app.root/'docs/publication-qualifications.json').read_text())
            reconciliation=manifest['reconciliation']
            eligible={p['id']:p for p in app.plans.values()
                      if editorial_channel('ai-engineering',p) and policy_state(p) is None}
            receipts=load_publication_qualifications(app.root)
            missing={row['source']:row for row in reconciliation['unrecorded_outcomes']}

            self.assertEqual(len(eligible),reconciliation['eligible_plan_denominator'])
            self.assertEqual(len(receipts),reconciliation['qualified_count'])
            self.assertEqual(set(receipts)|set(missing),set(eligible))
            self.assertFalse(set(receipts)&set(missing))
            for ident,receipt in receipts.items():
                with self.subTest(qualified_source=ident):
                    self.assertEqual(receipt['endpoint'],eligible[ident]['endpoint'])
                    self.assertEqual(receipt['adapter'],eligible[ident]['adapter_id'])
                    self.assertEqual(receipt['fingerprint'],eligible[ident]['fingerprint'])
                    self.assertEqual(receipt['access_basis'],'public_allowed')
                    self.assertEqual(receipt['reviewed_on'],manifest['checked_on'])
                    self.assertIn('Exact endpoint',receipt['scope'])
                    self.assertTrue(receipt['identity_evidence'])
                    self.assertTrue(receipt['policy_evidence'])
                    self.assertTrue(receipt['sample']['title'])
                    self.assertTrue(receipt['sample']['published_at'])
            for ident,row in missing.items():
                with self.subTest(source=ident):
                    plan=eligible[ident]
                    self.assertEqual(row['endpoint'],plan['endpoint'])
                    self.assertEqual(row['adapter'],plan['adapter_id'])
                    self.assertEqual(row['fingerprint'],plan['fingerprint'])
                    self.assertEqual(row['outcome'],'not_recorded')
                    self.assertIsNone(row['checked_at'])
                    self.assertFalse(plan['publication_qualified'])

    def test_qualification_catalog_rejects_inconsistent_denominators_and_incomplete_receipts(self):
        import copy
        import json
        from radar.channels import load_publication_qualifications
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / 'docs').mkdir()
            source = Path(__file__).resolve().parents[1] / 'docs/publication-qualifications.json'
            path = root / 'docs/publication-qualifications.json'
            original = json.loads(source.read_text())
            path.write_text(json.dumps(original))
            cases = []
            bad_denominator = copy.deepcopy(original)
            bad_denominator['reconciliation']['eligible_plan_denominator'] += 1
            cases.append(bad_denominator)
            missing_evidence = copy.deepcopy(original)
            del missing_evidence['entries'][0]['policy_evidence']
            cases.append(missing_evidence)
            overlapping_outcome = copy.deepcopy(original)
            overlapping_outcome['reconciliation']['unrecorded_outcomes'][0]['source'] = original['entries'][0]['source']
            cases.append(overlapping_outcome)
            for index, data in enumerate(cases):
                with self.subTest(case=index):
                    path.write_text(json.dumps(data))
                    with self.assertRaises(ValueError):
                        load_publication_qualifications(root)
            path.write_text(json.dumps(original))
            self.assertEqual(len(load_publication_qualifications(root)), 29)

    def test_transient_collection_failure_keeps_exact_qualification_and_approval(self):
        from radar.net import Response
        responses=iter((Response(404,{'content-type':'text/plain'},b''), OSError('temporary outage')))
        def transport(*_):
            response=next(responses)
            if isinstance(response,BaseException):
                raise response
            return response
        with tempfile.TemporaryDirectory() as d, Application(
                Path(d), transport=transport) as app:
            app.approve('simon')
            result=app.fetch('simon')
            self.assertEqual(result.state,'failed')
            self.assertEqual(result.error_code,'connection_failure')
            self.assertIn('simon',app.approved())
            self.assertTrue(app.plans['simon']['publication_qualified'])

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
            for stamp, text_length in ((42,100), ('invalid',100), ('2026-12-05T12:00:00',100),
                                       ('2026-12-05T12:00:00+00:00',79)):
                document={'schema_version':1,'checked_on':'2026-12-05','entries':[{
                    'source':'fixture','adapter':'rss','fingerprint':'a'*64,'endpoint':'https://example.org/feed',
                    'substantive_dated_items':1,'sample':{'url':'https://example.org/article',
                        'provided_text_characters':text_length,'published_at':stamp}}]}
                (root/'docs/publication-qualifications.json').write_text(json.dumps(document))
                with self.subTest(date=stamp,text_length=text_length), self.assertRaises(ValueError):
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
