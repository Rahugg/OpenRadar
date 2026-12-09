from publication_fixture import bsky_body
"""Offline startup workflow and secret boundaries. Never use real services."""
import contextlib
import io
import json
import os
import stat
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from datetime import datetime,timezone
from unittest.mock import MagicMock, patch

from radar.app import Application
from radar.bot_setup import _private_write
from radar.cli import main
from radar.startup import prepare_startup, read_telegram_env, StartupError
from radar.inference import OwnedOllamaServer

TOKEN = '123456:SYNTHETIC_startup_test_token'


class StartupTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name)
        self.args = Namespace(no_ai=False, model=None, ollama_models_dir=self.data/'models', download_model=False)

    def fake_server(self, installed=()):
        manager = MagicMock()
        server = manager.__enter__.return_value
        server.endpoint = 'http://127.0.0.1:11435'
        server.installed_models.return_value = set(installed)
        return manager, server

    def pair_files(self):
        _private_write(self.data/'telegram.token', TOKEN+'\n')
        _private_write(self.data/'telegram-pairing.json', json.dumps({'chat_id':'42','user_id':'42','bot_id':'123456'})+'\n')

    def test_first_run_no_ai_persists_and_never_starts_ollama(self):
        with Application(self.data) as app, patch('radar.startup.OwnedOllamaServer') as ollama:
            with prepare_startup(app, self.args, ask=lambda _: '2', interactive=True, output=lambda _:None) as server:
                self.assertIsNone(server)
            with prepare_startup(app, self.args, interactive=False, output=lambda _:None) as server:
                self.assertIsNone(server)
            self.assertEqual(app.ai_settings()['mode'], 'none')
            self.assertFalse(app.approved())
            ollama.assert_not_called()

    def test_local_model_download_requires_consent_then_reuses_configuration(self):
        self.args.model = 'qwen3.5:4b'
        manager, server = self.fake_server()
        self.args.ollama_models_dir.mkdir()
        with Application(self.data) as app, patch('radar.startup.OwnedOllamaServer', return_value=manager), patch('radar.startup.verify_local_ollama_model') as verify, patch('radar.startup.shutil.disk_usage',return_value=Namespace(free=20*1024**3)):
            with self.assertRaises(StartupError), prepare_startup(app, self.args, ask=lambda _: 'n', interactive=True, output=lambda _:None):
                self.fail('download not approved')
            server.pull_model.assert_not_called()
            self.assertEqual(app.ai_settings()['mode'],'none')
            with prepare_startup(app, self.args, ask=lambda _: 'y', interactive=True, output=lambda _:None) as active:
                self.assertIs(active, server)
                self.assertEqual(app.ai_settings()['model'],'qwen3.5:4b')
                self.assertTrue(app.ai_settings()['activated'])
            server.pull_model.assert_called_once_with('qwen3.5:4b')
            self.args.model = None
            server.installed_models.return_value={'qwen3.5:4b'}
            with prepare_startup(app, self.args, interactive=False, output=lambda _:None):
                pass
            server.pull_model.assert_called_once()
            self.assertEqual(verify.call_count, 2)
            self.assertEqual(manager.__exit__.call_count,3)

    def test_cloud_alias_rejected_before_process(self):
        self.args.model='some-model:cloud'
        with Application(self.data) as app, patch('radar.startup.OwnedOllamaServer') as ollama:
            with self.assertRaises(StartupError), prepare_startup(app,self.args,interactive=False,output=lambda _:None): pass
            ollama.assert_not_called()

    def test_cloud_activation_notice_names_destination_data_and_cost_and_requires_consent(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(io.StringIO()), \
             patch('sys.stdin.isatty', return_value=True), patch('builtins.input', return_value='n'):
            status = main(['provider', 'activate', 'openai', '--model', 'gpt-5-mini',
                           '--data-dir', str(self.data)])

        self.assertEqual(status, 2)
        notice = output.getvalue()
        self.assertIn('https://api.openai.com/v1/responses', notice)
        self.assertIn('bounded selected source excerpts', notice)
        self.assertIn('provider API costs may apply', notice)
        with Application(self.data) as app:
            self.assertFalse(app.ai_settings()['activated'])

        with contextlib.redirect_stdout(io.StringIO()), patch('sys.stdin.isatty', return_value=False):
            status = main(['provider', 'activate', 'openai', '--model', 'gpt-5-mini',
                           '--accept-privacy-cost', '--data-dir', str(self.data)])
        self.assertEqual(status, 0)
        with Application(self.data) as app:
            settings = app.ai_settings()
            self.assertTrue(settings['activated'])
            self.assertTrue(settings['privacy_notice_accepted'])
            self.assertEqual(settings['max_requests_per_run'], 3)
            self.assertEqual(settings['max_requests_per_day'], 20)
            self.assertEqual(settings['max_estimated_usd_per_day'], 0.50)

    def test_local_model_verification_failure_does_not_save_activation(self):
        self.args.model = 'qwen3.5:4b'
        self.args.ollama_models_dir.mkdir()
        manager, server = self.fake_server(installed={'qwen3.5:4b'})
        with Application(self.data) as app, \
             patch('radar.startup.OwnedOllamaServer', return_value=manager), \
             patch('radar.startup.verify_local_ollama_model', side_effect=ValueError('synthetic verification failure')):
            with self.assertRaises(StartupError), prepare_startup(app, self.args, interactive=False,
                                                                  output=lambda _: None):
                self.fail('unverified model must not be activated')
            self.assertEqual(app.ai_settings()['mode'], 'none')
            self.assertFalse(app.ai_settings()['activated'])
            server.pull_model.assert_not_called()

    def test_missing_ollama_keeps_selected_local_model_inactive(self):
        self.args.model = 'qwen3.5:4b'
        messages = []
        with Application(self.data) as app, \
             patch('radar.startup.OwnedOllamaServer.executable', return_value=None):
            with self.assertRaisesRegex(StartupError, 'Ollama not found'):
                with prepare_startup(app, self.args, interactive=False, output=messages.append):
                    self.fail('startup must stop when Ollama is missing')
            self.assertEqual(app.ai_settings()['mode'], 'none')
            self.assertFalse(app.ai_settings()['activated'])
        self.assertTrue(any('Install the official app' in message for message in messages))

    def test_model_download_network_failure_keeps_ai_inactive(self):
        self.args.model = 'qwen3.5:4b'
        self.args.download_model = True
        self.args.ollama_models_dir.mkdir()
        manager, server = self.fake_server()
        server.pull_model.side_effect = OSError('synthetic network failure')
        with Application(self.data) as app, \
             patch('radar.startup.OwnedOllamaServer', return_value=manager), \
             patch('radar.startup.verify_local_ollama_model') as verify, \
             patch('radar.startup.shutil.disk_usage', return_value=Namespace(free=20 * 1024**3)):
            with self.assertRaisesRegex(StartupError, 'No cloud fallback'):
                with prepare_startup(app, self.args, interactive=False, output=lambda _: None):
                    self.fail('failed model download must stop startup')
            self.assertEqual(app.ai_settings()['mode'], 'none')
            self.assertFalse(app.ai_settings()['activated'])
            verify.assert_not_called()


    def test_start_does_not_approve_sources_before_model_verification(self):
        self.pair_files()
        self.args.model = 'qwen3.5:4b'
        self.args.ollama_models_dir.mkdir()
        manager, _server = self.fake_server(installed={'qwen3.5:4b'})
        stderr = io.StringIO()
        with patch('radar.startup.OwnedOllamaServer', return_value=manager), \
             patch('radar.startup.verify_local_ollama_model', side_effect=ValueError('synthetic verification failure')), \
             patch('radar.cli.approve_launch_sources') as approve, \
             patch('radar.cli.run_telegram_bot') as bot, \
             contextlib.redirect_stderr(stderr), contextlib.redirect_stdout(io.StringIO()):
            status = main(['start', '--data-dir', str(self.data), '--model', self.args.model,
                           '--ollama-models-dir', str(self.args.ollama_models_dir), '--max-polls', '1'])

        self.assertEqual(status, 2)
        approve.assert_not_called()
        bot.assert_not_called()
        self.assertNotIn('synthetic verification failure', stderr.getvalue())
        with Application(self.data) as app:
            self.assertFalse(app.approved())

    def test_explicit_9b_download_requires_consent_and_saves_selected_model(self):
        self.args.model = 'qwen3.5:9b'
        self.args.ollama_models_dir.mkdir()
        manager, server = self.fake_server()
        with Application(self.data) as app, patch('radar.startup.OwnedOllamaServer', return_value=manager), patch('radar.startup.verify_local_ollama_model'), patch('radar.startup.shutil.disk_usage', return_value=Namespace(free=20*1024**3)):
            with self.assertRaises(StartupError), prepare_startup(app, self.args, interactive=False, output=lambda _:None):
                self.fail('download must require consent')
            server.pull_model.assert_not_called()
            self.assertEqual(app.ai_settings()['mode'], 'none')
            self.args.download_model = True
            with prepare_startup(app, self.args, interactive=False, output=lambda _:None):
                self.assertEqual(app.ai_settings()['model'], 'qwen3.5:9b')
            server.pull_model.assert_called_once_with('qwen3.5:9b')

    def test_4b_disk_check_does_not_use_9b_estimate(self):
        self.args.model = 'qwen3.5:4b'
        self.args.download_model = True
        self.args.ollama_models_dir.mkdir()
        manager, server = self.fake_server()
        with Application(self.data) as app, patch('radar.startup.OwnedOllamaServer', return_value=manager), patch('radar.startup.verify_local_ollama_model'), patch('radar.startup.shutil.disk_usage', return_value=Namespace(free=7*1024**3)):
            with prepare_startup(app, self.args, interactive=False, output=lambda _:None):
                self.assertEqual(app.ai_settings()['model'], 'qwen3.5:4b')
            server.pull_model.assert_called_once_with('qwen3.5:4b')

    def test_env_file_validation_no_shell_and_no_environment_mutation(self):
        path=self.data/'.env'
        _private_write(path, f'# Example\nTELEGRAM_BOT_TOKEN="{TOKEN}"\nOPENAI_API_KEY=ignored\n')
        self.assertEqual(read_telegram_env(path),TOKEN)
        path.chmod(0o644)
        with self.assertRaises(StartupError): read_telegram_env(path)
        path.chmod(0o600)
        link=self.data/'link';link.symlink_to(path)
        with self.assertRaises(StartupError): read_telegram_env(link)
        path.write_text('TELEGRAM_BOT_TOKEN=$(touch SHOULD_NOT_EXIST)\n')
        with self.assertRaises(StartupError): read_telegram_env(path)
        self.assertFalse((self.data/'SHOULD_NOT_EXIST').exists())
        path.write_text(f'TELEGRAM_BOT_TOKEN={TOKEN}\nTELEGRAM_BOT_TOKEN={TOKEN}\n')
        with self.assertRaises(StartupError): read_telegram_env(path)

    def test_start_reuses_saved_pairing_and_runs_polling(self):
        self.pair_files()
        with patch('radar.cli.run_telegram_bot') as bot, patch('radar.cli.interactive_pair') as pair, contextlib.redirect_stdout(io.StringIO()) as output:
            status=main(['start','--data-dir',str(self.data),'--no-ai','--max-polls','1'])
            self.assertEqual(status,0)
            status=main(['start','--data-dir',str(self.data),'--max-polls','1'])
            self.assertEqual(status,0)
            self.assertEqual(bot.call_count,2)
            with Application(self.data) as saved:
                self.assertEqual(set(saved.approved()), {p['id'] for p in saved.free_source_review('ai-engineering')['channels']})
            self.assertEqual(bot.call_args.kwargs['token'],TOKEN)
            self.assertEqual(bot.call_args.kwargs['allowed_chat_id'],'42')
            self.assertNotIn(TOKEN, output.getvalue())
            pair.assert_not_called()

    def test_non_tty_start_without_pairing_fails_actionably_before_polling(self):
        stdout, stderr = io.StringIO(), io.StringIO()
        with patch('sys.stdin.isatty', return_value=False), \
             patch('radar.cli.interactive_pair', side_effect=AssertionError('must not prompt')), \
             patch('radar.cli.run_telegram_bot') as bot, \
             contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            status = main(['start', '--data-dir', str(self.data), '--no-ai'])

        self.assertEqual(status, 2)
        self.assertIn('Run radar bot-setup in an interactive terminal', stderr.getvalue())
        bot.assert_not_called()
        self.assertFalse((self.data / 'telegram.token').exists())
        self.assertFalse((self.data / 'telegram-pairing.json').exists())

    def test_guided_setup_uses_private_data_directory_outside_checkout(self):
        data = self.data / 'app-data'
        output = io.StringIO()
        with patch.dict(os.environ, {'RADAR_DATA_DIR': str(data)}), \
             contextlib.redirect_stdout(output):
            status = main(['setup', '--non-interactive'])

        self.assertEqual(status, 0)
        self.assertEqual(stat.S_IMODE(data.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE((data / 'radar.sqlite3').stat().st_mode), 0o600)
        self.assertNotIn(str(Path(__file__).resolve().parents[1]), str(data))
        result = json.loads(output.getvalue())
        self.assertEqual(result['mode'], 'none')
        self.assertFalse(result['activated'])

    def test_guided_setup_refuses_insecure_existing_data_directory_without_chmod(self):
        data = self.data / 'insecure-app-data'
        data.mkdir(mode=0o700)
        data.chmod(0o755)
        with patch.dict(os.environ, {'RADAR_DATA_DIR': str(data)}), \
             contextlib.redirect_stderr(io.StringIO()):
            status = main(['setup', '--non-interactive'])

        self.assertEqual(status, 2)
        self.assertEqual(stat.S_IMODE(data.stat().st_mode), 0o755)
        self.assertFalse((data / 'radar.sqlite3').exists())

    def test_non_tty_reset_requires_explicit_yes_and_only_removes_local_pairing(self):
        self.pair_files()
        with patch('sys.stdin.isatty', return_value=False), contextlib.redirect_stdout(io.StringIO()):
            status = main(['bot-reset', '--data-dir', str(self.data)])
        self.assertEqual(status, 2)
        self.assertTrue((self.data / 'telegram.token').exists())
        self.assertTrue((self.data / 'telegram-pairing.json').exists())

        with contextlib.redirect_stdout(io.StringIO()):
            status = main(['bot-reset', '--data-dir', str(self.data), '--yes'])
        self.assertEqual(status, 0)
        self.assertFalse((self.data / 'telegram.token').exists())
        self.assertFalse((self.data / 'telegram-pairing.json').exists())
        self.assertFalse((self.data / 'bot.db').exists())

    def test_non_tty_start_accepts_explicit_private_ids_and_secret_file(self):
        secret = self.data / 'telegram-token'
        _private_write(secret, TOKEN + '\n')
        output = io.StringIO()
        with patch('sys.stdin.isatty', return_value=False), \
             patch('radar.cli.interactive_pair', side_effect=AssertionError('must not prompt')), \
             patch('radar.cli.run_telegram_bot', return_value={'processed': 0}) as bot, \
             contextlib.redirect_stdout(output):
            status = main(['start', '--data-dir', str(self.data), '--no-ai',
                           '--chat-id', '42', '--user-id', '42',
                           '--secret-file', str(secret), '--max-polls', '1'])

        self.assertEqual(status, 0)
        bot.assert_called_once()
        self.assertEqual(bot.call_args.kwargs['token'], TOKEN)
        self.assertEqual(bot.call_args.kwargs['allowed_chat_id'], '42')
        self.assertNotIn(TOKEN, output.getvalue())

    def test_native_start_wires_background_collection_and_completion_notification(self):
        from radar.delivery import run_telegram_bot
        from radar.collect import Response
        self.pair_files()
        calls=[]; messages=[]; event_author=[]
        def wire(url,headers):
            calls.append(url)
            return Response(200,{'content-type':'application/json'},bsky_body())
        with Application(self.data) as app:
            author = next(ident for ident, plan in app.plans.items()
                          if plan['adapter_id'] == 'bsky_author_feed')
            event_author.append('thorstenball.com')
            for ident in app.plans:
                if ident != author:
                    app.disable(ident)
            app.approve(author)
        def poll(app,**kwargs):
            def tg(url,payload,timeout=25):
                method=url.rsplit('/',1)[-1]
                if method=='getUpdates':
                    kwargs['collection'].thread.join(5)
                    result=[]
                else:
                    messages.append(payload)
                    result={'message_id':900}
                return 200,json.dumps({'ok':True,'result':result}).encode()
            return run_telegram_bot(app,**kwargs,transport=tg,sleep=lambda _:None)
        with patch('radar.cli.Application',side_effect=lambda data,**kw:Application(data,transport=wire,**kw)), patch('radar.cli.run_telegram_bot',side_effect=poll), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(['start','--data-dir',str(self.data),'--no-ai','--max-polls','2']),0)
        self.assertEqual(len(calls),1)
        self.assertTrue(any('✅' in m.get('text','') for m in messages))
        with Application(self.data) as app:
            self.assertEqual(len(app.history()),1)
            self.assertEqual(app.con.execute('SELECT status FROM background_runs').fetchone()[0],'completed')

    def test_start_env_token_pairs_only_once(self):
        path=self.data/'.env'; _private_write(path,f'TELEGRAM_BOT_TOKEN={TOKEN}\n')
        def pair(data,token=None):
            self.assertEqual(token,TOKEN)
            self.pair_files()
            return {'chat_id':'42','user_id':'42','bot_id':'123456'}
        with patch('radar.cli.interactive_pair',side_effect=pair) as pairing, patch('radar.cli.run_telegram_bot') as bot, patch('sys.stdin.isatty',return_value=True), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(['start','--data-dir',str(self.data),'--no-ai','--env-file',str(path),'--max-polls','1']),0)
            self.assertEqual(main(['start','--data-dir',str(self.data),'--max-polls','1']),0)
            pairing.assert_called_once()
            self.assertEqual(bot.call_count,2)

    def test_owned_server_environment_isolated_and_pull_limited(self):
        server=OwnedOllamaServer(self.data)
        server.exe='/synthetic/ollama'; server.proc=MagicMock(); server.proc.poll.return_value=None
        with patch.dict(os.environ, {'TELEGRAM_BOT_TOKEN':TOKEN, 'OLLAMA_HOST':'http://example.invalid', 'OPENAI_API_KEY':'SYNTHETIC'}), patch('radar.inference.subprocess.run') as run:
            server.pull_model('qwen3.5:4b')
            env=run.call_args.kwargs['env']
            self.assertEqual(env['OLLAMA_NO_CLOUD'],'1')
            self.assertEqual(env['OLLAMA_HOST'],'127.0.0.1:11435')
            self.assertNotIn('TELEGRAM_BOT_TOKEN',env)
            self.assertNotIn('OPENAI_API_KEY',env)
            self.assertFalse(run.call_args.kwargs['shell'])
            with self.assertRaises(ValueError): server.pull_model('malicious:cloud')
            run.assert_called_once()

    def test_owned_server_accepts_9b_and_rejects_unreviewed_downloads(self):
        server = OwnedOllamaServer(self.data)
        server.exe = '/synthetic/ollama'
        server.proc = MagicMock()
        server.proc.poll.return_value = None
        with patch('radar.inference.subprocess.run') as run:
            server.pull_model('qwen3.5:9b')
            self.assertEqual(run.call_args.args[0][-2:], ['pull', 'qwen3.5:9b'])
            with self.assertRaises(ValueError):
                server.pull_model('unreviewed:latest')
            self.assertEqual(run.call_count, 1)

    def test_managed_server_reused_and_cleaned_on_bot_exit(self):
        self.pair_files()
        manager,server=self.fake_server({'qwen3.5:4b'})
        server.proc.poll.return_value=None
        def poll(app,**kwargs):
            with kwargs['ai_context'](app,'ai-engineering') as options:
                self.assertEqual(options,{'ollama_endpoint':server.endpoint,'owned_no_cloud':True})
            server.proc.poll.return_value=1
            with kwargs['ai_context'](app,'ai-engineering') as options:
                self.assertEqual(options,{})
        with patch('radar.startup.OwnedOllamaServer',return_value=manager), patch('radar.startup.verify_local_ollama_model'), patch('radar.cli.run_telegram_bot',side_effect=poll), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(['start','--data-dir',str(self.data),'--model','qwen3.5:4b','--ollama-models-dir',str(self.data),'--max-polls','1']),0)
        manager.__exit__.assert_called_once()
        server.pull_model.assert_not_called()
