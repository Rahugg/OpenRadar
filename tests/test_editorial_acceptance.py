import json
import unittest
from pathlib import Path

from scripts.accept_editorial import (CORPUS, DIMENSIONS, digest, validate_corpus,
                                      validate_record)


class EditorialAcceptanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.corpus = json.loads(CORPUS.read_text())
        cls.case_ids = {case['id'] for case in cls.corpus['cases']}

    def record(self):
        checks = {
            'claim_evidence_valid': True,
            'citation_membership_valid': True,
            'omission_accounted': True,
            'language_format_valid': True,
            'within_output_bounds': True,
        }
        review = {
            case: {
                'scores': {dimension: 4 for dimension in DIMENSIONS},
                'materially_false_or_reversed': False,
                'fabricated_citation': False,
                'unaccounted_relevant_input': False,
                'contract': {
                    **checks,
                    'claims': ([{'claim_id': f'C{index + 1}',
                                 'evidence_ids': [item['id']], 'supported': True}
                                for index, item in enumerate(
                                    next(item for item in self.corpus['cases']
                                         if item['id'] == case)['evidence'])]),
                    'citation_evidence_ids': [item['id'] for item in
                                              next(item for item in self.corpus['cases']
                                                   if item['id'] == case)['evidence']],
                    'input_dispositions': {
                        item['id']: ('unavailable' if item['id'] == 'E2' and case == 'budget-truncated'
                                     else 'used')
                        for item in next(item for item in self.corpus['cases']
                                         if item['id'] == case)['evidence']
                    },
                },
                'rationale': 'All gold details preserved with supported evidence.',
            }
            for case in self.case_ids
        }
        return {
            'schema_version': 1,
            'code_revision': 'a' * 40,
            'profile_version': 'profile-v1/schema-v1',
            'model': {'name': 'synthetic-model', 'digest': 'sha256:' + 'b' * 64,
                      'provider': 'local'},
            'corpus_digest': digest(self.corpus),
            'reporting_language': 'ru',
            'started_at': '2026-12-06T00:00:00Z',
            'run_authorized': True,
            'charged_attempts': 12,
            'passes': [4, 4, 4],
            'unit_attempts': {case: 1 for case in self.case_ids},
            'elapsed_seconds': 120,
            'failures': [],
            'incomplete_cases': [],
            'reviews': {
                'reviewer_a': {'reviewer_id': 'reviewer_a',
                               'cases': json.loads(json.dumps(review))},
                'reviewer_b': {'reviewer_id': 'reviewer_b',
                               'cases': json.loads(json.dumps(review))},
            },
            'adjudications': {},
        }

    def test_publication_safe_corpus_covers_all_required_scenarios(self):
        self.assertEqual(validate_corpus(self.corpus), [])
        self.assertEqual(len(self.case_ids), 12)
        self.assertTrue(all(case['evidence'] or case.get('empty_period')
                            for case in self.corpus['cases']))

    def test_missing_corpus_scenario_fails_closed(self):
        corpus = json.loads(json.dumps(self.corpus))
        corpus['cases'].pop()
        self.assertTrue(validate_corpus(corpus))

    def test_corpus_rejects_duplicate_evidence_ids_and_malformed_gold(self):
        corpus = json.loads(json.dumps(self.corpus))
        corpus['cases'][1]['evidence'][1]['id'] = corpus['cases'][1]['evidence'][0]['id']
        self.assertTrue(any('evidence IDs must be unique' in error
                            for error in validate_corpus(corpus)))

        corpus = json.loads(json.dumps(self.corpus))
        corpus['cases'][0]['gold']['must_preserve'] = 'not a list'
        self.assertTrue(any('gold must list' in error for error in validate_corpus(corpus)))

    def test_empty_period_case_is_explicit_and_contains_no_evidence(self):
        corpus = json.loads(json.dumps(self.corpus))
        empty_case = next(case for case in corpus['cases'] if case['scenario'] == 'empty_period')
        empty_case['evidence'].append({'id': 'E1', 'source': 'Synthetic', 'text': 'A post.'})
        self.assertTrue(any('empty_period case cannot contain evidence' in error
                            for error in validate_corpus(corpus)))

    def test_acceptance_requires_complete_review_and_all_hard_gates(self):
        result = validate_record(self.record(), self.corpus, 'a' * 40)
        self.assertTrue(result['accepted'], result['errors'])
        self.assertEqual(result['weighted_mean'], 4.0)
        self.assertEqual(result['adjudication_required'], [])
        claim_entry = next(entry for entry in result['claim_support_by_review']
                           if entry['reviewer'] == 'reviewer_a' and entry['case_id'] == 'direct-claim')
        self.assertEqual(claim_entry['claims'], [
            {'claim_id': 'C1', 'evidence_ids': ['E1'], 'supported': True}
        ])

        record = self.record()
        record['reviews']['reviewer_a']['cases']['direct-claim']['fabricated_citation'] = True
        rejected = validate_record(record, self.corpus)
        self.assertFalse(rejected['accepted'])

    def test_over_one_point_disagreement_requires_independent_adjudication(self):
        record = self.record()
        record['reviews']['reviewer_b']['cases']['direct-claim']['scores']['factual_accuracy'] = 2
        rejected = validate_record(record, self.corpus)
        self.assertIn('direct-claim', rejected['adjudication_required'])
        record['adjudications'] = {
            'direct-claim': {
                'reviewer_id': 'reviewer_c',
                'scores': {**{dimension: 4 for dimension in DIMENSIONS}, 'factual_accuracy': 3},
                'rationale': 'Third reviewer checked the cited evidence.',
            }
        }
        accepted = validate_record(record, self.corpus)
        self.assertTrue(accepted['accepted'], accepted['errors'])

    def test_malformed_review_and_adjudication_scores_fail_closed(self):
        record = self.record()
        record['reviews']['reviewer_a']['cases']['direct-claim']['scores'] = []
        rejected = validate_record(record, self.corpus)
        self.assertFalse(rejected['accepted'])
        self.assertTrue(any('six integer 0..4 scores required' in error
                            for error in rejected['errors']))

        record = self.record()
        record['reviews']['reviewer_b']['cases']['direct-claim']['scores']['factual_accuracy'] = 2
        record['adjudications'] = {
            'direct-claim': {
                'reviewer_id': 'reviewer_c',
                'scores': [],
                'rationale': 'Malformed score mapping must fail closed.',
            }
        }
        rejected = validate_record(record, self.corpus)
        self.assertFalse(rejected['accepted'])
        self.assertTrue(any('third reviewer scores and rationale required' in error
                            for error in rejected['errors']))

    def test_budget_incomplete_and_private_payloads_cannot_pass(self):
        record = self.record()
        record['passes'] = [5, 3, 4]
        self.assertFalse(validate_record(record, self.corpus)['accepted'])

        record = self.record()
        record['incomplete_cases'] = ['budget-truncated']
        self.assertFalse(validate_record(record, self.corpus)['accepted'])

        record = self.record()
        record['private_report'] = 'private contents'
        self.assertFalse(validate_record(record, self.corpus)['accepted'])

    def test_claim_evidence_must_belong_to_the_annotated_case(self):
        record = self.record()
        contract = record['reviews']['reviewer_a']['cases']['direct-claim']['contract']
        contract['claims'][0]['evidence_ids'] = ['unknown-source']
        self.assertFalse(validate_record(record, self.corpus)['accepted'])

    def test_each_annotated_input_needs_a_disposition(self):
        record = self.record()
        contract = record['reviews']['reviewer_a']['cases']['contradiction']['contract']
        del contract['input_dispositions']['E2']
        self.assertFalse(validate_record(record, self.corpus)['accepted'])

    def test_model_identity_requires_provider_and_sha256_digest(self):
        record = self.record()
        record['model']['provider'] = None
        self.assertFalse(validate_record(record, self.corpus)['accepted'])

        record = self.record()
        record['model']['digest'] = 'not-a-digest'
        self.assertFalse(validate_record(record, self.corpus)['accepted'])

    def test_started_at_must_be_iso8601_with_timezone(self):
        record = self.record()
        record['started_at'] = 'not-a-date'
        result = validate_record(record, self.corpus)
        self.assertFalse(result['accepted'])
        self.assertIn('started_at must be a valid ISO 8601 timestamp', result['errors'])

        record = self.record()
        record['started_at'] = '2026-12-06T00:00:00'
        result = validate_record(record, self.corpus)
        self.assertFalse(result['accepted'])
        self.assertIn('started_at must include a timezone', result['errors'])

    def test_reviewer_ids_must_be_distinct(self):
        record = self.record()
        record['reviews']['reviewer_b']['reviewer_id'] = 'reviewer_a'
        self.assertFalse(validate_record(record, self.corpus)['accepted'])


if __name__ == '__main__':
    unittest.main()
