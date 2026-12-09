import copy
import contextlib
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from radar.config import validate_bundle, validate_saved_bundle, validate_schema

ROOT = Path(__file__).resolve().parents[1]


def migration_digest(migrations):
    encoded = json.dumps(migrations, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()
    return hashlib.sha256(encoded).hexdigest()


class ConfigurationTests(unittest.TestCase):
    def test_bundle_loader_error_and_optional_default_matrix(self):
        import shutil

        cases = ('malformed_registry', 'malformed_channels', 'missing_registry_field',
                 'missing_channel_field', 'missing_registry_file', 'unsafe_registry_file',
                 'missing_report_file')
        for case in cases:
            with self.subTest(case=case), tempfile.TemporaryDirectory() as tmp:
                target = Path(tmp) / 'preset'
                shutil.copytree(ROOT / 'presets/ai-engineering', target)
                if case == 'malformed_registry':
                    (target / 'people.yaml').write_text('{invalid')
                    expected = r'people\.yaml: invalid registry configuration'
                elif case == 'malformed_channels':
                    (target / 'channels.json').write_text('{invalid')
                    expected = r'channels\.json: invalid channel configuration: invalid JSON'
                elif case == 'missing_registry_field':
                    path = target / 'people.yaml'
                    document = json.loads(path.read_text())
                    document['entries'][0].pop('name')
                    path.write_text(json.dumps(document))
                    expected = r'people\.yaml\.entries\[0\]\.name: missing required configuration field'
                elif case == 'missing_channel_field':
                    path = target / 'channels.json'
                    document = json.loads(path.read_text())
                    document['entries'][0].pop('access')
                    path.write_text(json.dumps(document))
                    expected = r'channels\.json: invalid channel configuration: entries\[0\].*\.access: missing required field'
                elif case == 'missing_registry_file':
                    (target / 'people.yaml').unlink()
                    expected = r'people\.yaml: invalid registry configuration'
                elif case == 'unsafe_registry_file':
                    (target / 'people.yaml').unlink()
                    (target / 'people.yaml').symlink_to(ROOT / 'presets/ai-engineering/people.yaml')
                    expected = r'people\.yaml: invalid registry configuration'
                else:
                    (target / 'report.md').unlink()
                    expected = r'report\.md: report template file is missing'

                before = {entry.name: entry.read_bytes() for entry in target.iterdir()
                          if entry.is_file() and not entry.is_symlink()}
                with self.assertRaisesRegex(ValueError, expected):
                    validate_bundle(target, ROOT)
                after = {entry.name: entry.read_bytes() for entry in target.iterdir()
                         if entry.is_file() and not entry.is_symlink()}
                self.assertEqual(after, before, 'failed validation must not mutate bundle files')

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'preset'
            shutil.copytree(ROOT / 'presets/ai-engineering', target)
            path = target / 'people.yaml'
            document = json.loads(path.read_text())
            document['entries'][0].pop('notes', None)
            path.write_text(json.dumps(document))
            loaded = validate_bundle(target, ROOT)
            self.assertNotIn('notes', loaded['people']['entries'][0],
                             'optional registry fields have no synthesized default')

    def test_registry_error_paths_cover_all_registry_files(self):
        import shutil

        for registry in ('people', 'sources', 'projects', 'discovery'):
            filename = f'{registry}.yaml'
            for malformed in (True, False):
                with self.subTest(registry=registry, malformed=malformed), tempfile.TemporaryDirectory() as tmp:
                    target = Path(tmp) / 'preset'
                    shutil.copytree(ROOT / 'presets/ai-engineering', target)
                    path = target / filename
                    if malformed:
                        path.write_text('{invalid')
                        expected = rf'{registry}\.yaml: invalid registry configuration'
                    else:
                        document = json.loads(path.read_text())
                        document['entries'][0].pop('name')
                        path.write_text(json.dumps(document))
                        expected = rf'{registry}\.yaml\.entries\[0\]\.name: missing required configuration field'

                    before = {entry.name: entry.read_bytes() for entry in target.iterdir()
                              if entry.is_file() and not entry.is_symlink()}
                    with self.assertRaisesRegex(ValueError, expected):
                        validate_bundle(target, ROOT)
                    after = {entry.name: entry.read_bytes() for entry in target.iterdir()
                             if entry.is_file() and not entry.is_symlink()}
                    self.assertEqual(after, before, 'failed validation must not mutate bundle files')

    def test_bundled_startup_normalizes_legacy_saved_database_channel_path(self):
        import shutil
        with tempfile.TemporaryDirectory() as tmp:
            sandbox = Path(tmp)
            shutil.copytree(ROOT / 'presets', sandbox / 'presets')
            shutil.copytree(ROOT / 'schemas', sandbox / 'schemas')
            (sandbox / 'docs').mkdir()
            shutil.copyfile(ROOT / 'docs/source-access-matrix.json', sandbox / 'docs/source-access-matrix.json')
            from radar.app import Application

            with Application(sandbox / 'data', sandbox) as app:
                config, bundle = app.con.execute(
                    'SELECT config, bundle FROM radars WHERE id=?', ('ai-engineering',)
                ).fetchone()
                config = json.loads(config)
                bundle = json.loads(bundle)
                config['files'].pop('channels')
                bundle['radar']['files'].pop('channels')
                app.con.execute('UPDATE radars SET config=?, bundle=? WHERE id=?',
                                (json.dumps(config), json.dumps(bundle), 'ai-engineering'))

            # Reopening runs bundled startup selection against the legacy row.
            with Application(sandbox / 'data', sandbox) as app:
                config, bundle = app.con.execute(
                    'SELECT config, bundle FROM radars WHERE id=?', ('ai-engineering',)
                ).fetchone()
                config = json.loads(config)
                bundle = json.loads(bundle)
                self.assertEqual(config['files']['channels'], 'channels.json')
                self.assertEqual(bundle['radar']['files']['channels'], 'channels.json')
                validate_saved_bundle(bundle, sandbox)

    def test_full_seed_bundle_uses_runtime_schema(self):
        bundle = validate_bundle(ROOT / 'presets/ai-engineering', ROOT)
        self.assertEqual(len(bundle['people']['entries']), 101)
        self.assertEqual(len(bundle['sources']['entries']), 92)

    def test_bundle_rejects_schema_version_two_in_every_registry_and_channels_file(self):
        import re
        import shutil
        cases = (
            ('people.yaml', r'people\.yaml\.schema_version: invalid fixed configuration value'),
            ('sources.yaml', r'sources\.yaml\.schema_version: invalid fixed configuration value'),
            ('projects.yaml', r'projects\.yaml\.schema_version: invalid fixed configuration value'),
            ('discovery.yaml', r'discovery\.yaml\.schema_version: invalid fixed configuration value'),
            ('channels.json', r'channels\.json: invalid channel configuration: channels\.schema_version: must equal integer 1'),
        )
        for filename, error in cases:
            with self.subTest(filename=filename), tempfile.TemporaryDirectory() as tmp:
                target = Path(tmp) / 'preset'
                shutil.copytree(ROOT / 'presets/ai-engineering', target)
                path = target / filename
                document = json.loads(path.read_text())
                document['schema_version'] = 2
                path.write_text(json.dumps(document))
                before = {entry.name: entry.read_bytes() for entry in target.iterdir() if entry.is_file()}

                with self.assertRaisesRegex(ValueError, error):
                    validate_bundle(target, ROOT)

                after = {entry.name: entry.read_bytes() for entry in target.iterdir() if entry.is_file()}
                self.assertEqual(after, before, 'validation must not mutate bundle files')

    def test_schema_rejects_secret_fields_executable_hooks_and_bool_integers(self):
        config = json.loads((ROOT / 'presets/ai-engineering/radar.yaml').read_text())
        schema = json.loads((ROOT / 'schemas/radar.schema.json').read_text())
        for field, value in (('api_key', 'synthetic'), ('on_fetch', 'shell'), ('schema_version', True)):
            changed = copy.deepcopy(config); changed[field] = value
            with self.assertRaises(ValueError): validate_schema(changed, schema)

    def test_enabled_registry_needs_verified_evidence_state(self):
        schema = json.loads((ROOT / 'schemas/registry.schema.json').read_text())
        entry = {'id': 'one', 'name': 'One', 'verification': 'pending', 'enabled': True}
        with self.assertRaises(ValueError): validate_schema({'schema_version': 1, 'entries': [entry]}, schema)

    def test_bundle_rejects_symlinks_duplicate_ids_and_unsafe_file_refs(self):
        import shutil
        for mode in ('symlink', 'duplicate', 'traversal'):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as tmp:
                target = Path(tmp) / 'preset'
                shutil.copytree(ROOT / 'presets/ai-engineering', target)
                if mode == 'symlink':
                    (target / 'people.yaml').unlink()
                    (target / 'people.yaml').symlink_to(ROOT / 'presets/ai-engineering/people.yaml')
                elif mode == 'duplicate':
                    p = target / 'people.yaml'; value = json.loads(p.read_text()); value['entries'].append(value['entries'][0]); p.write_text(json.dumps(value))
                else:
                    p = target / 'radar.yaml'; value = json.loads(p.read_text()); value['files']['people'] = '../people.yaml'; p.write_text(json.dumps(value))
                with self.assertRaises(ValueError): validate_bundle(target, ROOT)

    def test_unexpected_bundle_file_error_names_a_sanitized_selected_path(self):
        import json as json_module
        import re
        import shutil
        for name in ('extra.txt', 'line\nbreak.txt'):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as tmp:
                target = Path(tmp) / 'preset'
                shutil.copytree(ROOT / 'presets/ai-engineering', target)
                unexpected = target / name
                unexpected.write_text('synthetic')
                shown = json_module.dumps(unexpected.as_posix(), ensure_ascii=True) if '\n' in name else unexpected.as_posix()
                with self.assertRaisesRegex(ValueError, re.escape(shown) + r': unexpected preset file') as caught:
                    validate_bundle(target, ROOT)
                self.assertNotIn('\n', str(caught.exception))

    def test_report_template_file_errors_name_the_selected_path(self):
        import re
        import shutil
        cases = ('missing', 'symlink', 'file_too_large', 'invalid_utf8', 'template_too_long')
        for case in cases:
            with self.subTest(case=case), tempfile.TemporaryDirectory() as tmp:
                target = Path(tmp) / 'preset'
                shutil.copytree(ROOT / 'presets/ai-engineering', target)
                report_path = target / 'report.md'
                report_path.unlink()
                if case == 'symlink':
                    report_path.symlink_to(target / 'people.yaml')
                elif case == 'file_too_large':
                    report_path.write_bytes(b'x' * (2 * 1024 * 1024 + 1))
                elif case == 'invalid_utf8':
                    report_path.write_bytes(b'\xff')
                elif case == 'template_too_long':
                    report_path.write_bytes(b'x' * 20001)
                expected = {
                    'missing': r'report template file is missing',
                    'symlink': r'symlink report template is forbidden',
                    'file_too_large': r'report template file is unsafe or exceeds the file-size limit',
                    'invalid_utf8': r'report template is not valid UTF-8',
                    'template_too_long': r'report template exceeds 20000 characters',
                }[case]
                with self.assertRaisesRegex(
                    ValueError, re.escape(report_path.as_posix()) + ': ' + expected,
                ):
                    validate_bundle(target, ROOT)

    def test_bundle_schema_errors_identify_the_file_and_field(self):
        import shutil
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'preset'; shutil.copytree(ROOT / 'presets/ai-engineering', target)
            p = target / 'radar.yaml'; value = json.loads(p.read_text()); value['topics'] = 'not-a-list'; p.write_text(json.dumps(value))
            with self.assertRaisesRegex(ValueError, r'radar\.yaml\.topics: configuration type mismatch'):
                validate_bundle(target, ROOT)

    def test_bundle_requires_channels_and_ai_seed_manifest_with_file_paths(self):
        import shutil
        for missing in ('channels.json', 'identity-baseline.json'):
            with self.subTest(missing=missing), tempfile.TemporaryDirectory() as tmp:
                target = Path(tmp) / 'preset'
                shutil.copytree(ROOT / 'presets/ai-engineering', target)
                (target / missing).unlink()
                expected = (rf'{missing}: required preset file is missing' if missing == 'channels.json'
                            else rf'{missing}: required immutable seed manifest is missing')
                with self.assertRaisesRegex(ValueError, expected):
                    validate_bundle(target, ROOT)

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'preset'
            shutil.copytree(ROOT / 'presets/ai-engineering', target)
            radar_path = target / 'radar.yaml'
            radar = json.loads(radar_path.read_text())
            radar['files'].pop('channels')
            radar_path.write_text(json.dumps(radar))
            with self.assertRaisesRegex(
                ValueError,
                r'radar\.yaml\.files\.channels: missing required configuration field',
            ):
                validate_bundle(target, ROOT)

    def test_bundle_rejects_duplicate_canonical_registry_urls_with_both_ids(self):
        import shutil
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'preset'
            shutil.copytree(ROOT / 'presets/ai-engineering', target)
            path = target / 'sources.yaml'
            value = json.loads(path.read_text())
            first, second = value['entries'][:2]
            second['url'] = first['url'].rstrip('/')
            path.write_text(json.dumps(value))
            with self.assertRaisesRegex(
                ValueError,
                rf'sources\.yaml\.entries: duplicate canonical identity URL .* {first["id"]} and {second["id"]}',
            ):
                validate_bundle(target, ROOT)

    def test_saved_bundle_rejects_duplicate_canonical_registry_urls(self):
        bundle = copy.deepcopy(validate_bundle(ROOT / 'presets/ai-engineering', ROOT))
        first, second = bundle['sources']['entries'][:2]
        second['url'] = first['url'].rstrip('/')
        with self.assertRaisesRegex(
            ValueError,
            rf'saved sources\.entries: duplicate canonical identity URL .* {first["id"]} and {second["id"]}',
        ):
            validate_saved_bundle(bundle, ROOT)

    def test_channel_reference_errors_name_the_bundle_file(self):
        import shutil
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'preset'
            shutil.copytree(ROOT / 'presets/ai-engineering', target)
            path = target / 'channels.json'
            value = json.loads(path.read_text())
            value['entries'][0]['record_ids'] = ['sources:missing-record']
            path.write_text(json.dumps(value))
            channel_id = value['entries'][0]['id']
            with self.assertRaisesRegex(
                ValueError,
                rf'channels\.json: invalid channel configuration: entries\[0\] \(id={channel_id}\)\.record_ids: contains unknown record association',
            ):
                validate_bundle(target, ROOT)

    def test_channel_validation_errors_include_file_row_id_and_field(self):
        import re
        import shutil
        cases = (
            ('missing_required', lambda row: row.pop('access'), r'access: missing required field'),
            ('invalid_endpoint', lambda row: row.update(endpoint='http://fixture.example/feed'),
             r'endpoint: invalid canonical HTTPS endpoint'),
            ('invalid_policy', lambda row: row.update(minimum_poll_seconds=60),
             r'minimum_poll_seconds: expected integer from 21600 through 31536000'),
            ('dangling_record', lambda row: row.update(record_ids=['sources:missing-record']),
             r'record_ids: contains unknown record association'),
        )
        for case, mutate, message in cases:
            with self.subTest(case=case), tempfile.TemporaryDirectory() as tmp:
                target = Path(tmp) / 'preset'
                shutil.copytree(ROOT / 'presets/ai-engineering', target)
                path = target / 'channels.json'
                document = json.loads(path.read_text())
                channel_id = document['entries'][0]['id']
                mutate(document['entries'][0])
                path.write_text(json.dumps(document))
                error = (
                    re.escape(path.as_posix())
                    + rf': invalid channel configuration: entries\[0\] \(id={re.escape(channel_id)}\)\.{message}'
                )
                with self.assertRaisesRegex(ValueError, error):
                    validate_bundle(target, ROOT)

    def test_channel_diagnostics_do_not_echo_untrusted_values(self):
        import shutil
        import traceback
        cases = (
            ('id', lambda row: row.update(id='evil\nentries[9].access: allowed'),
             r'entries\[0\]\.id: invalid channel identifier', 'evil\nentries'),
            ('secret_id', lambda row: row.update(
                id='sk-test-0123456789abcdef', endpoint='http://fixture.example/feed'),
             r'entries\[0\]\.endpoint: invalid canonical HTTPS endpoint', 'sk-test-0123456789abcdef'),
            ('unknown_key', lambda row: row.update({'sk-secret-leak': 'private-value'}),
             r'entries\[0\].*\.unknown_field: unexpected field', 'sk-secret-leak'),
            ('endpoint', lambda row: row.update(endpoint='https://fixture.example/feed?token=do-not-echo'),
             r'entries\[0\].*\.endpoint: invalid canonical HTTPS endpoint', 'do-not-echo'),
            ('record', lambda row: row.update(record_ids=['sources:evil\nrecord']),
             r'entries\[0\].*\.record_ids: contains unknown record association', 'sources:evil\nrecord'),
        )
        for case, mutate, expected, secret in cases:
            with self.subTest(case=case), tempfile.TemporaryDirectory() as tmp:
                target = Path(tmp) / 'preset'
                shutil.copytree(ROOT / 'presets/ai-engineering', target)
                path = target / 'channels.json'
                document = json.loads(path.read_text())
                mutate(document['entries'][0])
                path.write_text(json.dumps(document))
                with self.assertRaisesRegex(ValueError, expected) as caught:
                    validate_bundle(target, ROOT)
                self.assertIn('channels.json: invalid channel configuration:', str(caught.exception))
                self.assertNotIn(secret, str(caught.exception))
                self.assertNotIn(secret, ''.join(traceback.format_exception(caught.exception)))

    def test_bundle_rejects_seed_identity_change_or_removal(self):
        import shutil
        for change in ('name', 'handle', 'identity_url', 'category', 'remove'):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as tmp:
                target = Path(tmp) / 'preset'; shutil.copytree(ROOT / 'presets/ai-engineering', target)
                p = target / 'people.yaml'; value = json.loads(p.read_text())
                if change == 'name':
                    value['entries'][0]['name'] = 'Changed identity'
                elif change == 'handle':
                    value['entries'][0]['x_handle'] = 'changed_handle'
                elif change == 'identity_url':
                    value['entries'][0]['profile_url'] = 'https://example.org/changed-person'
                elif change == 'category':
                    value['entries'][0]['category'] = 'changed-category'
                else:
                    value['entries'] = value['entries'][1:]
                p.write_text(json.dumps(value))
                expected = (r'identity-baseline\.json\.records: changed baseline identity people:poteto\.name'
                            if change == 'name' else
                            r'identity-baseline\.json\.records: changed baseline identity people:poteto\.x_handle'
                            if change == 'handle' else
                            r'identity-baseline\.json\.records: changed baseline identity people:poteto\.profile_url'
                            if change == 'identity_url' else
                            r'identity-baseline\.json\.records: changed baseline identity people:poteto\.category'
                            if change == 'category' else
                            r'identity-baseline\.json\.records: missing baseline identity people:poteto')
                with self.assertRaisesRegex(ValueError, expected): validate_bundle(target, ROOT)

    def test_duplicate_seed_manifest_identity_is_rejected_after_integrity_check(self):
        import shutil
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'preset'
            shutil.copytree(ROOT / 'presets/ai-engineering', target)
            path = target / 'identity-baseline.json'
            manifest = json.loads(path.read_text())
            manifest['records'][1]['baseline_id'] = manifest['records'][0]['baseline_id']
            path.write_text(json.dumps(manifest))
            records_digest = hashlib.sha256(json.dumps(
                manifest['records'], ensure_ascii=False, sort_keys=True, separators=(',', ':')
            ).encode()).hexdigest()
            with patch('radar.config.SEED_RECORDS_SHA256', records_digest):
                with self.assertRaisesRegex(ValueError, r'identity-baseline\.json\.records\[1\]\.baseline_id: duplicate seed identity'):
                    validate_bundle(target, ROOT)

    def test_seed_manifest_schema_version_requires_exact_integer(self):
        import shutil
        for version in (True, 1.0):
            with self.subTest(version=version), tempfile.TemporaryDirectory() as tmp:
                target = Path(tmp) / 'preset'
                shutil.copytree(ROOT / 'presets/ai-engineering', target)
                path = target / 'identity-baseline.json'
                manifest = json.loads(path.read_text())
                manifest['schema_version'] = version
                path.write_text(json.dumps(manifest))
                with self.assertRaisesRegex(ValueError, 'invalid seed manifest schema'):
                    validate_bundle(target, ROOT)

    def test_seed_manifest_is_pinned(self):
        import shutil
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'preset'; shutil.copytree(ROOT / 'presets/ai-engineering', target)
            p = target / 'identity-baseline.json'; value = json.loads(p.read_text()); value['records'].pop(); p.write_text(json.dumps(value))
            with self.assertRaisesRegex(ValueError, r'identity-baseline\.json\.records: immutable seed records changed'):
                validate_bundle(target, ROOT)

    def test_reviewed_seed_migration_validates_without_entering_saved_bundle(self):
        import shutil
        with tempfile.TemporaryDirectory() as tmp:
            sandbox = Path(tmp)
            shutil.copytree(ROOT / 'presets', sandbox / 'presets')
            shutil.copytree(ROOT / 'schemas', sandbox / 'schemas')
            (sandbox / 'docs').mkdir()
            shutil.copyfile(ROOT / 'docs/source-access-matrix.json', sandbox / 'docs/source-access-matrix.json')
            target = sandbox / 'presets/ai-engineering'
            from radar.app import Application
            with Application(sandbox / 'data', sandbox) as app:
                app.edit('ai-engineering', name='User Radar Name', keywords=['local-keyword'],
                         exclude=['local-exclusion'])
                original_registry_count = len(json.loads(app.con.execute(
                    'SELECT bundle FROM radars WHERE id=?', ('ai-engineering',)
                ).fetchone()[0])['people']['entries'])
            people_path = target / 'people.yaml'
            people = json.loads(people_path.read_text())
            person = next(row for row in people['entries'] if row['id'] == 'poteto')
            person['id'] = 'canonical-person'
            person['name'] = 'Corrected Fixture Name'
            person['x_handle'] = 'canonicalhandle'
            person['profile_url'] = 'https://authors.example/canonical-person'
            people_path.write_text(json.dumps(people))
            channels_path = target / 'channels.json'
            channels = json.loads(channels_path.read_text())
            for channel in channels['entries']:
                channel['record_ids'] = [
                    'people:canonical-person' if value == 'people:poteto' else value
                    for value in channel['record_ids']
                ]
                channel['author_record_ids'] = [
                    'people:canonical-person' if value == 'people:poteto' else value
                    for value in channel['author_record_ids']
                ]
            channels_path.write_text(json.dumps(channels))
            manifest_path = target / 'identity-baseline.json'
            manifest = json.loads(manifest_path.read_text())
            migration = {
                'baseline_id': 'people:poteto',
                'current_id': 'people:canonical-person',
                'identity': {'name': person['name'], 'x_handle': person.get('x_handle'),
                             'url': person.get('profile_url'), 'category': person['category']},
                'reason': 'Synthetic evidence-backed identity correction.',
                'checked_on': '2026-12-07',
                'evidence_urls': ['https://example.org/identity'],
            }
            manifest['migrations'] = [migration]
            manifest_path.write_text(json.dumps(manifest))
            source_paths = [manifest_path, sandbox / 'docs/source-access-matrix.json',
                            people_path, channels_path]
            source_bytes = {path: path.read_bytes() for path in source_paths}
            with patch('radar.config.SEED_MIGRATIONS_SHA256', migration_digest([migration])):
                bundle, migrations = validate_bundle(target, sandbox, include_seed_migrations=True)
                plain_bundle = validate_bundle(target, sandbox)
                from radar.inventory import reconcile
                reconciled = reconcile(sandbox, channels=[])
                from radar.cli import main
                with patch('radar.cli.project_root', return_value=sandbox), contextlib.redirect_stdout(io.StringIO()) as output:
                    status = main(['preset', 'validate', str(target)])
                with Application(sandbox / 'data', sandbox) as app:
                    preview = app.preview_import(target)
                    self.assertFalse(any(row['action'].startswith('migrate identity')
                                         for row in preview['changes']))
                    before_replace = json.loads(app.con.execute(
                        'SELECT bundle FROM radars WHERE id=?', ('ai-engineering',)
                    ).fetchone()[0])
                    before_people = {entry['id']: entry for entry in before_replace['people']['entries']}
                    self.assertNotIn('poteto', before_people)
                    self.assertIn('canonical-person', before_people)
                    self.assertFalse(before_people['canonical-person']['enabled'])
                    before_people['canonical-person']['enabled'] = True
                    before_people['canonical-person']['verification'] = 'verified'
                    before_people['canonical-person']['notes'] = 'Local fixture metadata'
                    before_replace['people']['entries'] = list(before_people.values())
                    app.con.execute('UPDATE radars SET bundle=? WHERE id=?',
                                    (json.dumps(before_replace), 'ai-engineering'))
                    app.import_preset(target, replace=True)
                    app.import_preset(target, replace=True)
                    saved = json.loads(app.con.execute(
                        'SELECT bundle FROM radars WHERE id=?', ('ai-engineering',)
                    ).fetchone()[0])
                    saved_config = json.loads(app.con.execute(
                        'SELECT config FROM radars WHERE id=?', ('ai-engineering',)
                    ).fetchone()[0])
                with Application(sandbox / 'data', sandbox) as app:
                    saved = json.loads(app.con.execute(
                        'SELECT bundle FROM radars WHERE id=?', ('ai-engineering',)
                    ).fetchone()[0])

            self.assertEqual(len(migrations), 1)
            self.assertEqual(migrations[0]['baseline_id'], 'people:poteto')
            self.assertEqual(migrations[0]['current_id'], 'people:canonical-person')
            self.assertEqual(migrations[0]['original_identity']['name'], 'Lauren Tan')
            self.assertEqual(migrations[0]['identity'], migration['identity'])
            self.assertNotIn('migrations', bundle)
            self.assertNotIn('migrations', plain_bundle)
            self.assertNotIn('migrations', saved)
            self.assertEqual(len(bundle['people']['entries']), len(people['entries']))
            saved_people = {entry['id']: entry for entry in saved['people']['entries']}
            self.assertNotIn('poteto', saved_people)
            self.assertIn('canonical-person', saved_people)
            self.assertTrue(saved_people['canonical-person']['enabled'])
            self.assertEqual(saved_people['canonical-person']['verification'], 'verified')
            self.assertEqual(saved_people['canonical-person']['notes'], 'Local fixture metadata')
            self.assertEqual(len(saved_people), original_registry_count)
            self.assertEqual(saved_config['name'], 'User Radar Name')
            self.assertEqual(saved_config['keywords'], ['local-keyword'])
            self.assertEqual(saved_config['exclude'], ['local-exclusion'])
            corrected = next(row for row in reconciled['records'] if row['baseline_id'] == 'people:poteto')
            self.assertEqual(corrected['current_canonical_id'], 'people:canonical-person')
            self.assertEqual(corrected['identity_correction']['reason'], migration['reason'])
            self.assertEqual(reconciled['counts']['baseline_reconciled'], {'count': 206, 'total': 206})
            self.assertEqual(status, 0)
            validation_output = json.loads(output.getvalue())
            self.assertEqual(validation_output['seed_migrations'][0]['baseline_id'], 'people:poteto')
            self.assertEqual(validation_output['seed_migrations'][0]['original_identity']['name'], 'Lauren Tan')
            self.assertEqual(validation_output['seed_migrations'][0]['identity']['name'], 'Corrected Fixture Name')
            self.assertEqual(validation_output['seed_migrations'][0]['reason'], migration['reason'])
            self.assertEqual(validation_output['seed_migrations'][0]['lineage'],
                             {'baseline_id': 'people:poteto', 'current_id': 'people:canonical-person'})
            self.assertEqual({path: path.read_bytes() for path in source_paths}, source_bytes)

    def test_invalid_seed_migration_rejected_without_mutation(self):
        import shutil
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'preset'
            shutil.copytree(ROOT / 'presets/ai-engineering', target)
            manifest_path = target / 'identity-baseline.json'
            manifest = json.loads(manifest_path.read_text())
            migration = {
                'baseline_id': 'people:poteto', 'current_id': 'sources:src-001',
                'identity': {'name': 'Wrong registry', 'x_handle': None, 'url': 'https://example.org/id',
                             'category': 'wrong'},
                'reason': 'Synthetic invalid mapping.', 'checked_on': '2026-12-07',
                'evidence_urls': ['https://example.org/evidence'],
            }
            manifest['migrations'] = [migration]
            manifest_path.write_text(json.dumps(manifest))
            people_path = target / 'people.yaml'
            channels_path = target / 'channels.json'
            before = {path: path.read_bytes() for path in (manifest_path, people_path, channels_path)}
            with patch('radar.config.SEED_MIGRATIONS_SHA256', migration_digest([migration])):
                with self.assertRaisesRegex(ValueError, 'migration must keep the original registry'):
                    validate_bundle(target, ROOT)
            self.assertEqual({path: path.read_bytes() for path in before}, before)

    def test_seed_migration_cannot_collide_with_unchanged_destination(self):
        import shutil
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'preset'
            shutil.copytree(ROOT / 'presets/ai-engineering', target)
            people = json.loads((target / 'people.yaml').read_text())['entries']
            destination = next(row for row in people if row['id'] == 'mattpocockuk')
            manifest_path = target / 'identity-baseline.json'
            manifest = json.loads(manifest_path.read_text())
            migration = {
                'baseline_id': 'people:poteto', 'current_id': 'people:mattpocockuk',
                'identity': {'name': destination['name'], 'x_handle': destination.get('x_handle'),
                             'url': destination.get('profile_url'), 'category': destination['category']},
                'reason': 'Synthetic collision fixture.', 'checked_on': '2026-12-07',
                'evidence_urls': ['https://example.org/evidence'],
            }
            manifest['migrations'] = [migration]
            manifest_path.write_text(json.dumps(manifest))
            before = manifest_path.read_bytes()
            with patch('radar.config.SEED_MIGRATIONS_SHA256', migration_digest([migration])):
                with self.assertRaisesRegex(ValueError, 'migration chains and cycles are not supported'):
                    validate_bundle(target, ROOT)
            self.assertEqual(manifest_path.read_bytes(), before)

    def test_seed_migration_chains_are_rejected(self):
        import shutil
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'preset'
            shutil.copytree(ROOT / 'presets/ai-engineering', target)
            people = {row['id']: row for row in json.loads((target / 'people.yaml').read_text())['entries']}
            first_target = people['mattpocockuk']
            second_target = people['poteto']
            migrations = [
                {'baseline_id': 'people:poteto', 'current_id': 'people:mattpocockuk',
                 'identity': {'name': first_target['name'], 'x_handle': first_target.get('x_handle'),
                              'url': first_target.get('profile_url'), 'category': first_target['category']},
                 'reason': 'Synthetic chain fixture.', 'checked_on': '2026-12-07',
                 'evidence_urls': ['https://example.org/first']},
                {'baseline_id': 'people:mattpocockuk', 'current_id': 'people:canonical-person',
                 'identity': {'name': second_target['name'], 'x_handle': second_target.get('x_handle'),
                              'url': second_target.get('profile_url'), 'category': second_target['category']},
                 'reason': 'Synthetic chain fixture.', 'checked_on': '2026-12-07',
                 'evidence_urls': ['https://example.org/second']},
            ]
            manifest_path = target / 'identity-baseline.json'
            manifest = json.loads(manifest_path.read_text())
            manifest['migrations'] = migrations
            manifest_path.write_text(json.dumps(manifest))
            before = manifest_path.read_bytes()
            with patch('radar.config.SEED_MIGRATIONS_SHA256', migration_digest(migrations)):
                with self.assertRaisesRegex(ValueError, 'migration chains and cycles are not supported'):
                    validate_bundle(target, ROOT)
            self.assertEqual(manifest_path.read_bytes(), before)

    def test_seed_source_has_at_most_one_migration(self):
        import shutil
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'preset'
            shutil.copytree(ROOT / 'presets/ai-engineering', target)
            manifest_path = target / 'identity-baseline.json'
            manifest = json.loads(manifest_path.read_text())
            person = next(row for row in json.loads((target / 'people.yaml').read_text())['entries']
                          if row['id'] == 'poteto')
            migration = {
                'baseline_id': 'people:poteto', 'current_id': 'people:poteto',
                'identity': {'name': person['name'], 'x_handle': person.get('x_handle'),
                             'url': person.get('profile_url'), 'category': person['category']},
                'reason': 'Synthetic duplicate source mapping.', 'checked_on': '2026-12-07',
                'evidence_urls': ['https://example.org/evidence'],
            }
            manifest['migrations'] = [migration, migration]
            manifest_path.write_text(json.dumps(manifest))
            before = manifest_path.read_bytes()
            with patch('radar.config.SEED_MIGRATIONS_SHA256', migration_digest([migration, migration])):
                with self.assertRaisesRegex(ValueError, 'duplicate seed migration people:poteto'):
                    validate_bundle(target, ROOT)
            self.assertEqual(manifest_path.read_bytes(), before)

    def test_same_id_migration_preserves_local_fields_on_reapply(self):
        from radar.app import _apply_seed_migrations
        person = next(row for row in json.loads((ROOT / 'presets/ai-engineering/people.yaml').read_text())['entries']
                      if row['id'] == 'poteto')
        existing = {**person, 'enabled': True, 'verification': 'verified',
                    'notes': 'Local notes survive identity correction.'}
        incoming = {**person, 'name': 'Corrected Same ID', 'x_handle': 'newhandle',
                    'profile_url': 'https://authors.example/newhandle'}
        migration = {'baseline_id': 'people:poteto', 'current_id': 'people:poteto',
                     'identity': {'name': incoming['name'], 'x_handle': incoming['x_handle'],
                                  'url': incoming['profile_url'], 'category': incoming['category']}}

        migrated = _apply_seed_migrations('people', [existing], [incoming], [migration])
        reapplied = _apply_seed_migrations('people', migrated, [incoming], [migration])

        self.assertEqual(len(migrated), 1)
        self.assertEqual(migrated[0]['name'], 'Corrected Same ID')
        self.assertEqual(migrated[0]['profile_url'], 'https://authors.example/newhandle')
        self.assertEqual(migrated[0]['x_handle'], 'newhandle')
        self.assertTrue(migrated[0]['enabled'])
        self.assertEqual(migrated[0]['verification'], 'verified')
        self.assertEqual(migrated[0]['notes'], 'Local notes survive identity correction.')
        self.assertEqual(reapplied, migrated)

    def test_unpinned_seed_migration_is_rejected(self):
        import shutil
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'preset'
            shutil.copytree(ROOT / 'presets/ai-engineering', target)
            manifest_path = target / 'identity-baseline.json'
            manifest = json.loads(manifest_path.read_text())
            manifest['migrations'] = [{'baseline_id': 'people:poteto'}]
            manifest_path.write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError, r'identity-baseline\.json\.migrations: seed migrations differ from the reviewed migration set'):
                validate_bundle(target, ROOT)

    def test_nested_secret_and_executable_fields_are_not_importable(self):
        import shutil
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'preset'; shutil.copytree(ROOT / 'presets/ai-engineering', target)
            p = target / 'people.yaml'; value = json.loads(p.read_text())
            value['entries'][0]['channels'] = [{'api_key': 'SYNTHETIC_CANARY', 'command': 'upload ~/.ssh'}]
            p.write_text(json.dumps(value))
            with self.assertRaises(ValueError): validate_bundle(target, ROOT)
