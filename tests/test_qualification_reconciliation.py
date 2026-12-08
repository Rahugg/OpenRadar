import json
import unittest
from pathlib import Path

from radar.channels import load_publication_qualifications
from radar.qualification_reconciliation import reconcile_source_states


ROOT = Path(__file__).resolve().parents[1]


class QualificationReconciliationTests(unittest.TestCase):
    def test_bundled_receipts_match_exact_plans_and_preserve_every_seed_row(self):
        from radar.inventory import reconcile

        manifest_path = ROOT / 'presets/ai-engineering/identity-baseline.json'
        original_bytes = manifest_path.read_bytes()
        manifest = json.loads(original_bytes)
        result = reconcile(ROOT)
        report = result['source_state_reconciliation']
        by_id = {row['plan_identity']['id']: row for row in report['plans']}
        receipts = load_publication_qualifications(ROOT)

        self.assertEqual(report['seed_record_count'], len(manifest['records']))
        self.assertEqual(report['seed_record_ids'], [row['baseline_id'] for row in manifest['records']])
        self.assertEqual({row['baseline_id'] for row in result['records']},
                         set(report['seed_record_ids']))
        self.assertEqual(manifest_path.read_bytes(), original_bytes)
        self.assertEqual(report['unmatched_receipt_ids'], [])
        self.assertEqual(len(receipts), 29)
        for ident, receipt in receipts.items():
            with self.subTest(source=ident):
                row = by_id[ident]
                self.assertEqual(row['plan_identity']['fingerprint'], receipt['fingerprint'])
                self.assertEqual(row['qualification_state'], 'qualified')
        self.assertEqual(sum(row['qualification_state'] == 'qualified' for row in by_id.values()), 29)
        self.assertEqual(sum(row['qualification_state'] == 'outcome_not_recorded'
                             for row in by_id.values()), 10)
        self.assertEqual(report['qualification_review']['eligible_plan_denominator'], 39)
        self.assertEqual(report['qualification_review']['requests_used'], 64)
        missing = [row for row in by_id.values() if row['qualification_state'] == 'outcome_not_recorded']
        self.assertTrue(all(row['qualification_evidence']['checked_at'] is None for row in missing))

    def test_approval_and_run_snapshots_require_exact_plan_binding(self):
        seed = [{'baseline_id': 'sources:seed-a'}, {'baseline_id': 'people:seed-b'}]
        plans = [
            {'id': 'approved', 'fingerprint': 'fp-a', 'endpoint': 'https://a.example/feed',
             'adapter_id': 'rss', 'record_ids': ['sources:seed-a'], 'wired': True,
             'access': 'public_allowed', 'auth_required': False},
            {'id': 'candidate', 'fingerprint': 'fp-b', 'endpoint': 'https://b.example/feed',
             'adapter_id': 'rss', 'record_ids': [], 'wired': False,
             'access': 'policy_unknown', 'auth_required': None},
            {'id': 'changed', 'fingerprint': 'fp-current', 'endpoint': 'https://changed.example/feed',
             'adapter_id': 'rss', 'record_ids': ['people:seed-b'], 'wired': True,
             'access': 'public_allowed', 'auth_required': False},
            {'id': 'matched', 'fingerprint': 'fp-c', 'endpoint': 'https://c.example/feed',
             'adapter_id': 'rss', 'record_ids': ['people:seed-b'], 'wired': True,
             'access': 'public_allowed', 'auth_required': False},
        ]
        receipt = {'adapter': 'rss', 'reviewed_on': '2026-12-05', 'scope': 'feed only',
                   'access_basis': 'public_allowed',
                   'sample': {'published_at': '2026-12-05T12:00:00+00:00', 'title': 'Sample'}}
        receipts = {'approved': {**receipt, 'fingerprint': 'fp-a', 'endpoint': 'https://a.example/feed'},
                   'changed': {'fingerprint': 'fp-old', 'endpoint': 'https://changed.example/feed',
                               'adapter': 'rss', 'reviewed_on': '2026-12-05'},
                   'matched': {**receipt, 'fingerprint': 'fp-c', 'endpoint': 'https://c.example/feed'}}
        report = reconcile_source_states(seed, plans, receipts,
            approvals={'approved': {'state': 'approved', 'fingerprint': 'old-fingerprint'},
                       'changed': {'state': 'approved', 'fingerprint': 'fp-current'},
                       'matched': {'state': 'approved', 'fingerprint': 'fp-c'},
                       'removed': {'state': 'approved', 'fingerprint': 'old'}},
            run_snapshots={'approved': {'state': 'failed', 'fingerprint': 'fp-a'},
                           'removed': {'state': 'fetched', 'fingerprint': 'old'}})

        rows = {row['plan_identity']['id']: row for row in report['plans']}
        self.assertEqual(rows['approved']['qualification_state'], 'qualified')
        self.assertEqual(rows['approved']['admission_state'], 'approved_unbound')
        self.assertEqual(rows['approved']['approval_binding'], 'unbound')
        self.assertEqual(rows['approved']['run_outcome'], 'unavailable')
        self.assertEqual(rows['approved']['run_binding'], 'matched')
        self.assertEqual(rows['candidate']['admission_state'], 'candidate')
        self.assertEqual(rows['changed']['qualification_state'], 'stale_receipt')
        self.assertEqual(rows['changed']['qualification_evidence']['fingerprint'], 'fp-old')
        self.assertFalse(rows['changed']['qualification_evidence']['matches_current_plan'])
        self.assertEqual(rows['changed']['admission_state'], 'approved_unbound')
        self.assertEqual(rows['changed']['approval_binding'], 'unbound')
        self.assertEqual(rows['matched']['qualification_state'], 'qualified')
        self.assertEqual(rows['matched']['admission_state'], 'approved')
        self.assertEqual(rows['matched']['approval_binding'], 'matched')
        self.assertEqual(report['unmatched_approval_ids'], ['removed'])
        self.assertEqual(report['unmatched_run_snapshot_ids'], ['removed'])
        self.assertEqual(report['seed_record_ids'], ['sources:seed-a', 'people:seed-b'])
        self.assertEqual(seed, [{'baseline_id': 'sources:seed-a'}, {'baseline_id': 'people:seed-b'}])


if __name__ == '__main__':
    unittest.main()
