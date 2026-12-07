import copy
import json
import tempfile
import unittest
from pathlib import Path

from radar.config import validate_bundle, validate_saved_bundle, validate_schema

ROOT = Path(__file__).resolve().parents[1]


class ConfigurationTests(unittest.TestCase):
    def test_full_seed_bundle_uses_runtime_schema(self):
        bundle = validate_bundle(ROOT / 'presets/ai-engineering', ROOT)
        self.assertEqual(len(bundle['people']['entries']), 101)
        self.assertEqual(len(bundle['sources']['entries']), 92)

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
            with self.assertRaisesRegex(ValueError, r'channels\.json: invalid channel configuration: .*unknown channel association'):
                validate_bundle(target, ROOT)

    def test_bundle_rejects_seed_identity_change_or_removal(self):
        import shutil
        for change in ('name', 'remove'):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as tmp:
                target = Path(tmp) / 'preset'; shutil.copytree(ROOT / 'presets/ai-engineering', target)
                p = target / 'people.yaml'; value = json.loads(p.read_text())
                if change == 'name':
                    value['entries'][0]['name'] = 'Changed identity'
                else:
                    value['entries'] = value['entries'][1:]
                p.write_text(json.dumps(value))
                expected = r'identity-baseline\.json: changed baseline identity people:poteto\.name' if change == 'name' else r'identity-baseline\.json: missing baseline identity people:poteto'
                with self.assertRaisesRegex(ValueError, expected): validate_bundle(target, ROOT)

    def test_seed_manifest_is_pinned(self):
        import shutil
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'preset'; shutil.copytree(ROOT / 'presets/ai-engineering', target)
            p = target / 'identity-baseline.json'; value = json.loads(p.read_text()); value['records'].pop(); p.write_text(json.dumps(value))
            with self.assertRaisesRegex(ValueError, r'identity-baseline\.json: immutable seed manifest changed'):
                validate_bundle(target, ROOT)

    def test_nested_secret_and_executable_fields_are_not_importable(self):
        import shutil
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'preset'; shutil.copytree(ROOT / 'presets/ai-engineering', target)
            p = target / 'people.yaml'; value = json.loads(p.read_text())
            value['entries'][0]['channels'] = [{'api_key': 'SYNTHETIC_CANARY', 'command': 'upload ~/.ssh'}]
            p.write_text(json.dumps(value))
            with self.assertRaises(ValueError): validate_bundle(target, ROOT)
