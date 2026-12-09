"""Reader-facing Telegram routes operate on saved issues without collecting."""
import tempfile
import unittest
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from radar.app import Application
from radar.articles import _save_article, initialize
from radar.delivery import _handle_bot_action, run_telegram_bot


class TelegramNewspaperTests(unittest.TestCase):
    def test_today_and_weekly_commands_start_the_matching_durable_period(self):
        class Collection:
            def __init__(self):
                self.busy = False
                self.calls = []

            def drain(self):
                return []

            def tick(self):
                return False

            def request_digest(self, radar, period, **kwargs):
                self.calls.append((radar, period))
                self.busy = True
                return True

        for command, period in (('/today', 'primary'), ('/weekly', 'weekly')):
            with self.subTest(command=command), tempfile.TemporaryDirectory() as tmp:
                worker = Collection()
                update = {'update_id': 1, 'message': {
                    'text': command, 'from': {'id': 42},
                    'chat': {'id': 42, 'type': 'private'},
                }}

                def telegram(url, payload, timeout=25):
                    method = url.rsplit('/', 1)[-1]
                    result = [update] if method == 'getUpdates' else {'message_id': 1}
                    return 200, json.dumps({'ok': True, 'result': result}).encode()

                with Application(Path(tmp) / 'data') as app:
                    run_telegram_bot(app, token='123456:SYNTHETIC_period_bot',
                                     allowed_chat_id='42', allowed_user_id='42',
                                     transport=telegram, max_polls=1, collection=worker)
                self.assertEqual(worker.calls, [('ai-engineering', period)])

    def test_documented_command_names_resolve_to_the_documented_routes(self):
        commands = ['/start', '/today', '/weekly', '/history', '/latest',
                    '/settings', '/sources', '/status', '/doctor', '/demo']
        expected = ['menu', 'digest:day', 'digest:week', 'history', 'latest',
                    'settings', 'sources:0', 'doctor', 'doctor',
                    'run_fixtures:ai-engineering']
        updates = [{'update_id': index, 'message': {
            'text': command, 'from': {'id': 42},
            'chat': {'id': 42, 'type': 'private'},
        }} for index, command in enumerate(commands, 1)]
        received = []

        def telegram(url, payload, timeout=25):
            method = url.rsplit('/', 1)[-1]
            result = updates if method == 'getUpdates' else {'message_id': 1}
            return 200, json.dumps({'ok': True, 'result': result}).encode()

        with tempfile.TemporaryDirectory() as tmp:
            with Application(Path(tmp) / 'data') as app:
                def handle(_app, action, **kwargs):
                    received.append(action)
                    return 'handled', None

                with patch('radar.delivery._handle_bot_action', side_effect=handle):
                    run_telegram_bot(app, token='123456:SYNTHETIC_command_map',
                                     allowed_chat_id='42', allowed_user_id='42',
                                     transport=telegram, max_polls=1)
        self.assertEqual(received, expected)

    def test_latest_reads_saved_issue_without_starting_collection(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp) / 'data'
            source_transport = lambda *args, **kwargs: self.fail('reader route made a source request')
            with Application(data, now=lambda: 1796212800, transport=source_transport) as app:
                initialize(app.con)
                article = {
                    'radar': 'ai-engineering', 'period': 'primary', 'language': 'en',
                    'generated_at': datetime.fromtimestamp(1796212800, timezone.utc).isoformat(),
                    'fixture': False, 'material_count': 1,
                    'markdown': '# A grounded synthetic report\n\n[Original](<https://example.org/story>)\n',
                }
                saved = _save_article(app.con, article, 'offline-issue-fixture')

                with patch.object(app, 'run', side_effect=AssertionError('latest started collection')):
                    text, _ = _handle_bot_action(app, 'latest', chat_id='42')

                self.assertIn(f"Report #{saved['report_id']}", text)
                self.assertIn('A grounded synthetic report', text)
                self.assertIn('https://example.org/story', text)
                self.assertEqual(app.con.execute('SELECT count(*) FROM reports').fetchone()[0], 1)

    def test_empty_latest_explains_state_without_creating_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            with Application(Path(tmp) / 'data', transport=lambda *a, **k: self.fail(
                    'empty latest route made a source request')) as app:
                with patch.object(app, 'run', side_effect=AssertionError('latest started collection')):
                    text, _ = _handle_bot_action(app, 'latest', chat_id='42')
                self.assertIn('No saved news report', text)
                self.assertEqual(app.con.execute('SELECT count(*) FROM reports').fetchone()[0], 0)

    def test_latest_delivers_saved_digest_with_rich_article_transport(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp) / 'data'
            methods = []
            update = {'update_id': 1, 'message': {
                'text': '/latest', 'from': {'id': 42},
                'chat': {'id': 42, 'type': 'private'},
            }}

            def telegram(url, payload, timeout=25):
                method = url.rsplit('/', 1)[-1]
                methods.append(method)
                if method == 'getUpdates':
                    result = [update]
                else:
                    result = {'message_id': 1}
                return 200, json.dumps({'ok': True, 'result': result}).encode()

            with Application(data, transport=lambda *a, **k: self.fail(
                    'latest started collection')) as app:
                saved = app.digest('ai-engineering', 'primary', language='en')
                row = app.con.execute('SELECT article FROM digest_articles WHERE report=?',
                                      (saved['report_id'],)).fetchone()
                article = json.loads(row[0])
                article['fixture'] = False
                article['material_count'] = 1
                article['sections'] = [{
                    'title': 'A synthetic story', 'paragraphs': ['A grounded update.'],
                    'sources': [{'kind': 'article', 'label': 'Original',
                                 'url': 'https://example.org/story'}],
                }]
                app.con.execute('UPDATE digest_articles SET article=? WHERE report=?',
                                (json.dumps(article), saved['report_id']))
                app.con.commit()
                run_telegram_bot(app, token='123456:SYNTHETIC_latest_bot',
                                 allowed_chat_id='42', allowed_user_id='42',
                                 transport=telegram, max_polls=1)

            self.assertIn('sendRichMessage', methods)
            self.assertNotIn('sendMessage', methods)

    def test_weekly_issue_keeps_timeline_events_sources_and_origin_warning(self):
        from radar.articles import render_html, render_markdown
        from radar.digest_demo import example

        article = example()
        article.update(fixture=True, hours=168, period='weekly', introduction=(
            'On Monday, the report described an initial result. On Friday, a later '
            'measurement contradicted that figure. The available seven-day evidence '
            'does not establish a broader trend.'
        ))
        article['sections'] = [
            {
                'title': 'A result changed during the week',
                'paragraphs': [
                    'On Monday, the team reported 12 test cases.',
                    'On Friday, its follow-up corrected the count to 10 test cases.',
                ],
                'sources': [
                    {'url': 'https://example.org/origin', 'label': 'Original report'},
                    {'url': 'https://example.org/reprint', 'label': 'Reprinted statement'},
                ],
                'story_id': 'story-a',
                'independence': 'shared_text_not_independent_confirmation',
            },
            {
                'title': 'A separate release',
                'paragraphs': ['A different project shipped a storage change.'],
                'sources': [{'url': 'https://example.org/separate', 'label': 'Release note'}],
                'story_id': 'story-b',
                'independence': 'not_established',
            },
        ]

        markdown = render_markdown(article)
        rich = render_html(article)
        self.assertLess(markdown.index('On Monday'), markdown.index('On Friday'))
        self.assertIn('does not establish a broader trend', markdown)
        self.assertLess(markdown.index('A result changed during the week'),
                        markdown.index('A separate release'))
        self.assertIn('https://example.org/origin', markdown)
        self.assertIn('https://example.org/reprint', markdown)
        self.assertIn('https://example.org/separate', markdown)
        self.assertIn('не считаются независимыми подтверждениями', markdown)
        self.assertIn('href="https://example.org/origin"', rich)

    def test_weekly_editorial_result_flows_into_reader_facing_article(self):
        import sqlite3
        from radar import editions
        from radar.articles import _build_article
        from radar.core import Item

        stamp = datetime(2026, 12, 7, 12, tzinfo=timezone.utc).timestamp()
        items = [
            Item('fixture', 'https://example.org/origin', 'Initial report',
                 '2026-12-01T10:00:00+00:00',
                 description='On Monday, the team reported 12 tests.',
                 channel_provenance=(('fixture', 'record', True),)),
            Item('fixture', 'https://example.org/reprint', 'Reprinted statement',
                 '2026-12-02T10:00:00+00:00',
                 description='The reprint repeated the Monday report: 12 tests. https://example.org/origin',
                 channel_provenance=(('fixture', 'record', True),)),
            Item('fixture', 'https://example.org/followup', 'Follow-up report',
                 '2026-12-05T10:00:00+00:00',
                 description='On Friday, the follow-up corrected the count to 10 tests. https://example.org/origin. No evidence establishes a trend.',
                 channel_provenance=(('fixture', 'record', True),)),
            Item('fixture', 'https://example.org/separate', 'Separate project release',
                 '2026-12-03T10:00:00+00:00',
                 description='A separate project released a storage change.',
                 channel_provenance=(('fixture', 'record', True),)),
        ]
        con = sqlite3.connect(':memory:')
        try:
            editions.freeze(con, 'weekly', radar='fixture', period='weekly',
                            language='en', items=items, now=lambda: stamp)
            prompts = []

            def run(prompt, schema, timeout):
                prompts.append(prompt)
                data = json.loads(prompt.split('\n', 1)[1])
                evidence = data['evidence']
                ordered = sorted(evidence.values(), key=lambda item: item['published_at'])
                text = re.sub(r'https?://\S+', '', ' '.join(
                    item['text'] for item in ordered)).strip()
                paragraph = {
                    'text': text, 'kind': 'claim',
                    'evidence_ids': list(evidence),
                }
                return json.dumps({'category': 'research', 'paragraphs': [paragraph], 'claims': [paragraph],
                                   'limitations': [], 'unknowns': []})

            report = editions.analyze(
                con, 'weekly', model='fixture@digest', period='weekly', language='en',
                run=run, now=lambda: stamp,
            )
        finally:
            con.close()

        self.assertTrue(report['complete'])
        self.assertEqual(len(report['sections']), 2)
        self.assertTrue(report['sections'][0]['common_origin'])
        self.assertEqual(report['sections'][0]['independence'],
                         'shared_text_not_independent_confirmation')
        # Saved issue payloads pass through JSON before History/article rendering.
        saved_sections = json.loads(json.dumps(report['sections']))
        self.assertEqual(saved_sections[0]['source_relations'], report['sections'][0]['source_relations'])
        self.assertEqual({source['url'] for source in saved_sections[0]['sources']},
                         {'https://example.org/origin', 'https://example.org/reprint',
                          'https://example.org/followup'})
        self.assertIn('https://example.org/origin',
                      next(source for source in saved_sections[0]['sources']
                           if source['url'] == 'https://example.org/reprint')['references'])
        self.assertTrue(any('Weekly: explain chronology' in prompt for prompt in prompts))
        self.assertTrue(any('For weekly reports describe evolution and trends' in prompt
                            for prompt in prompts))

        counts = {
            'registered': 1, 'preset_records': {}, 'preset_record_total': 0,
            'awaiting_publication_approval': 0, 'approved_relevant_channels': 1,
            'collection_request_attempts_for_job': 0, 'failed': 0, 'deferred': 0,
            'cached': 0, 'updated_channels': 0, 'no_new_publications': 0,
            'current_channels': None,
        }
        article = _build_article(
            'fixture', 'weekly', 'en', stamp, items, saved_sections, {}, ['local'], [],
            report, {'name': 'Fixture', 'timezone': 'UTC'}, {
                'truncated': False, 'editorial_noise': 0, 'exclusions': [],
                'outside_selection': 0,
            }, counts, None, 'fixture-model', 'fixture-digest', 'weekly', stamp,
        )
        markdown = article['markdown']
        self.assertLess(markdown.index('On Monday'), markdown.index('On Friday'))
        self.assertIn('No evidence establishes a trend', markdown)
        self.assertIn('not independent confirmations', markdown)
        self.assertIn('https://example.org/origin', markdown)
        self.assertIn('https://example.org/reprint', markdown)
        self.assertIn('https://example.org/separate', markdown)
        self.assertEqual(markdown.count('## 2. A separate project released a storage change.'), 1)


if __name__ == '__main__':
    unittest.main()
