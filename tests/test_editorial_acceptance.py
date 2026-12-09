import hashlib
import json
import unittest
from pathlib import Path

from scripts.accept_editorial import (CORPUS, DIMENSIONS, RUBRIC, digest, validate_corpus,
                                      validate_record, validate_rubric)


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
                'output_sha256': 'sha256:' + hashlib.sha256(
                    f'synthetic-output:{case}'.encode('utf-8')).hexdigest(),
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

    def test_corpus_schema_version_matches_gold_evidence_mapping_contract(self):
        corpus = json.loads(json.dumps(self.corpus))
        corpus['schema_version'] = 1
        self.assertTrue(any('corpus must be version 2' in error
                            for error in validate_corpus(corpus)))

    def test_rubric_matches_weighted_dimensions_anchors_thresholds_and_bounds(self):
        rubric = RUBRIC.read_text()
        self.assertEqual(validate_rubric(rubric), [])
        self.assertTrue(any('source use (10%)' in error for error in
                            validate_rubric(rubric.replace('source use (10%)', 'source use (11%)'))))
        self.assertTrue(any('score anchors 0 through 4' in error for error in
                            validate_rubric(rubric.replace('| 4 | Strong', '| 5 | Strong'))))
        self.assertTrue(any('cold-cache behavior was not tested' in error for error in
                            validate_rubric(rubric.replace('cold-cache behavior was not tested',
                                                            'cold-cache status'))))
        self.assertTrue(any('60 charged attempts total' in error for error in
                            validate_rubric(rubric.replace('per pass, 60\ncharged attempts total',
                                                            'per pass, 61\ncharged attempts total'))))
        self.assertTrue(any('output_sha256' in error for error in
                            validate_rubric(rubric.replace('output_sha256', 'output_hash'))))
        result = validate_record(self.record(), self.corpus,
                                 rubric=rubric.replace('per pass, 60\ncharged attempts total',
                                                        'per pass, 61\ncharged attempts total'))
        self.assertFalse(result['accepted'])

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

        corpus = json.loads(json.dumps(self.corpus))
        del corpus['cases'][0]['evidence'][0]['source']
        self.assertTrue(any('non-empty source names' in error for error in validate_corpus(corpus)))

    def test_gold_details_require_case_local_evidence_annotations(self):
        corpus = json.loads(json.dumps(self.corpus))
        case = corpus['cases'][0]
        case['gold']['evidence_by_detail'] = {
            detail: ['E1'] for detail in case['gold']['must_preserve']
        }
        self.assertEqual(validate_corpus(corpus), [])

        del case['gold']['evidence_by_detail'][case['gold']['must_preserve'][0]]
        errors = validate_corpus(corpus)
        self.assertTrue(any('every must_preserve detail needs evidence annotations' in error
                            for error in errors))

        corpus = json.loads(json.dumps(self.corpus))
        case = corpus['cases'][0]
        case['gold']['evidence_by_detail'] = {
            detail: ['unknown-source'] for detail in case['gold']['must_preserve']
        }
        errors = validate_corpus(corpus)
        self.assertTrue(any('gold evidence IDs must belong to the case' in error
                            for error in errors))

        corpus = json.loads(json.dumps(self.corpus))
        case = corpus['cases'][0]
        case['gold']['evidence_by_detail'] = {
            detail: [] for detail in case['gold']['must_preserve']
        }
        errors = validate_corpus(corpus)
        self.assertTrue(any('non-empty cases need evidence for each gold detail' in error
                            for error in errors))

        corpus = json.loads(json.dumps(self.corpus))
        case = corpus['cases'][0]
        case['gold']['evidence_by_detail'] = {
            item: ['E1', 'E1'] for item in case['gold']['must_preserve']
        }
        errors = validate_corpus(corpus)
        self.assertTrue(any('gold evidence IDs must be unique per detail' in error
                            for error in errors))

        corpus = json.loads(json.dumps(self.corpus))
        empty_case = next(case for case in corpus['cases'] if case['scenario'] == 'empty_period')
        detail = empty_case['gold']['must_preserve'][0]
        empty_case['gold']['evidence_by_detail'][detail] = ['E1']
        errors = validate_corpus(corpus)
        self.assertTrue(any('empty_period gold details cannot cite evidence' in error
                            for error in errors))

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
        gold_entry = next(entry for entry in result['gold_detail_evidence_by_case']
                          if entry['case_id'] == 'direct-claim')
        self.assertEqual(gold_entry['details'][0], {
            'detail': '120 records', 'evidence_ids': ['E1']
        })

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
                'output_sha256': record['reviews']['reviewer_a']['cases']['direct-claim']['output_sha256'],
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
                'output_sha256': record['reviews']['reviewer_a']['cases']['direct-claim']['output_sha256'],
                'scores': [],
                'rationale': 'Malformed score mapping must fail closed.',
            }
        }
        rejected = validate_record(record, self.corpus)
        self.assertFalse(rejected['accepted'])
        self.assertTrue(any('third reviewer scores and rationale required' in error
                            for error in rejected['errors']))

        record = self.record()
        record['reviews']['reviewer_b']['cases']['direct-claim']['scores']['factual_accuracy'] = 2
        record['adjudications'] = {
            'direct-claim': {
                'reviewer_id': 'reviewer_c',
                'output_sha256': record['reviews']['reviewer_a']['cases']['direct-claim']['output_sha256'],
                'scores': {**{dimension: 4 for dimension in DIMENSIONS}, 'private_notes': 4},
                'rationale': 'Extra score fields must fail closed.',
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

    def test_run_record_must_account_for_each_case_attempt(self):
        record = self.record()
        record['unit_attempts'].pop('budget-truncated')
        record['charged_attempts'] = 11
        record['passes'] = [4, 4, 3]
        result = validate_record(record, self.corpus)
        self.assertFalse(result['accepted'])
        self.assertTrue(any('every corpus case' in error for error in result['errors']))

        record = self.record()
        record['unit_attempts']['budget-truncated'] = 0
        record['charged_attempts'] = 11
        record['passes'] = [4, 4, 3]
        result = validate_record(record, self.corpus)
        self.assertFalse(result['accepted'])
        self.assertTrue(any('zero attempts must be listed as incomplete' in error
                            for error in result['errors']))

        record['incomplete_cases'] = ['budget-truncated', 'budget-truncated']
        result = validate_record(record, self.corpus)
        self.assertFalse(result['accepted'])
        self.assertTrue(any('unique list' in error for error in result['errors']))

    def test_adjudicator_must_have_a_distinct_non_empty_anonymized_id(self):
        for adjudicator_id in ('', '   ', ' reviewer_a '):
            with self.subTest(adjudicator_id=adjudicator_id):
                record = self.record()
                record['reviews']['reviewer_b']['cases']['direct-claim']['scores']['factual_accuracy'] = 2
                record['adjudications'] = {
                    'direct-claim': {
                        'reviewer_id': adjudicator_id,
                        'scores': {**{dimension: 4 for dimension in DIMENSIONS}, 'factual_accuracy': 3},
                        'rationale': 'Third reviewer checked the cited evidence.',
                    }
                }
                result = validate_record(record, self.corpus)
                self.assertFalse(result['accepted'])
                self.assertTrue(any('independent third reviewer required' in error
                                    for error in result['errors']))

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

    def test_reviewers_and_adjudicator_must_bind_scores_to_same_output(self):
        record = self.record()
        record['reviews']['reviewer_b']['cases']['direct-claim']['output_sha256'] = 'sha256:' + 'f' * 64
        result = validate_record(record, self.corpus)
        self.assertFalse(result['accepted'])
        self.assertTrue(any('reviewers must score the same output digest' in error
                            for error in result['errors']))

        record = self.record()
        del record['reviews']['reviewer_a']['cases']['direct-claim']['output_sha256']
        result = validate_record(record, self.corpus)
        self.assertFalse(result['accepted'])
        self.assertTrue(any('SHA-256 of the reviewed output is required' in error
                            for error in result['errors']))

        record = self.record()
        record['reviews']['reviewer_b']['cases']['direct-claim']['scores']['factual_accuracy'] = 2
        digest_value = record['reviews']['reviewer_a']['cases']['direct-claim']['output_sha256']
        record['adjudications'] = {
            'direct-claim': {
                'reviewer_id': 'reviewer_c',
                'output_sha256': 'sha256:' + 'f' * 64,
                'scores': {**{dimension: 4 for dimension in DIMENSIONS}, 'factual_accuracy': 3},
                'rationale': 'Third reviewer scored a mismatched candidate.',
            }
        }
        result = validate_record(record, self.corpus)
        self.assertFalse(result['accepted'])
        self.assertTrue(any('adjudicator must score the same output digest' in error
                            for error in result['errors']))

        record['adjudications']['direct-claim']['output_sha256'] = digest_value
        self.assertTrue(validate_record(record, self.corpus)['accepted'])


if __name__ == '__main__':
    unittest.main()
