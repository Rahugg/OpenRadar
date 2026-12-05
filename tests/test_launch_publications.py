"""Launch approval and publication accounting; no real network or user data."""
import tempfile
import unittest
from io import StringIO
from pathlib import Path

from radar.app import Application
from radar.articles import _coverage_counts
from radar.channels import editorial_channel, policy_state, publication_channel


class LaunchPublicationTests(unittest.TestCase):
    def test_launch_approves_publications_preserves_disabled_and_skips_github(self):
        from radar.startup import approve_launch_sources
        with tempfile.TemporaryDirectory() as directory, Application(Path(directory)) as app:
            review = app.free_source_review('ai-engineering')
            self.assertTrue(review['channels'])
            disabled = review['channels'][0]['id']
            app.disable(disabled)
            message=StringIO()
            approve_launch_sources(app, output=lambda text: message.write(text))
            self.assertIn('28/29 total (28 new)',message.getvalue())
            expected = {p['id'] for p in review['channels']} - {disabled}
            self.assertEqual(set(app.approved()), expected)
            self.assertTrue(all(editorial_channel('ai-engineering', app.plans[i]) for i in app.approved()))
            approve_launch_sources(app, output=lambda _: None)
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
