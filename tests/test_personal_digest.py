"""Private digest selection contract: all observations are synthetic, no network."""
import socket
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from radar.app import Application
from radar.articles import _editorial_noise, _select_inputs, render_markdown
from radar.core import Item
from radar.editorial import category

NOW = datetime(2026, 12, 5, 12, tzinfo=timezone.utc).timestamp()


class PersonalDigestTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.app = Application(Path(directory.name), now=lambda: NOW,
                               transport=lambda *a: self.fail('unexpected collection'))
        self.addCleanup(self.app.__exit__, None, None, None)
        guard = patch.object(socket.socket, 'connect', side_effect=AssertionError('no real network'))
        guard.start(); self.addCleanup(guard.stop)
        self.source = 'simon'
        self.app.approve(self.source)

    def save(self, title, text, *, days=0, url='https://example.org/story'):
        plan = self.app.plans[self.source]
        item = Item(plan['record_ids'][0], url, title,
                    datetime.fromtimestamp(NOW - days * 86400 - 60, timezone.utc).isoformat(),
                    description=text, channel_provenance=tuple((self.source, r, False) for r in plan['record_ids']))
        self.app.store.save_items([item])
        return item

    def selected(self, period='primary'):
        return _select_inputs(self.app, 'ai-engineering', period, NOW,
                              self.app.config('ai-engineering'), None)[0]

    def test_digest_lists_channels_failed_in_this_collection_pass(self):
        from radar.articles import _unavailable_channel_note
        note=_unavailable_channel_note({'outcomes':[
            {'source':'feed-a','channels':['feed-a'],'state':'failed','error_code':'tls_failure'},
            {'source':'feed-b','channels':['feed-b'],'state':'cached'},
        ]},'ru')
        self.assertIn('feed-a [tls_failure]',note)
        self.assertIn('в этой проверке',note)
        self.assertNotIn('feed-b',note)

    def test_backend_reliability_article_without_ai_brand_is_selected(self):
        item = self.save('Keeping requests reliable during an outage',
                         'This technical walkthrough explains timeout budgets, exponential backoff and retry jitter. '
                         'It compares failure modes and shows why independent retries can overload a service.')
        self.assertEqual([i.identity for i in self.selected()], [item.identity])

    def test_new_method_comparison_is_selected_and_categorized_as_practice(self):
        item = self.save('Loop engineering: two ways to check progress',
                         'We compare iterative feedback loops with a fixed plan for language model tasks. '
                         'The method checks intermediate outputs and discusses when extra iterations stop helping.')
        self.assertIn(item.identity, [i.identity for i in self.selected()])
        self.assertEqual(category([item]), 'practice')

    def test_substantive_versioned_model_tool_update_survives_release_prefix(self):
        item = self.save('Acme Harness 2.0',
                         'Release: this AI agent harness now supports persistent context between coding sessions. '
                         'The new checkpoint mechanism lets users resume interrupted work and inspect tool results.')
        self.assertIsNone(_editorial_noise(item, set()))
        self.assertIn(item.identity, [i.identity for i in self.selected()])

    def test_cosmetic_ai_release_with_marketing_verbs_is_still_noise(self):
        item = Item('fixture', 'https://example.org/cosmetic', 'Claude Code 2.0.1',
                    description='Release: this AI agent update adds a new icon and improves the spelling of labels in the settings menu.')
        self.assertEqual(_editorial_noise(item, set()), 'routine_release')
        from dataclasses import replace
        logo = replace(item, description=item.description.replace('icon', 'logo'))
        self.assertEqual(_editorial_noise(logo, set()), 'routine_release')

    def test_concrete_capability_without_adds_or_supports_is_preserved(self):
        item = self.save('Codex CLI 2.0',
                         'Release: the command line client now streams logs continuously and authenticates requests '
                         'using short lived credentials without storing persistent passwords.')
        self.assertIsNone(_editorial_noise(item, set()))
        self.assertIn(item.identity, [i.identity for i in self.selected()])

    def test_routine_fix_and_bare_version_are_still_excluded(self):
        for title, text in [('Acme 2.0', 'Release: updated an icon and fixed a spelling error.'),
                            ('v2.0.0', 'A release notification without meaningful source details.')]:
            self.assertIsNotNone(_editorial_noise(Item('fixture', 'https://example.org/fix', title, description=text), set()))

    def test_rex_style_launch_in_week_keeps_original_date_and_link(self):
        url = 'https://www.superlogical.com/updates/rex-available-to-everyone'
        item = self.save('Rex is now available to everyone',
                         'A new terminal supports persistent remote sessions for coding agents. '
                         'Developers can manage agent workflows across devices and inspect command results.', days=2, url=url)
        self.assertIn(item.identity, [i.identity for i in self.selected('weekly')])
        self.assertNotIn(item.identity, [i.identity for i in self.selected()])
        article = self.app.digest('ai-engineering', 'weekly', language='en')['article']
        self.assertGreater(article['material_count'], 0)
        self.assertIn(url, render_markdown(article))
        self.assertEqual(self.app.attempts, 0)

    def test_methods_and_tools_precede_research_in_readable_edition(self):
        self.save('A new model architecture benchmark',
                  'This research measures a language model on a benchmark and explains the training architecture.', url='https://example.org/research')
        self.save('How to use prompting effectively',
                  'This practical method compares prompt formats for a model and shows the conditions under which each works.', url='https://example.org/method')
        article = self.app.digest('ai-engineering', 'primary', language='en')['article']
        self.assertEqual(article['sections'][0]['category'], 'practice')
        text = render_markdown(article)
        self.assertLess(text.index('AI methods and engineering practice'), text.index('Research and new capabilities'))
        self.assertEqual(text.count('Fetched with relevant in-window material:'), 1)
        self.assertNotIn('Freshly checked:', text)
        self.assertLess(text.index('https://example.org/method'), text.index('Channel plans in this job:'))

    def test_previous_editorial_profile_cannot_reuse_new_style_cache(self):
        import sqlite3
        from contextlib import closing
        from radar import editions
        from radar.newspaper import EditorialFailure
        with closing(sqlite3.connect(':memory:')) as con:
            with patch.object(editions, 'PROFILE', 'durable-edition-11-publication-contract'):
                editions.freeze(con, 'old-style', radar='fixture', period='primary', language='ru',
                                items=[], now=lambda: 1000)
            before = list(con.iterdump())
            with self.assertRaisesRegex(EditorialFailure, 'edition_model_profile_mismatch'):
                editions.analyze(con, 'old-style', model='fixture', language='ru', period='primary',
                                 run=None, now=lambda: 1000)
            self.assertEqual(list(con.iterdump()), before)

    def test_old_reading_never_reappears_as_current_news(self):
        self.save('Safe database migrations', 'Backfill data in batches, compare read results and switch traffic gradually. '
                  'The procedure keeps writes available during schema changes.', days=30)
        self.assertEqual(self.selected('weekly'), [])

    def test_corporate_promotion_and_unrelated_content_stay_out(self):
        self.save('Our strategic partnership', 'We announce a strategic partnership and celebrate our new corporate offices.')
        self.assertEqual(self.selected(), [])

    def test_collection_counts_and_digest_agree_on_backend_relevance(self):
        item = self.save('Safe database migrations',
                         'Backfill data in batches, compare read results and switch traffic gradually. '
                         'This migration keeps production writes available during schema changes.')
        with patch('radar.app.collect_selected', return_value=([item], [{
                'source': self.source, 'state': 'cached', 'channels': [self.source],
                'attempts': 0, 'scheduled': True, 'parsed': True}])):
            collected = self.app.collect_for_digest('ai-engineering')
        self.assertEqual(collected['eligible_materials'], 1)
        self.assertEqual(collected['no_new_publications'], 0)
