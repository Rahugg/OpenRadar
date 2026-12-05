"""Real SQLite/action flow, synthetic Telegram transport, no external services."""
import json
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from radar.app import Application
from radar.delivery import _handle_bot_action, _radar_ref, run_telegram_bot


class BotRadarSelectionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name)
        deny = patch.object(socket.socket, 'connect', side_effect=AssertionError('network forbidden'))
        deny.start()
        self.addCleanup(deny.stop)

    def poll(self, app, actions, first_id=1):
        sent = []
        updates = [{'update_id': first_id + i, 'callback_query': {
            'id': f'cb{first_id+i}', 'from': {'id': 42},
            'message': {'chat': {'id': 42, 'type': 'private'}}, 'data': action,
        }} for i, action in enumerate(actions)]

        def transport(url, payload, timeout=25):
            if url.endswith('/getUpdates'):
                result = updates
            elif url.endswith('/answerCallbackQuery'):
                result = True
            elif url.endswith('/sendMessage'):
                sent.append(payload)
                result = {'message_id': len(sent)}
            else:
                self.fail('unexpected Telegram method')
            return 200, json.dumps({'ok': True, 'result': result}).encode()

        run_telegram_bot(app, token='123456:SYNTHETIC_radar_selection',
                         allowed_chat_id='42', allowed_user_id='42',
                         transport=transport, max_polls=1)
        return sent

    def test_selection_applies_to_next_actions_and_survives_restart(self):
        with Application(self.data) as app:
            app.create('custom', 'My custom radar', ['agents'])
            self.poll(app, ['radar:'+_radar_ref('custom'), 'run_fixtures:ai-engineering'])
            self.assertEqual([row['radar'] for row in app.history()], ['custom'])
        with Application(self.data) as app:
            sent = self.poll(app, ['doctor', 'run_fixtures:ai-engineering'], first_id=10)
            self.assertIn('My custom radar', sent[0]['text'])
            self.assertIn('Планы каналов сбора: 0 в рабочем наборе, 0 допущено, 0 одобрено', sent[0]['text'])
            self.assertEqual([row['radar'] for row in app.history()], ['custom', 'custom'])

    def test_confirmation_from_another_radar_cannot_approve_same_channel(self):
        with Application(self.data) as app:
            app.duplicate('ai-engineering', 'custom')
            _, keyboard = _handle_bot_action(app, 'approve:github-codex', chat_id='42')
            old_confirm = keyboard['inline_keyboard'][0][0]['callback_data']
            _handle_bot_action(app, old_confirm, chat_id='42', selected='custom')
            self.assertEqual(app.approved(), [])
            app.select_channels('ai-engineering')
            self.assertEqual(app.approved(), [])

    def test_new_confirmation_approves_only_selected_radar(self):
        with Application(self.data) as app:
            app.duplicate('ai-engineering', 'custom')
            self.poll(app, ['radar:'+_radar_ref('custom')])
            keyboards = [_handle_bot_action(app, f'sources:{page}', chat_id='42', selected='custom')[1]
                         for page in range(3)]
            review = next(button['callback_data'] for keyboard in keyboards
                          for row in keyboard['inline_keyboard']
                          for button in row if button['text'] == 'Review github-codex')
            _, keyboard = _handle_bot_action(app, review, chat_id='42', selected='custom')
            confirm = keyboard['inline_keyboard'][0][0]['callback_data']
            self.poll(app, [confirm], first_id=10)
            app.select_channels('custom')
            self.assertEqual(app.approved(), ['github-codex'])
            app.select_channels('ai-engineering')
            self.assertEqual(app.approved(), [])

    def test_latest_history_and_show_follow_selected_radar(self):
        from radar.core import Item,render_report
        with Application(self.data) as app:
            app.create('custom', 'My custom radar', ['agents'])
            def saved_news(radar):
                item=Item('synthetic','https://example.org/'+radar,'Synthetic agent release','2026-12-02T00:00:00+00:00')
                with app.con:
                    app.store.save([item],render_report([item],['agent']),transactional=False)
                    ident=app.con.execute('SELECT last_insert_rowid()').fetchone()[0]
                    app.con.execute('INSERT INTO report_runs VALUES (?,?,?)',(ident,radar,'[]'))
                return ident
            custom = saved_news('custom')
            other = saved_news('ai-engineering')
            text, _ = _handle_bot_action(app, 'latest', chat_id='42', selected='custom')
            self.assertIn(f'Report #{custom}\n',text)
            _, keyboard = _handle_bot_action(app, 'history', chat_id='42', selected='custom')
            shows = [button['callback_data'] for row in keyboard['inline_keyboard']
                     for button in row if button['callback_data'].startswith('show:')]
            self.assertEqual(shows, [f'show:{custom}'])
            text, _ = _handle_bot_action(app, f'show:{other}', chat_id='42', selected='custom')
            self.assertEqual(text, 'Report not found.')

    def test_invalid_selection_keeps_current_radar(self):
        with Application(self.data) as app:
            app.create('custom', 'My custom radar', ['agents'])
            self.poll(app, ['radar:'+_radar_ref('custom'), 'radar:expired', 'run_fixtures:ai-engineering'])
            self.assertEqual([row['radar'] for row in app.history()], ['custom'])
