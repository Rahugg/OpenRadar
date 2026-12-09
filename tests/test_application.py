import contextlib
import io
import json
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from radar.cli import main
from radar.collect import Response
from radar.app import Application

ROOT = Path(__file__).resolve().parents[1]


class ApplicationTests(unittest.TestCase):
    def test_custom_radar_export_import_and_backup(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(socket.socket, 'connect', side_effect=AssertionError('network forbidden')):
            root = Path(tmp)
            with Application(root / 'data', ROOT) as app:
                app.create('databases', 'Distributed databases', ['consensus'])
                self.assertEqual(app.config('databases')['keywords'], ['consensus'])
                app.export('databases', root / 'export')
                self.assertTrue((root / 'export/radar.yaml').exists())
                app.backup(root / 'backup.sqlite3')
            with Application(root / 'other', ROOT) as app:
                app.import_preset(root / 'export')
                self.assertEqual(app.config('databases')['name'], 'Distributed databases')
                self.assertFalse(app.approved())

    def test_backup_refuses_symlink_destination_without_touching_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / 'existing-private-file'
            target.write_bytes(b'SYNTHETIC_BACKUP_TARGET_CANARY')
            destination = root / 'backup.sqlite3'
            destination.symlink_to(target)
            with Application(root / 'data', ROOT) as app:
                with self.assertRaises(FileExistsError):
                    app.backup(destination)
            self.assertEqual(target.read_bytes(), b'SYNTHETIC_BACKUP_TARGET_CANARY')

    def test_two_radars_share_a_fetch_and_preserve_report_history(self):
        calls = []
        def wire(url, headers):
            calls.append(url)
            return Response(200, {'content-type': 'application/json', 'etag': 'x'}, b'[]')
        with tempfile.TemporaryDirectory() as tmp:
            with Application(Path(tmp), ROOT, transport=wire) as app:
                app.create('other', 'Other', ['release'])
                app.approve('github-codex')
                app.run('ai-engineering', ['github-codex'])
                app.run('other', ['github-codex'])
                self.assertEqual(len(calls), 1)
                self.assertEqual(len(app.history()), 2)

    def test_ai_engineering_run_excludes_release_adapter_without_network_access(self):
        release_calls=[]
        with tempfile.TemporaryDirectory() as tmp:
            with Application(Path(tmp),ROOT,transport=lambda url,headers:release_calls.append(url)) as app:
                release=next(i for i,p in app.plans.items() if p['adapter_id']=='releases')
                app.approve(release)
                result=app.run('ai-engineering')
                self.assertEqual(release_calls,[])
                self.assertEqual(result['attempts'],0)
                self.assertEqual(result['context']['endpoint_counts']['editorially_excluded'],0)
                self.assertNotIn(release, {r['source'] for r in result['coverage']})
                self.assertEqual(result['context']['AI_status'],'skipped_no_items')

    def test_cli_source_selection_and_custom_fixture_run(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(['create', 'databases', '--name', 'Databases', '--keyword', 'consensus', '--data-dir', tmp]), 0)
            self.assertEqual(main(['run', 'databases', '--fixtures', '--data-dir', tmp]), 0)
            self.assertEqual(main(['history', '--data-dir', tmp]), 0)
            self.assertIn('SYNTHETIC FIXTURES', out.getvalue())

    def test_replacement_preserves_entry_overrides_and_custom_entries(self):
        import shutil
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); preset = root / 'preset'; shutil.copytree(ROOT / 'presets/ai-engineering', preset)
            p = preset / 'sources.yaml'; value = json.loads(p.read_text())
            value['entries'][0]['priority'] = 'user-priority'
            value['entries'].append({'id': 'custom-source', 'name': 'Custom', 'verification': 'pending', 'enabled': False})
            p.write_text(json.dumps(value))
            with Application(root / 'data', ROOT) as app:
                app.import_preset(preset, replace=True)
                # Initial existing entries are kept by conservative merge; edit
                # the user copy explicitly to represent a saved user override.
                bundle = json.loads(app.con.execute('select bundle from radars where id=?', ('ai-engineering',)).fetchone()[0])
                bundle['sources']['entries'][0]['priority'] = 'user-priority'
                with app.con: app.con.execute('update radars set bundle=? where id=?', (json.dumps(bundle), 'ai-engineering'))
                app.import_preset(ROOT / 'presets/ai-engineering', replace=True)
                saved = json.loads(app.con.execute('select bundle from radars where id=?', ('ai-engineering',)).fetchone()[0])
                self.assertEqual(saved['sources']['entries'][0]['priority'], 'user-priority')
                self.assertIn('custom-source', {e['id'] for e in saved['sources']['entries']})

    def test_report_metadata_rolls_back_if_history_write_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            with Application(Path(tmp), ROOT) as app:
                app.con.execute("CREATE TRIGGER block_history BEFORE INSERT ON report_runs BEGIN SELECT RAISE(ABORT,'synthetic failure'); END")
                with self.assertRaises(Exception): app.run('ai-engineering', [], fixtures=True)
                self.assertEqual(app.con.execute('select count(*) from reports').fetchone()[0], 0)
                self.assertEqual(app.con.execute('select count(*) from items').fetchone()[0], 0)
                self.assertEqual(app.con.execute('select count(*) from reported').fetchone()[0], 0)

    def test_legacy_unsafe_saved_bundle_cannot_export_secret_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with Application(root / 'data', ROOT) as app:
                bundle = json.loads(app.con.execute('select bundle from radars where id=?', ('ai-engineering',)).fetchone()[0])
                bundle['people']['entries'][0]['channels'] = [{'api_key': 'SYNTHETIC_CANARY'}]
                with app.con: app.con.execute('update radars set bundle=? where id=?', (json.dumps(bundle), 'ai-engineering'))
                with self.assertRaises(ValueError): app.export('ai-engineering', root / 'export')
                self.assertFalse((root / 'export').exists())

    def test_json_export_is_parseable_private_and_never_overwrites(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()) as out:
            path = Path(tmp) / 'report.json'
            args = ['run','ai-engineering','--fixtures','--format','json','--output',str(path),'--data-dir',str(Path(tmp)/'data')]
            self.assertEqual(main(args), 0)
            value = json.loads(out.getvalue())
            self.assertEqual(value[0]['coverage']['AI_mode'], 'none')
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            with contextlib.redirect_stderr(io.StringIO()): self.assertEqual(main(args), 2)

    def test_catchup_and_weekly_windows_are_explicit(self):
        from datetime import datetime, timezone
        from radar.core import Item
        now = datetime(2026,12,1,12,tzinfo=timezone.utc).timestamp()
        item = Item('synthetic','https://example.org/old','Agent skills workflow',
                    '2026-11-29T12:00:00+00:00',description='A technical agent skills workflow.')
        with tempfile.TemporaryDirectory() as tmp:
            with Application(Path(tmp), ROOT, now=lambda: now) as app:
                with patch.object(app,'collect',return_value=([item],{'source':'synthetic','state':'offline'})):
                    self.assertEqual(len(app.run('ai-engineering',['github-codex'])['items']),0)
                    catchup = app.run('ai-engineering',['github-codex'],window='catch-up')
                    self.assertEqual(len(catchup['items']),1)
                    self.assertEqual(catchup['context']['window_hours'],72)
                    weekly = app.run('ai-engineering',['github-codex'],window='weekly')
                    self.assertEqual(len(weekly['items']),1)
                    self.assertIn('recap',weekly['context'])
