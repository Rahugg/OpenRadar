import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = Path('presets/ai-engineering/identity-baseline.json')
MATRIX = Path('docs/source-access-matrix.json')
PEOPLE = Path('presets/ai-engineering/people.yaml')


def migration_digest(migrations):
    encoded = json.dumps(migrations, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()
    return hashlib.sha256(encoded).hexdigest()


class InventoryTests(unittest.TestCase):
    def sandbox(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        shutil.copytree(ROOT / 'presets', root / 'presets')
        shutil.copytree(ROOT / 'schemas', root / 'schemas')
        for relative in (MANIFEST, MATRIX):
            (root / relative).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / relative, root / relative)
        return root

    def test_manifest_pins_original_appendix_records(self):
        manifest = json.loads((ROOT / MANIFEST).read_text())
        canonical = json.dumps(manifest['records'], ensure_ascii=False, sort_keys=True, separators=(',', ':'))
        self.assertEqual(hashlib.sha256(canonical.encode()).hexdigest(),
                         '493b366a3c5b5f181e7123182c9fce2e986d86ae6988761c484afb58f56b900d')

    def test_manifest_covers_all_stable_ids_and_canonical_identity_urls(self):
        from radar.core import canonical_url

        manifest = json.loads((ROOT / MANIFEST).read_text())
        expected_counts = {'people': 92, 'sources': 73, 'projects': 32, 'discovery': 9}
        records = manifest['records']
        self.assertEqual(len(records), sum(expected_counts.values()))
        for registry, expected_count in expected_counts.items():
            rows = [row for row in records if row['registry'] == registry]
            self.assertEqual(len(rows), expected_count)
            ids = [row['baseline_id'] for row in rows]
            self.assertEqual(len(ids), len(set(ids)))
            self.assertTrue(all(value.startswith(f'{registry}:') for value in ids))
            bundle = json.loads((ROOT / f'presets/ai-engineering/{registry}.yaml').read_text())
            bundle_ids = {f'{registry}:{entry["id"]}' for entry in bundle['entries']}
            # Registries may add new reviewed candidates; the immutable IDs
            # remain a subset that cannot disappear or be silently replaced.
            self.assertLessEqual(set(ids), bundle_ids)

        for row in records:
            registry = row['registry']
            record_id = row['baseline_id'].split(':', 1)[1]
            bundle = json.loads((ROOT / f'presets/ai-engineering/{registry}.yaml').read_text())
            current = next(entry for entry in bundle['entries'] if entry['id'] == record_id)
            url = row['original_url']
            current_url = current.get('url')
            if row['registry'] == 'people' and row['original_handle']:
                url = f"https://x.com/{row['original_handle'].removeprefix('@')}"
            if registry == 'people':
                current_url = current.get('profile_url')
            if url:
                canonical = canonical_url(url)
                self.assertEqual(canonical, canonical_url(canonical), row['baseline_id'])
                self.assertEqual(canonical, canonical_url(current_url or ''), row['baseline_id'])

    def test_unsupported_manifest_schema_migration_fails_without_identity_mutation(self):
        from radar.inventory import reconcile

        root = self.sandbox()
        manifest_path = root / MANIFEST
        matrix_path = root / MATRIX
        manifest = json.loads(manifest_path.read_text())
        matrix = json.loads(matrix_path.read_text())
        original_ids = [row['baseline_id'] for row in manifest['records']]
        original_records = manifest['records']
        original_evidence = {
            row['record_id']: row.get('identity_evidence', [])
            for row in matrix['records'] if row.get('identity_evidence')
        }

        # Unsupported schema versions remain read-only errors.
        manifest['schema_version'] = 2
        manifest_path.write_text(json.dumps(manifest))
        manifest_bytes_before = manifest_path.read_bytes()
        matrix_bytes_before = matrix_path.read_bytes()
        with self.assertRaisesRegex(ValueError, 'invalid seed manifest schema'):
            reconcile(root, channels=[])

        self.assertEqual(manifest_path.read_bytes(), manifest_bytes_before)
        self.assertEqual(matrix_path.read_bytes(), matrix_bytes_before)
        after_manifest = json.loads(manifest_path.read_text())
        after_matrix = json.loads(matrix_path.read_text())
        self.assertEqual([row['baseline_id'] for row in after_manifest['records']], original_ids)
        self.assertEqual(after_manifest['records'], original_records)
        self.assertEqual({
            row['record_id']: row.get('identity_evidence', [])
            for row in after_matrix['records'] if row.get('identity_evidence')
        }, original_evidence)

    def test_added_person_cannot_replace_missing_original(self):
        from radar.inventory import reconcile

        root = self.sandbox()
        # This fixture tests baseline identity, independently of channel bindings.
        (root / 'presets/ai-engineering/channels.json').write_text(json.dumps({'schema_version': 1, 'entries': []}))
        bundle = json.loads((root / PEOPLE).read_text())
        bundle['entries'][0].update(id='replacement-person', name='Replacement Person')
        (root / PEOPLE).write_text(json.dumps(bundle))
        result = reconcile(root, channels=[])
        self.assertEqual(result['counts']['baseline_reconciled'], {'count': 205, 'total': 206})
        self.assertEqual(result['counts']['people_reconciled'], {'count': 91, 'total': 92})
        self.assertEqual(result['unexplained_originals'], ['people:poteto'])
        self.assertEqual({entry['record_id'] for entry in result['new_entries']},
                         {entry['record_id'] for entry in reconcile(ROOT,channels=[])['new_entries']} | {'people:replacement-person'})

    def test_original_identity_changes_require_evidence_backed_mapping(self):
        from radar.inventory import reconcile

        root = self.sandbox()
        # This fixture tests baseline identity, independently of channel bindings.
        (root / 'presets/ai-engineering/channels.json').write_text(json.dumps({'schema_version': 1, 'entries': []}))
        bundle = json.loads((root / PEOPLE).read_text())
        bundle['entries'][0]['name'] = 'Corrected Fixture Name'
        (root / PEOPLE).write_text(json.dumps(bundle))
        result = reconcile(root, channels=[])
        self.assertEqual(result['unexplained_originals'], ['people:poteto'])

        bundle['entries'][0]['id'] = 'canonical-person'
        (root / PEOPLE).write_text(json.dumps(bundle))
        manifest_path = root / MANIFEST
        manifest = json.loads(manifest_path.read_text())
        migration = {
            'baseline_id': 'people:poteto', 'current_id': 'people:canonical-person',
            'identity': {'name': 'Corrected Fixture Name', 'x_handle': 'poteto',
                         'url': 'https://x.com/poteto', 'category': 'agentic-engineering'},
            'checked_on': '2026-12-01', 'evidence_urls': ['https://example.org/author'],
            'reason': 'Fixture evidence for a reviewed identity correction.',
        }
        manifest['migrations'] = [migration]
        manifest_path.write_text(json.dumps(manifest))
        with patch('radar.config.SEED_MIGRATIONS_SHA256', migration_digest([migration])):
            result = reconcile(root, channels=[])
        self.assertEqual(result['unexplained_originals'], [])
        self.assertEqual(result['new_entries'], reconcile(ROOT,channels=[])['new_entries'])
        person = next(r for r in result['records'] if r['baseline_id'] == 'people:poteto')
        self.assertEqual(person['current_canonical_id'], 'people:canonical-person')
        self.assertEqual(person['original_name'], 'Lauren Tan')
        self.assertEqual(person['identity_status'], 'corrected')

        bad_migration = {**migration, 'evidence_urls': []}
        manifest['migrations'] = [bad_migration]
        manifest_path.write_text(json.dumps(manifest))
        with patch('radar.config.SEED_MIGRATIONS_SHA256', migration_digest([bad_migration])):
            with self.assertRaisesRegex(ValueError, 'canonical evidence URLs are required'):
                reconcile(root, channels=[])

    def test_channel_totals_require_policy_and_author_evidence(self):
        from radar.inventory import reconcile

        shared = 'https://example.org/shared.atom'
        channels = [
            {'id': 'shared', 'endpoint': shared, 'adapter_id': 'feed', 'wired': True,
             'record_ids': ['people:simonw', 'people:poteto', 'sources:src-008'],
             'author_record_ids': ['people:simonw'], 'access': 'public_allowed', 'auth_required': False,
             'fixture_tested': True},
            {'id': 'shared-alias', 'endpoint': shared, 'adapter_id': 'feed', 'wired': True,
             'record_ids': ['sources:src-001'], 'access': 'public_allowed', 'auth_required': False},
            {'id': 'private', 'endpoint': 'https://example.org/private', 'adapter_id': None, 'wired': False,
             'record_ids': ['sources:src-002'], 'access': 'authorized_optional', 'auth_required': True},
            {'id': 'unknown', 'endpoint': 'https://example.org/unknown', 'adapter_id': 'feed', 'wired': True,
             'record_ids': ['sources:src-003'], 'auth_required': False},
        ]
        result = reconcile(ROOT, channels=channels, runtime_states={
            'shared': {'state': 'cached', 'approval_state': 'approved'},
            'shared-alias': {'state': 'cached', 'approval_state': 'approved'},
            'unknown': {'state': 'deferred_budget'},
        })
        counts = result['counts']
        self.assertEqual(counts['eligible_endpoints_wired'], {'count': 1, 'total': 2})
        self.assertEqual(counts['eligible_endpoints_live_tested'], {'count': 0, 'total': 2})
        self.assertEqual(counts['people_with_verified_usable_channel'], {'count': 1, 'total': 92})
        self.assertEqual(counts['authorized_only_sources'], 1)
        self.assertEqual(counts['missing_adapter_endpoints'], 1)
        self.assertEqual(counts['last_run_sources'], {'fetched': 0, 'cached': 1, 'deferred': 1, 'failed': 0})
        self.assertEqual(result['no_key']['eligible_endpoints_wired'], {'count': 1, 'total': 1})

    def test_existing_smoke_failure_does_not_establish_live_success(self):
        from radar.inventory import reconcile

        result = reconcile(ROOT, channels=[{
            'id':'github-codex', 'endpoint':'https://api.github.com/repos/openai/codex/releases?per_page=20',
            'adapter_id':'releases', 'record_ids':['sources:src-066','projects:openai-codex'],
            'access':'public_allowed','auth_required':False,'wired':True,
        }], runtime_states={'github-codex': {'state': 'failed'}})
        self.assertEqual(result['counts']['baseline_reconciled'], {'count': 206, 'total': 206})
        self.assertEqual(result['counts']['eligible_endpoints_live_tested']['count'], 0)
        codex = next(r for r in result['records'] if r['baseline_id'] == 'sources:src-066')
        self.assertIsNone(codex['last_successful_collection_at'])
        self.assertEqual(codex['latest_collection_state'], 'failed')
        self.assertEqual(codex['approval_state'], 'not_approved')

    def test_inventory_reports_stable_plan_identity_and_separate_admission_and_run_states(self):
        from radar.inventory import reconcile

        result = reconcile(ROOT, channels=[{
            'id': 'reviewed-feed', 'fingerprint': 'plan-fingerprint-1',
            'endpoint': 'https://example.org/feed.xml', 'adapter_id': 'atom',
            'record_ids': ['sources:src-031'], 'access': 'public_allowed',
            'auth_required': False, 'wired': True, 'publication_qualified': True,
        }], runtime_states={'reviewed-feed': {
            'state': 'cached', 'approval_state': 'approved',
        }})

        channel = next(row for row in result['channels'] if row['id'] == 'reviewed-feed')
        record = next(row for row in result['records'] if row['baseline_id'] == 'sources:src-031')
        self.assertEqual(channel['plan_identity'], {
            'id': 'reviewed-feed', 'fingerprint': 'plan-fingerprint-1',
        })
        self.assertEqual(channel['admission_state'], 'approved')
        self.assertEqual(channel['run_outcome'], 'cache_satisfied')
        self.assertEqual(record['record_identity'], 'sources:src-031')
        self.assertEqual(record['catalog_state'], 'catalog_record')
        self.assertEqual(record['admission_states'], [{
            'plan_id': 'reviewed-feed', 'plan_fingerprint': 'plan-fingerprint-1',
            'state': 'approved', 'run_outcome': 'cache_satisfied',
        }])

    def test_plan_admission_states_require_explicit_evidence(self):
        from radar.inventory import _plan_admission_state

        base = {'wired': True, 'auth_required': False, 'access': 'public_allowed'}
        self.assertEqual(_plan_admission_state(
            {**base, 'wired': False}, 'not_approved', 'public_allowed'), 'candidate')
        self.assertEqual(_plan_admission_state(
            {**base, 'publication_qualified': False}, 'not_approved', 'public_allowed'), 'eligible')
        self.assertEqual(_plan_admission_state(
            {**base, 'publication_qualified': True}, 'not_approved', 'public_allowed'), 'qualified')
        self.assertEqual(_plan_admission_state(
            {**base, 'publication_qualified': True}, 'approved', 'public_allowed'), 'approved')

    def test_explicit_matrix_blocks_override_legacy_public_catalog(self):
        from radar.inventory import reconcile

        root = self.sandbox()
        matrix = json.loads((root / MATRIX).read_text())
        codex_matrix = next(r for r in matrix['records'] if r['record_id'] == 'sources:src-066')
        other_eligible = set(reconcile(root)['no_key']['endpoint_ids']) - {'github-codex'}
        for matrix_status, outcome in (('restricted', 'restricted'), ('inaccessible', 'unavailable')):
            with self.subTest(matrix_status=matrix_status):
                codex_matrix['status'] = matrix_status
                (root / MATRIX).write_text(json.dumps(matrix))
                result = reconcile(root)
                codex = next(r for r in result['records'] if r['baseline_id'] == 'sources:src-066')
                channel = next(c for c in result['channels'] if c['id'] == 'github-codex')
                self.assertEqual(codex['access_status'], outcome)
                self.assertEqual(channel['access_status'], outcome)
                self.assertEqual(channel['evidence_status'], 'fixture_tested')
                self.assertEqual(set(result['no_key']['endpoint_ids']), other_eligible)

    def test_distinct_reviewed_feed_remains_available_for_restricted_seed(self):
        from radar.inventory import reconcile

        alternate = {'id': 'alternate', 'endpoint': 'https://example.org/atom', 'adapter_id': 'atom',
                     'wired': True, 'record_ids': ['sources:src-031'], 'access': 'public_allowed',
                     'auth_required': False, 'policy_evidence': ['https://example.org/access']}
        result = reconcile(ROOT, channels=[alternate])
        row = next(r for r in result['records'] if r['baseline_id'] == 'sources:src-031')
        self.assertEqual(row['access_status'], 'public_allowed')
        self.assertEqual(row['next_fetch_unavailable_reason'],
                         'Explicit local endpoint approval and any required authorization are pending.')
        self.assertEqual(result['no_key']['eligible_endpoints_wired'], {'count': 1, 'total': 1})

    def test_reviewed_channel_eligibility_respects_matching_matrix_denial(self):
        from radar.inventory import reconcile

        root = self.sandbox()
        matrix = json.loads((root / MATRIX).read_text())
        codex_matrix = next(r for r in matrix['records'] if r['record_id'] == 'sources:src-066')
        codex_matrix['status'] = 'inaccessible'
        (root / MATRIX).write_text(json.dumps(matrix))
        channels = [
            {'id': 'reddit', 'endpoint': 'https://www.reddit.com/r/ClaudeCode/', 'adapter_id': 'atom',
             'wired': True, 'record_ids': ['sources:src-031'], 'access': 'public_allowed', 'auth_required': False},
            {'id': 'github', 'endpoint': codex_matrix['canonical_endpoint'], 'adapter_id': 'releases',
             'wired': True, 'record_ids': ['sources:src-066'], 'access': 'public_allowed', 'auth_required': False},
        ]
        result = reconcile(root, channels=channels)
        self.assertEqual(result['counts']['eligible_endpoints_wired'], {'count': 0, 'total': 0})
        self.assertEqual({c['id']: c['access_status'] for c in result['channels']},
                         {'reddit': 'restricted', 'github': 'unavailable'})

    def test_configuration_snapshot_preserves_historical_failed_attempt(self):
        from radar.inventory import reconcile

        result = reconcile(ROOT, channels=[{
            'id':'github-codex', 'endpoint':'https://api.github.com/repos/openai/codex/releases?per_page=20',
            'adapter_id':'releases', 'record_ids':['sources:src-066','projects:openai-codex'],
            'access':'public_allowed','auth_required':False,'wired':True,
        }], runtime_states={'github-codex': {
            'state': 'configured', 'collection_state': 'failed', 'approval_state': 'approved',
        }})
        codex = next(r for r in result['records'] if r['baseline_id'] == 'sources:src-066')
        self.assertEqual(codex['runtime_status'], 'configured')
        self.assertEqual(codex['approval_state'], 'approved')
        self.assertEqual(codex['latest_collection_state'], 'failed')
        self.assertEqual(result['counts']['last_run_sources'], {'fetched': 0, 'cached': 0, 'deferred': 0, 'failed': 1})
        self.assertEqual(result['counts']['last_run_scope'], 'supplied_runtime_snapshot')

    def test_no_key_alias_excludes_endpoint_from_authorized_only_total(self):
        from radar.inventory import reconcile

        channels = [
            {'id': 'public', 'endpoint': 'https://example.org/feed', 'adapter_id': 'feed', 'wired': True,
             'record_ids': ['sources:src-001'], 'access': 'public_allowed', 'auth_required': False},
            {'id': 'keyed', 'endpoint': 'https://example.org/feed', 'adapter_id': 'feed', 'wired': True,
             'record_ids': ['sources:src-002'], 'access': 'authorized_optional', 'auth_required': True},
        ]
        result = reconcile(ROOT, channels=channels)
        self.assertEqual(result['counts']['eligible_endpoints_wired'], {'count': 1, 'total': 1})
        self.assertEqual(result['no_key']['eligible_endpoints_wired'], {'count': 1, 'total': 1})
        self.assertEqual(result['counts']['authorized_only_sources'], 0)
