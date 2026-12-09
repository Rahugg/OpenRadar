import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from radar.app import Application
from radar.delivery import run_telegram_bot, _source_ref, _handle_bot_action, TelegramError
from radar.bot_setup import pair, load_pairing, interactive_pair
from radar.governor import RunLock
from unittest.mock import ANY, patch
import os


class TelegramBotTests(unittest.TestCase):
    def sandbox(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        d = Path(temp.name) / 'data'
        d.mkdir(mode=0o700)
        return d

    def test_allowlist_rejects_unauthorized_users_and_chats(self):
        data = self.sandbox()
        token = '123456:ABC_canary_bot_token'
        sent = []

        updates = [
            {'update_id': 1, 'message': {'from': {'id': 99999}, 'chat': {'id': 488914123}, 'text': '/start'}},
            {'update_id': 2, 'message': {'from': {'id': 488914123}, 'chat': {'id': 99999}, 'text': '/start'}},
            {'update_id': 3, 'callback_query': {'id': 'cb1', 'from': {'id': 99999}, 'message': {'chat': {'id': 488914123}}, 'data': 'approve:simon'}},
        ]

        def mock_tg(url, payload, timeout=25.0):
            if url.endswith('/getUpdates'):
                return 200, json.dumps({'ok': True, 'result': updates}).encode()
            sent.append((url, payload))
            return 200, json.dumps({'ok': True, 'result': {'message_id': 1}}).encode()

        with Application(data) as app:
            res = run_telegram_bot(app, token=token, allowed_chat_id='488914123', allowed_user_id='488914123', transport=mock_tg, max_polls=1)
            self.assertEqual(res['processed'], 0)
            self.assertEqual(sent, [])
            self.assertEqual(app.approved(), [])
            self.assertEqual(app.con.execute('SELECT COUNT(*) FROM telegram_inbox').fetchone()[0],0)

    def test_bot_menu_fixtures_sources_approve_history_doctor(self):
        data = self.sandbox()
        token = '123456:ABC_canary_bot_token'
        sent = []

        poll_batches = [
            [
                {'update_id': 10, 'message': {'from': {'id': 488914123}, 'chat': {'id': 488914123}, 'text': '/start'}},
                {'update_id': 11, 'callback_query': {'id': 'cb1', 'from': {'id': 488914123}, 'message': {'chat': {'id': 488914123}}, 'data': 'run_fixtures:ai-engineering'}},
                {'update_id': 12, 'callback_query': {'id': 'cb2', 'from': {'id': 488914123}, 'message': {'chat': {'id': 488914123}}, 'data': 'sources:0'}},
                {'update_id': 13, 'callback_query': {'id': 'cb3', 'from': {'id': 488914123}, 'message': {'chat': {'id': 488914123}}, 'data': 'approve:simon'}},
                {'update_id': 14, 'callback_query': {'id': 'cb4', 'from': {'id': 488914123}, 'message': {'chat': {'id': 488914123}}, 'data': 'history'}},
                {'update_id': 15, 'callback_query': {'id': 'cb5', 'from': {'id': 488914123}, 'message': {'chat': {'id': 488914123}}, 'data': 'show:1'}},
                {'update_id': 16, 'callback_query': {'id': 'cb6', 'from': {'id': 488914123}, 'message': {'chat': {'id': 488914123}}, 'data': 'doctor'}},
            ]
        ]

        def mock_tg(url, payload, timeout=25.0):
            if url.endswith('/getUpdates'):
                batch = poll_batches.pop(0) if poll_batches else []
                return 200, json.dumps({'ok': True, 'result': batch}).encode()
            if url.endswith('/answerCallbackQuery'):
                return 200, json.dumps({'ok': True, 'result': True}).encode()
            if url.endswith('/sendMessage'):
                sent.append(payload)
                return 200, json.dumps({'ok': True, 'result': {'message_id': len(sent)}}).encode()
            raise AssertionError(url)

        with Application(data) as app:
            # The legacy approve button only opens review. A fingerprint-bound confirmation is required.
            poll_batches[0].append({'update_id': 17, 'callback_query': {'id': 'cb7', 'from': {'id': 488914123}, 'message': {'chat': {'id': 488914123}}, 'data': 'confirm:'+_source_ref('simon',app.plans['simon'])}})
            res = run_telegram_bot(app, token=token, allowed_chat_id='488914123', allowed_user_id='488914123', transport=mock_tg, max_polls=1)
            self.assertEqual(res['processed'], 8)
            self.assertEqual(res['offset'], 18)
            self.assertIn('simon', app.approved())
            self.assertIn('inline_keyboard', sent[0]['reply_markup'])
            self.assertTrue(any('SYNTHETIC FIXTURES' in m['text'] for m in sent))
            self.assertTrue(any('Approved simon.' in m['text'] for m in sent))
            self.assertTrue(any('Состояние OpenRadar' in m['text'] for m in sent))

    def test_digest_button_reports_when_worker_declines_request(self):
        data=self.sandbox();sent=[]
        class DecliningCollection:
            def __init__(self,app):
                self.app=app;self.busy=False;self.delivery_chat=None
            def drain(self):return []
            def tick(self):return False
            def request_digest(self,*args,**kwargs):return False
        def wire(url,payload,timeout=25):
            method=url.rsplit('/',1)[-1]
            if method=='getUpdates':
                result=[{'update_id':1,'callback_query':{'id':'cb1','from':{'id':488914123},
                    'message':{'chat':{'id':488914123,'type':'private'}},'data':'digest:day'}}]
            elif method=='answerCallbackQuery':result=True
            else:sent.append(payload);result={'message_id':1}
            return 200,json.dumps({'ok':True,'result':result}).encode()
        with Application(data) as app:
            worker=DecliningCollection(app)
            run_telegram_bot(app,token='123456:SYNTHETIC_digest_button',allowed_chat_id='488914123',
                allowed_user_id='488914123',transport=wire,max_polls=1,collection=worker)
        self.assertEqual(len(sent),1)
        self.assertIn('не запущен',sent[0]['text'].lower())

    def test_pairing_challenge_and_private_files(self):
        data = self.sandbox(); token = '123456:SYNTHETIC_pairing_token'; calls = []
        def transport(url, payload, timeout=25):
            method = url.rsplit('/',1)[-1]; calls.append(method)
            if method == 'getMe': result = {'id':123456,'is_bot':True,'username':'example_test_bot'}
            elif method == 'getUpdates': result = [
                {'update_id':1,'message':{'text':'/start known','from':{'id':2},'chat':{'id':-2,'type':'group'}}},
                {'update_id':2,'message':{'text':'/start wrong','from':{'id':3},'chat':{'id':3,'type':'private'}}},
                {'update_id':3,'message':{'text':'/start known','from':{'id':4},'chat':{'id':4,'type':'private'}}},
            ]
            else: result = {'message_id':1}
            return 200,json.dumps({'ok':True,'result':result}).encode()
        result=pair(data,token,transport=transport,output=lambda _:None,confirm=lambda ident:ident=='4',code='known')
        self.assertEqual(load_pairing(data),result)
        self.assertEqual(result['user_id'],'4')
        self.assertNotIn(token,(data/'telegram-pairing.json').read_text())
        self.assertEqual((data/'telegram.token').stat().st_mode & 0o777,0o600)
        self.assertEqual(calls,['getMe','getUpdates','sendMessage'])

    def test_pairing_cancel_does_not_save_token_and_can_be_retried(self):
        data = self.sandbox(); token = '123456:SYNTHETIC_cancelled_pairing'
        updates = [{'update_id': 1, 'message': {
            'text': '/start known', 'from': {'id': 42},
            'chat': {'id': 42, 'type': 'private'},
        }}]

        def transport(url, payload, timeout=25):
            method = url.rsplit('/', 1)[-1]
            if method == 'getMe':
                result = {'id': 123456, 'is_bot': True, 'username': 'example_test_bot'}
            elif method == 'getUpdates':
                result = updates
            else:
                result = {'message_id': 1}
            return 200, json.dumps({'ok': True, 'result': result}).encode()

        with self.assertRaisesRegex(ValueError, 'pairing cancelled'):
            pair(data, token, transport=transport, output=lambda _: None,
                 confirm=lambda _: False, code='known')
        self.assertFalse((data / 'telegram.token').exists())
        self.assertFalse((data / 'telegram-pairing.json').exists())

        paired = pair(data, token, transport=transport, output=lambda _: None,
                      confirm=lambda _: True, code='known')
        self.assertEqual(load_pairing(data), paired)
        self.assertEqual((data / 'telegram.token').stat().st_mode & 0o777, 0o600)

    def test_pairing_write_failure_removes_partial_token(self):
        data = self.sandbox(); token = '123456:SYNTHETIC_pairing_write_failure'
        updates = [{'update_id': 1, 'message': {
            'text': '/start known', 'from': {'id': 42},
            'chat': {'id': 42, 'type': 'private'},
        }}]

        def transport(url, payload, timeout=25):
            method = url.rsplit('/', 1)[-1]
            if method == 'getMe':
                result = {'id': 123456, 'is_bot': True, 'username': 'example_test_bot'}
            elif method == 'getUpdates':
                result = updates
            else:
                result = {'message_id': 1}
            return 200, json.dumps({'ok': True, 'result': result}).encode()

        from radar import bot_setup
        original_write = bot_setup._private_write

        def fail_pairing_write(path, value):
            if Path(path).name == 'telegram-pairing.json':
                raise OSError('synthetic filesystem failure')
            original_write(path, value)

        with patch('radar.bot_setup._private_write', side_effect=fail_pairing_write):
            with self.assertRaisesRegex(OSError, 'synthetic filesystem failure'):
                pair(data, token, transport=transport, output=lambda _: None,
                     confirm=lambda _: True, code='known')
        self.assertFalse((data / 'telegram.token').exists())
        self.assertFalse((data / 'telegram-pairing.json').exists())

    def test_pairing_network_failure_saves_nothing_and_can_be_retried(self):
        data = self.sandbox(); token = '123456:SYNTHETIC_pairing_network_failure'
        fail_identity = [True]

        def transport(url, payload, timeout=25):
            method = url.rsplit('/', 1)[-1]
            if method == 'getMe' and fail_identity[0]:
                return 503, b'{"ok":false,"error_code":503}'
            if method == 'getMe':
                result = {'id': 123456, 'is_bot': True, 'username': 'example_test_bot'}
            elif method == 'getUpdates':
                result = [{'update_id': 1, 'message': {
                    'text': '/start known', 'from': {'id': 42},
                    'chat': {'id': 42, 'type': 'private'},
                }}]
            else:
                result = {'message_id': 1}
            return 200, json.dumps({'ok': True, 'result': result}).encode()

        with self.assertRaises(TelegramError):
            pair(data, token, transport=transport, output=lambda _: None, code='known')
        self.assertFalse((data / 'telegram.token').exists())
        self.assertFalse((data / 'telegram-pairing.json').exists())

        fail_identity[0] = False
        paired = pair(data, token, transport=transport, output=lambda _: None,
                      confirm=lambda _: True, code='known')
        self.assertEqual(load_pairing(data), paired)

    def test_interactive_pairing_uses_hidden_token_prompt(self):
        data = self.sandbox(); token = '123456:SYNTHETIC_hidden_prompt_token'
        paired = {'chat_id': '42', 'user_id': '42', 'bot_id': '123456'}
        output = io.StringIO()
        with patch('sys.stdin.isatty', return_value=True), \
             patch('builtins.input', return_value='y'), \
             patch('radar.bot_setup.getpass.getpass', return_value=token) as hidden_input, \
             patch('radar.bot_setup.pair', return_value=paired) as pairing, \
             contextlib.redirect_stdout(output):
            self.assertEqual(interactive_pair(data), paired)
        hidden_input.assert_called_once()
        pairing.assert_called_once_with(data, token, confirm=ANY)
        self.assertNotIn(token, output.getvalue())

    def test_interactive_pairing_decline_never_prompts_for_or_saves_token(self):
        data = self.sandbox()
        with patch('sys.stdin.isatty', return_value=True), \
             patch('builtins.input', return_value='n'), \
             patch('radar.bot_setup.getpass.getpass') as hidden_input, \
             patch('radar.bot_setup.pair') as pairing:
            with self.assertRaisesRegex(ValueError, 'pairing cancelled'):
                interactive_pair(data)
        hidden_input.assert_not_called()
        pairing.assert_not_called()
        self.assertFalse((data / 'telegram.token').exists())
        self.assertFalse((data / 'telegram-pairing.json').exists())

    def test_approval_requires_current_fingerprint_confirmation(self):
        with Application(self.sandbox()) as app:
            text, keyboard = _handle_bot_action(app,'approve:simon',chat_id='1')
            self.assertIn(app.plans['simon']['endpoint'],text)
            self.assertFalse(app.approved())
            _handle_bot_action(app,'confirm:stale',chat_id='1')
            self.assertFalse(app.approved())
            action=keyboard['inline_keyboard'][0][0]['callback_data']
            _handle_bot_action(app,action,chat_id='1')
            self.assertEqual(app.approved(),['simon'])

    def test_approve_all_command_opens_review_without_activating_sources(self):
        data = self.sandbox()
        sent = []
        updates = [{'update_id': 1, 'message': {
            'text': '/approve_all', 'from': {'id': 42},
            'chat': {'id': 42, 'type': 'private'},
        }}]

        def transport(url, payload, timeout=25):
            if url.endswith('/getUpdates'):
                result = updates
            elif url.endswith('/sendMessage'):
                sent.append(payload)
                result = {'message_id': 1}
            else:
                result = True
            return 200, json.dumps({'ok': True, 'result': result}).encode()

        with Application(data, transport=lambda *a: self.fail('preview must not collect')) as app:
            run_telegram_bot(app, token='123456:ABC_canary_bot_token',
                             allowed_chat_id='42', allowed_user_id='42',
                             transport=transport, max_polls=1)
            self.assertEqual(len(sent), 1)
            self.assertIn('eligible now', sent[0]['text'])
            self.assertFalse(app.approved())
            self.assertTrue(sent[0]['reply_markup']['inline_keyboard'][0][0]['callback_data']
                            .startswith('preset-confirm:'))

    def test_rate_limit_backoff_and_update_dedup_across_restart(self):
        data=self.sandbox(); token='123456:SYNTHETIC_bot_token'; waits=[]; messages=[]; polls=[0]
        update={'update_id':10,'message':{'text':'/start','from':{'id':1},'chat':{'id':1,'type':'private'}}}
        def transport(url,payload,timeout=25):
            if url.endswith('/getUpdates'):
                polls[0]+=1
                if polls[0]==1: return 429,b'{"ok":false,"error_code":429,"parameters":{"retry_after":9}}'
                result=[update]
            else: messages.append(payload); result={'message_id':1}
            return 200,json.dumps({'ok':True,'result':result}).encode()
        with Application(data) as app:
            result=run_telegram_bot(app,token=token,allowed_chat_id='1',allowed_user_id='1',transport=transport,max_polls=2,sleep=waits.append)
            self.assertEqual(result['processed'],1)
        with Application(data) as app:
            result=run_telegram_bot(app,token=token,allowed_chat_id='1',allowed_user_id='1',transport=transport,max_polls=1,sleep=waits.append)
            self.assertEqual(result['processed'],0)
        self.assertEqual(waits,[9]); self.assertEqual(len(messages),1)

    def test_poll_offset_is_durable_across_restart(self):
        data=self.sandbox();token='123456:SYNTHETIC_bot_token';seen_offsets=[];sent=[]
        update={'update_id':27,'message':{'text':'/start','from':{'id':1},'chat':{'id':1,'type':'private'}}}
        def transport(url,payload,timeout=25):
            if url.endswith('/getUpdates'):
                seen_offsets.append(payload['offset'])
                return 200,json.dumps({'ok':True,'result':[update] if len(seen_offsets)==1 else []}).encode()
            if url.endswith('/sendMessage'):
                sent.append(payload);return 200,json.dumps({'ok':True,'result':{'message_id':1}}).encode()
            return 200,b'{"ok":true,"result":true}'
        with Application(data) as app:
            self.assertEqual(run_telegram_bot(app,token=token,allowed_chat_id='1',allowed_user_id='1',transport=transport,max_polls=1)['processed'],1)
        with Application(data) as app:
            self.assertEqual(run_telegram_bot(app,token=token,allowed_chat_id='1',allowed_user_id='1',transport=transport,max_polls=1)['processed'],0)
        self.assertEqual(seen_offsets,[0,28])
        self.assertEqual(len(sent),1)

    def test_conflict_from_another_poller_stops_without_retry(self):
        data = self.sandbox()
        token = '123456:SYNTHETIC_bot_token'
        methods = []

        def transport(url, payload, timeout=25):
            methods.append(url.rsplit('/', 1)[-1])
            return 409, b'{"ok":false,"error_code":409,"description":"Conflict: another getUpdates request is active"}'

        with Application(data) as app:
            with self.assertRaises(TelegramError) as raised:
                run_telegram_bot(
                    app, token=token, allowed_chat_id='1', allowed_user_id='1',
                    transport=transport, sleep=lambda _: self.fail('poll conflict must not retry'),
                )

        self.assertEqual(raised.exception.status, 409)
        self.assertEqual(methods, ['getUpdates'])

    def test_pending_update_is_resumed_after_poll_cursor_commit(self):
        data=self.sandbox();token='123456:SYNTHETIC_resume_bot';sent=[];polls=[0]
        update={'update_id':27,'message':{'text':'/start','from':{'id':1},
                'chat':{'id':1,'type':'private'}}}
        def transport(url,payload,timeout=25):
            if url.endswith('/getUpdates'):
                polls[0]+=1
                result=[update] if polls[0]==1 else []
            else:
                sent.append(payload);result={'message_id':len(sent)}
            return 200,json.dumps({'ok':True,'result':result}).encode()
        with Application(data) as app:
            with patch('radar.delivery._handle_bot_action',side_effect=SystemExit('simulated crash')):
                with self.assertRaises(SystemExit):
                    run_telegram_bot(app,token=token,allowed_chat_id='1',allowed_user_id='1',
                                     transport=transport,max_polls=1)
        with Application(data) as app:
            result=run_telegram_bot(app,token=token,allowed_chat_id='1',allowed_user_id='1',
                                    transport=transport,max_polls=1)
            self.assertEqual(result['processed'],1)
        with Application(data) as app:
            result=run_telegram_bot(app,token=token,allowed_chat_id='1',allowed_user_id='1',
                                    transport=transport,max_polls=1)
            self.assertEqual(result['processed'],0)
        self.assertEqual(len(sent),1)

    def test_resumed_demo_action_does_not_create_duplicate_report(self):
        data=self.sandbox();token='123456:SYNTHETIC_demo_resume';polls=[0]
        update={'update_id':31,'callback_query':{'id':'demo-callback','data':'run_fixtures:ai-engineering',
                'from':{'id':1},'message':{'chat':{'id':1,'type':'private'}}}}
        def transport(url,payload,timeout=25):
            if url.endswith('/getUpdates'):
                polls[0]+=1
                result=[update] if polls[0]==1 else []
            elif url.endswith('/answerCallbackQuery'):
                result=True
            else:
                result={'message_id':1}
            return 200,json.dumps({'ok':True,'result':result}).encode()
        original_run=Application.run;calls=[0]
        def crash_after_report(self,*args,**kwargs):
            result=original_run(self,*args,**kwargs)
            calls[0]+=1
            if calls[0]==1: raise SystemExit('simulated crash after report commit')
            return result
        with Application(data) as app:
            with patch.object(Application,'run',crash_after_report):
                with self.assertRaises(SystemExit):
                    run_telegram_bot(app,token=token,allowed_chat_id='1',allowed_user_id='1',
                                     transport=transport,max_polls=1)
        with Application(data) as app:
            with patch.object(Application,'run',crash_after_report):
                result=run_telegram_bot(app,token=token,allowed_chat_id='1',allowed_user_id='1',
                                        transport=transport,max_polls=1)
            self.assertEqual(result['processed'],1)
            self.assertEqual(len(app.history()),1)

    def test_recovered_callback_runs_when_its_acknowledgement_has_expired(self):
        data=self.sandbox();token='123456:SYNTHETIC_expired_callback';polls=[0];acks=[0];sent=[]
        update={'update_id':36,'callback_query':{'id':'history-callback','data':'history',
                'from':{'id':1},'message':{'chat':{'id':1,'type':'private'}}}}
        def transport(url,payload,timeout=25):
            if url.endswith('/getUpdates'):
                polls[0]+=1
                result=[update] if polls[0]==1 else []
            elif url.endswith('/answerCallbackQuery'):
                acks[0]+=1
                if acks[0]==1: return 200,b'{"ok":true,"result":true}'
                return 400,b'{"ok":false,"error_code":400,"description":"query is too old"}'
            else:
                sent.append(payload);result={'message_id':len(sent)}
            return 200,json.dumps({'ok':True,'result':result}).encode()
        with Application(data) as app:
            with patch('radar.delivery._handle_bot_action',side_effect=SystemExit('simulated crash')):
                with self.assertRaises(SystemExit):
                    run_telegram_bot(app,token=token,allowed_chat_id='1',allowed_user_id='1',
                                     transport=transport,max_polls=1)
        with Application(data) as app:
            result=run_telegram_bot(app,token=token,allowed_chat_id='1',allowed_user_id='1',
                                    transport=transport,max_polls=1)
        self.assertEqual(result['processed'],1)
        self.assertTrue(any('No saved reports yet' in row['text'] or 'Сохранённых отчётов' in row['text'] for row in sent))

    def test_malformed_history_callback_returns_error_without_stopping_polling(self):
        data=self.sandbox();sent=[]
        updates=[
            {'update_id':40,'callback_query':{'id':'bad-show','data':'show:not-a-number',
             'from':{'id':1},'message':{'chat':{'id':1,'type':'private'}}}},
        ]
        def transport(url,payload,timeout=25):
            if url.endswith('/getUpdates'):
                result=list(updates)
                updates.clear()
            elif url.endswith('/answerCallbackQuery'):
                result=True
            else:
                sent.append(payload);result={'message_id':len(sent)}
            return 200,json.dumps({'ok':True,'result':result}).encode()
        with Application(data) as app:
            result=run_telegram_bot(app,token='123456:SYNTHETIC_bad_show',allowed_chat_id='1',
                                    allowed_user_id='1',transport=transport,max_polls=1)
        self.assertEqual(result['processed'],1)
        self.assertTrue(sent)
        self.assertIn('could not complete',sent[0]['text'].lower())

    def test_inline_callback_is_acknowledged_without_running_action(self):
        data=self.sandbox(); acknowledgements=[]; messages=[]
        updates=[{'update_id':41,'callback_query':{'id':'inline-callback',
            'from':{'id':1},'inline_message_id':'inline-message','data':'history'}}]
        def transport(url,payload,timeout=25):
            if url.endswith('/getUpdates'):
                result=list(updates); updates.clear()
            elif url.endswith('/answerCallbackQuery'):
                acknowledgements.append(payload); result=True
            else:
                messages.append(payload); result={'message_id':1}
            return 200,json.dumps({'ok':True,'result':result}).encode()
        with Application(data) as app:
            result=run_telegram_bot(app,token='123456:SYNTHETIC_inline_callback',
                allowed_chat_id='1',allowed_user_id='1',transport=transport,max_polls=1)
            inbox_count=app.con.execute('SELECT COUNT(*) FROM telegram_inbox').fetchone()[0]
        self.assertEqual(result['processed'],0)
        self.assertEqual(acknowledgements,[{'callback_query_id':'inline-callback',
            'text':'Open this control in your paired private chat.','show_alert':False}])
        self.assertEqual(messages,[])
        self.assertEqual(inbox_count,0)

    def test_no_approved_sources_returns_help_without_network_collection(self):
        with Application(self.sandbox(),transport=lambda *a,**k: self.fail('unexpected collection')) as app:
            text,_=_handle_bot_action(app,'run:ai-engineering',chat_id='1')
            self.assertIn('No eligible sources approved',text)

    def test_bot_run_uses_fresh_collector_session(self):
        with Application(self.sandbox()) as app:
            first=app.run_id
            app.started=0; app.bytes=123
            _handle_bot_action(app,'run_fixtures:ai-engineering',chat_id='1')
            self.assertNotEqual(app.run_id,first)
            self.assertEqual(app.bytes,0)
            self.assertEqual(len(app.history()),1)
