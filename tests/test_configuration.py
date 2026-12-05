import copy
import json
import tempfile
import unittest
from pathlib import Path

from radar.config import validate_bundle, validate_schema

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

    def test_nested_secret_and_executable_fields_are_not_importable(self):
        import shutil
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'preset'; shutil.copytree(ROOT / 'presets/ai-engineering', target)
            p = target / 'people.yaml'; value = json.loads(p.read_text())
            value['entries'][0]['channels'] = [{'api_key': 'SYNTHETIC_CANARY', 'command': 'upload ~/.ssh'}]
            p.write_text(json.dumps(value))
            with self.assertRaises(ValueError): validate_bundle(target, ROOT)
