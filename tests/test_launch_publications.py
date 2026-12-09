"""Launch approval and publication accounting; no real network or user data."""
import tempfile
import unittest
from io import StringIO
from pathlib import Path

from radar.app import Application
from radar.articles import _coverage_counts
from radar.channels import (editorial_channel, policy_state, publication_channel,
                            bundled_registry, resolve_channels, reconcile_plan_manifest_registry)


class LaunchPublicationTests(unittest.TestCase):
    def test_resolved_plan_catalog_reconciles_manifest_and_registry(self):
        from pathlib import Path
        root = Path(__file__).resolve().parents[1]
        bundle, blocks, policies = bundled_registry(root)
        plans = resolve_channels(bundle, bundle, blocks, record_policies=policies)
        result = reconcile_plan_manifest_registry(bundle, plans)

        self.assertEqual(result['duplicate_manifest_ids'], [])
        self.assertEqual(result['missing_manifest_ids'], [])
        self.assertEqual(result['unregistered_associations'], [])
        self.assertEqual(result['unassociated_plan_ids'], [])
        self.assertEqual(result['manifest_count'], 128)
        self.assertEqual(result['resolved_count'], 135)

    def test_plan_catalog_reconciliation_reports_manifest_and_registry_gaps(self):
        bundle = {
            'channels': {'entries': [{'id': 'declared'}]},
            'people': {'entries': []}, 'sources': {'entries': []},
            'projects': {'entries': []}, 'discovery': {'entries': []},
        }
        plans = {'unassociated': {'record_ids': []},
                 'unknown-record': {'record_ids': ['sources:missing']}}
        result = reconcile_plan_manifest_registry(bundle, plans)

        self.assertEqual(result['missing_manifest_ids'], ['declared'])
        self.assertEqual(result['unregistered_associations'], ['unknown-record:sources:missing'])
        self.assertEqual(result['unassociated_plan_ids'], ['unassociated'])

    def test_launch_approves_publications_preserves_disabled_and_skips_github(self):
        from radar.startup import approve_launch_sources
        with tempfile.TemporaryDirectory() as directory, Application(Path(directory)) as app:
            review = app.free_source_review('ai-engineering')
            self.assertTrue(review['channels'])
            disabled = review['channels'][0]['id']
            app.disable(disabled)
            message=StringIO()
            first = approve_launch_sources(app, output=lambda text: message.write(text))
            self.assertIn('28/29 total (28 new)',message.getvalue())
            self.assertEqual(first['eligible_candidates'], 39)
            self.assertEqual(first['qualified_exact_plans'], 29)
            self.assertEqual(first['newly_approved'], 28)
            self.assertEqual(first['retained_approvals'], 0)
            self.assertEqual(first['manual_exclusions'], 1)
            self.assertGreater(first['excluded_plans'], first['manual_exclusions'])
            self.assertEqual(first['unqualified_plans'], 10)
            self.assertEqual(first['unapproved_plans'], 1)
            self.assertIn('excluded plans', message.getvalue())
            self.assertIn('policy blocks', message.getvalue())
            expected = {p['id'] for p in review['channels']} - {disabled}
            self.assertEqual(set(app.approved()), expected)
            self.assertTrue(all(editorial_channel('ai-engineering', app.plans[i]) for i in app.approved()))
            second = approve_launch_sources(app, output=lambda _: None)
            self.assertEqual(second['newly_approved'], 0)
            self.assertEqual(second['retained_approvals'], 28)
            self.assertEqual(set(app.approved()), expected)
            self.assertEqual(app.con.execute('SELECT count(*) FROM attempts').fetchone()[0], 0)

    def test_github_is_absent_from_publication_totals(self):
        with tempfile.TemporaryDirectory() as directory, Application(Path(directory)) as app:
            app.approve('github-codex')
            expected = sum(publication_channel('ai-engineering', p) for p in app.plans.values())
            self.assertEqual(app.preset_review('ai-engineering')['channel_count'], expected)
            self.assertEqual(app.preset_coverage('ai-engineering')['registered_collection_channels'], expected)
            self.assertTrue(all(editorial_channel('ai-engineering', p) for p in app.preset_review('ai-engineering')['eligible_channels']))
            counts = _coverage_counts(app, 'ai-engineering', None)
            self.assertEqual(counts['registered'], expected)
            self.assertEqual(counts['publication_candidates'], 15)
            self.assertEqual(counts['approved'], 0)
            result = app.collect_for_digest('ai-engineering')
            self.assertEqual(result['registered_channels'], expected)
            self.assertEqual(result['request_count'], 0)

    def test_launch_group_approval_skips_health_blocked_plan(self):
        from radar.startup import approve_launch_sources
        with tempfile.TemporaryDirectory() as directory, Application(Path(directory)) as app:
            plan = app.free_source_review('ai-engineering')['channels'][0]
            app._state(plan['endpoint'], 'restricted', True, 'robots_denied')
            summary = approve_launch_sources(app, output=lambda _: None)
            self.assertEqual(summary['health_blocks'], 1)
            self.assertEqual(summary['newly_approved'], 28)
            self.assertEqual(summary['unapproved_plans'], 1)
            self.assertNotIn(plan['id'], app.approved())
