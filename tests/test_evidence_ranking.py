import unittest
from unittest.mock import patch

from radar.editorial import (
    CATEGORY_LABEL_VERSION, EDITORIAL_PROFILE_VERSION, PRIMARY_CATEGORIES,
    RANKING_SIGNAL_VERSION, fallback_ranking_signals, rank_score, ranking_key, validate_category_assignment,
    validate_editorial_override, validate_story_metadata, category_label,
    claim_status_for_kind, supported_categories,
)


class EvidenceRankingContractTests(unittest.TestCase):
    def test_russian_rendering_preserves_name_date_number_uncertainty_limit_and_citation(self):
        from radar.articles import render_markdown

        source_url = 'https://example.org/lab-report'
        article = {
            'language': 'ru', 'title': 'Выпуск', 'hours': 24,
            'as_of': '2026-12-04T00:00:00Z', 'generated_at': '2026-12-04T00:00:00Z',
            'fixture': True, 'coverage_note': 'Синтетический тест.',
            'material_count': 1, 'sections': [{
                'editorial_category': 'ai_research', 'secondary_tags': [],
                'title': 'Лабораторное исследование',
                'claims': [{'kind': 'claim', 'claim_status': 'experimental_result'}],
                'paragraphs': [
                    'Лаборатория «Север» сообщила 3 декабря 2026 года, что экспериментально проверила 18 из 20 сценариев на одной конфигурации оборудования. Предварительный результат ограничен этой выборкой и не подтверждает перенос на другие условия.'
                ],
                'sources': [{'url': source_url, 'label': 'Лаборатория «Север»'}],
            }],
        }

        rendered = render_markdown(article)

        for preserved in (
            'Лаборатория «Север»', '3 декабря 2026 года', '18 из 20',
            'Предварительный результат', 'ограничен этой выборкой',
            f'[Оригинал: Лаборатория «Север»](<{source_url}>)',
        ):
            with self.subTest(preserved=preserved):
                self.assertIn(preserved, rendered)
        self.assertIn('Результат эксперимента.', rendered)

    def test_profile_versions_and_category_labels_are_explicit(self):
        self.assertEqual(EDITORIAL_PROFILE_VERSION, 'evidence-ranking-2')
        self.assertEqual(RANKING_SIGNAL_VERSION, 'ordinal-0-3-v1')
        self.assertEqual(CATEGORY_LABEL_VERSION, 'ai-editorial-ru-en-v1')
        self.assertEqual(len(PRIMARY_CATEGORIES), 6)
        self.assertEqual(category_label('ai_security'), 'Безопасность ИИ')
        self.assertEqual(category_label('ai_security', 'en'), 'AI security')

    def test_cache_key_includes_editorial_policy_version(self):
        from radar import editions
        evidence = {'E1': {'text': 'Evidence', 'url': 'https://example.org/evidence'}}
        original = editions._cache_key(evidence, 'model@digest', 'ru')
        with patch('radar.editions.EDITORIAL_PROFILE_VERSION', 'evidence-ranking-next'):
            changed = editions._cache_key(evidence, 'model@digest', 'ru')
        self.assertNotEqual(original, changed)

    def test_weighted_score_uses_the_versioned_formula(self):
        signals = {'relevance': 3, 'practical_impact': 2,
                   'evidence_strength': 3, 'novelty': 1}
        self.assertEqual(rank_score(signals), 250)

    def test_uncertainty_caps_evidence_until_resolved(self):
        signals = {'relevance': 1, 'practical_impact': 1,
                   'evidence_strength': 3, 'novelty': 1}
        self.assertEqual(rank_score(signals, claim_statuses=['unconfirmed']), 100)
        self.assertEqual(rank_score(signals, claim_statuses=['observed']), 150)

    def test_unconfirmed_high_engagement_rumor_does_not_outscore_corroborated_fixture(self):
        # Engagement is intentionally fixture metadata, never a ranking input.
        rumor = {
            'title': 'Unconfirmed model capability claim',
            'engagement': 250_000,
            'claim_statuses': ['unconfirmed'],
            'signals': {'relevance': 3, 'practical_impact': 3,
                        'evidence_strength': 3, 'novelty': 3},
        }
        corroborated = {
            'title': 'Independently evaluated model result',
            'claim_statuses': ['observed'],
            'signals': {'relevance': 3, 'practical_impact': 3,
                        'evidence_strength': 3, 'novelty': 2},
        }
        rumor_score = rank_score(rumor['signals'], claim_statuses=rumor['claim_statuses'])
        corroborated_score = rank_score(corroborated['signals'],
                                        claim_statuses=corroborated['claim_statuses'])
        self.assertEqual(rumor_score, 250)  # hundredths; evidence capped at 1
        self.assertGreater(corroborated_score, rumor_score)

    def test_independent_sources_raise_fallback_evidence_but_shared_origin_does_not(self):
        text = 'AI model evaluation tested 20 cases and measured security results.'
        independent = fallback_ranking_signals(text, ['independent_evaluation'], 2,
                                               common_origin=False)
        copied = fallback_ranking_signals(text, ['secondary_reporting'], 2,
                                          common_origin=True)
        self.assertEqual(independent['evidence_strength'], 3)
        self.assertEqual(copied['evidence_strength'], 1)

    def test_bare_release_word_does_not_inflate_fallback_impact_or_novelty(self):
        signals = fallback_ranking_signals('A separate project released a storage change.',
                                           ['other'], 1)
        self.assertEqual((signals['practical_impact'], signals['novelty']), (1, 1))

    def test_score_signals_reject_unknown_keys_ranges_and_booleans(self):
        valid = {'relevance': 1, 'practical_impact': 1,
                 'evidence_strength': 1, 'novelty': 1}
        with self.assertRaises(ValueError):
            rank_score({**valid, 'engagement': 3})
        with self.assertRaises(ValueError):
            rank_score({**valid, 'novelty': 4})
        with self.assertRaises(ValueError):
            rank_score({**valid, 'novelty': True})
        with self.assertRaises(ValueError):
            rank_score(valid, claim_statuses=['rumor'])

    def test_ties_use_strength_then_utc_publication_time_then_identity(self):
        signals = {'relevance': 2, 'practical_impact': 2,
                   'evidence_strength': 2, 'novelty': 1}
        early = ranking_key(signals, publication_time='2026-12-01T00:00:00+03:00',
                            story_identity='b')
        late = ranking_key(signals, publication_time='2026-12-01T00:00:00Z',
                           story_identity='a')
        self.assertLess(early, late)
        tie_a = ranking_key(signals, publication_time='2026-12-01T00:00:00Z', story_identity='a')
        tie_b = ranking_key(signals, publication_time='2026-12-01T00:00:00Z', story_identity='b')
        self.assertLess(tie_a, tie_b)

    def test_mathematically_equal_scores_use_time_before_identity_without_float_drift(self):
        impact = {'relevance': 0, 'practical_impact': 1,
                  'evidence_strength': 0, 'novelty': 0}
        novelty = {'relevance': 0, 'practical_impact': 0,
                   'evidence_strength': 0, 'novelty': 3}
        self.assertEqual(rank_score(impact), 30)
        self.assertEqual(rank_score(novelty), 30)
        later_but_small_id = ranking_key(impact, publication_time='2026-12-01T00:00:01Z',
                                         story_identity='a')
        earlier = ranking_key(novelty, publication_time='2026-12-01T00:00:00Z',
                              story_identity='z')
        self.assertLess(earlier, later_but_small_id)

    def test_publication_time_must_have_timezone(self):
        with self.assertRaises(ValueError):
            ranking_key({'relevance': 0, 'practical_impact': 0,
                         'evidence_strength': 0, 'novelty': 0},
                        publication_time='2026-12-01T00:00:00', story_identity='story-a')

    def test_editorial_override_needs_bounded_reason_and_visible_explanation(self):
        self.assertEqual(validate_editorial_override('coverage_balance', 'Include another supported topic.'),
                         {'reason': 'coverage_balance', 'explanation': 'Include another supported topic.'})
        for reason, explanation in [('engagement', 'Popular story'), ('urgency', ''),
                                    ('urgency', 'x' * 241)]:
            with self.subTest(reason=reason, explanation=explanation[:20]):
                with self.assertRaises(ValueError):
                    validate_editorial_override(reason, explanation)

    def test_model_cannot_set_editorial_override_but_trusted_input_can(self):
        import json
        from radar import editions

        evidence = {'E1': {'text': 'The team tested 12 examples.',
                           'url': 'https://example.org/report', 'published_at': '2026-12-03T04:00:00+00:00',
                           'kind': 'original_research'}}
        raw = json.dumps({'category': 'research', 'paragraphs': [
            {'text': 'Команда проверила 12 примеров.', 'kind': 'claim', 'evidence_ids': ['E1']}
        ], 'claims': [{'text': 'Команда проверила 12 примеров.', 'kind': 'claim', 'evidence_ids': ['E1']}],
            'limitations': [], 'unknowns': [],
            'editorial_override': {'reason': 'urgency', 'explanation': 'Model says urgent.'}})
        with self.assertRaises(ValueError):
            editions._validate(raw, evidence, 'ru', 'story')

        without_model_override = json.dumps({'category': 'research', 'paragraphs': [
            {'text': 'Команда проверила 12 примеров.', 'kind': 'claim', 'evidence_ids': ['E1']}
        ], 'claims': [{'text': 'Команда проверила 12 примеров.', 'kind': 'claim', 'evidence_ids': ['E1']}],
            'limitations': [], 'unknowns': []})
        checked = editions._validate(
            without_model_override, evidence, 'ru', 'story',
            trusted_editorial_override={'reason': 'urgency', 'explanation': 'Проверенный срок.'},
        )
        self.assertEqual(checked['editorial_override'],
                         {'reason': 'urgency', 'explanation': 'Проверенный срок.'})

    def test_story_role_and_claim_status_reference_frozen_ids(self):
        self.assertEqual(
            validate_story_metadata('original_research', 'experimental_result',
                                    ['source-1'], ['evidence-1'],
                                    allowed_source_ids={'source-1'},
                                    allowed_evidence_ids={'evidence-1'}),
            {'source_role': 'original_research', 'claim_status': 'experimental_result',
             'source_ids': ('source-1',), 'evidence_ids': ('evidence-1',)},
        )
        for role, status, source_ids, evidence_ids in (
            ('invented_role', 'observed', ['source-1'], ['evidence-1']),
            ('original_research', 'invented_status', ['source-1'], ['evidence-1']),
            ('original_research', 'observed', ['unfrozen'], ['evidence-1']),
            ('original_research', 'observed', ['source-1'], ['unfrozen']),
        ):
            with self.subTest(role=role, status=status, source_ids=source_ids, evidence_ids=evidence_ids):
                with self.assertRaises(ValueError):
                    validate_story_metadata(role, status, source_ids, evidence_ids,
                                            allowed_source_ids={'source-1'},
                                            allowed_evidence_ids={'evidence-1'})

    def test_experimental_findings_keep_conditions_as_experimental(self):
        self.assertEqual(
            claim_status_for_kind('sourced_fact',
                                  'The model completed 18 tasks using a 16 GB GPU.',
                                  'In an experiment with a 16 GB GPU and a 20 task test set.'),
            'experimental_result',
        )

    def test_empty_category_evidence_uses_explicit_other_bucket(self):
        self.assertEqual(supported_categories(''), frozenset({'other_development'}))

    def test_expert_opinion_requires_opinion_text_and_practitioner_source(self):
        self.assertIn('expert_opinion', supported_categories(
            'In my view, this evaluation method misses important cases.',
            ['practitioner_analysis']))
        self.assertNotIn('expert_opinion', supported_categories(
            'The evaluation method processed 20 cases.', ['practitioner_analysis']))
        self.assertNotIn('expert_opinion', supported_categories(
            'In my view, this evaluation method misses important cases.', ['other']))

    def test_category_requires_one_supported_primary_and_unique_supported_tags(self):
        result = validate_category_assignment('ai_security', ['ai_engineering'],
                                              {'ai_security', 'ai_engineering'})
        self.assertEqual(result, {'primary': 'ai_security', 'secondary': ('ai_engineering',)})
        for primary, tags, support in (
            ('ai_research', [], {'ai_security'}),
            ('ai_security', ['ai_tools'], {'ai_security'}),
            ('ai_security', ['ai_security'], {'ai_security'}),
            ('ai_security', ['ai_tools', 'ai_tools'], {'ai_security', 'ai_tools'}),
        ):
            with self.subTest(primary=primary, tags=tags):
                with self.assertRaises(ValueError):
                    validate_category_assignment(primary, tags, support)


if __name__ == '__main__':
    unittest.main()
