import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from radar import editions
from radar.core import Item
from radar.newspaper import AnalysisPending


def material(name, description=None):
    return Item(
        'fixture', f'https://example.org/{name}', f'Fixture {name}',
        published_at='2026-12-03T04:00:00+00:00', author='Synthetic Author',
        external_id=f'fixture:{name}',
        description=description if description is not None else f'{name}: The team tested 12 examples.',
        channel_provenance=(('fixture', 'record', True),),
    )


def answer(evidence, text='Команда проверила 12 примеров.'):
    return {
        'category': 'research',
        'paragraphs': [{'text': text, 'kind': 'claim', 'evidence_ids': list(evidence)}],
        'claims': [{'text': text, 'kind': 'claim', 'evidence_ids': list(evidence)}],
        'limitations': [],
        'unknowns': [],
    }


class EditionTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / 'synthetic.sqlite3'
        self.con = sqlite3.connect(self.path)
        self.addCleanup(lambda: self.con.close())
        self.clock = 1000.0
        self.calls = []

    def restart(self):
        self.con.close()
        self.con = sqlite3.connect(self.path)

    def freeze(self, *items, **options):
        return editions.freeze(self.con, 'job', radar='fixture', period='primary',
                               language='ru', items=items, now=lambda: self.clock, **options)

    def analyze(self, run=None, **options):
        return editions.analyze(self.con, 'job', model=options.pop('model', 'fixture@digest'),
                                period='primary', language='ru', run=run or self.run_model,
                                now=lambda: self.clock, **options)

    def run_model(self, prompt, schema, timeout):
        data = json.loads(prompt.split('\n', 1)[1])
        self.calls.append(data)
        return json.dumps(answer(data['evidence']))

    def test_corpus_is_immutable_across_restart(self):
        item = material('original')
        with self.con:
            self.con.execute('CREATE TABLE approvals (value TEXT)')
            self.con.execute('INSERT INTO approvals VALUES (?)', ('unchanged',))
        collection = {'outcomes': [{'state': 'cached'}]}
        first = self.freeze(item, collection=collection, approvals=[['fixture', 'original']], window_end=900)
        collection['outcomes'][0]['state'] = 'changed'
        self.clock += 100
        self.restart()
        second = self.freeze(replace(item, description='Changed text'), collection=collection,
                             approvals=[['fixture', 'changed']], window_end=999)
        self.assertEqual(second['items'], [item])
        self.assertEqual(second['collection'], {'outcomes': [{'state': 'cached'}]})
        self.assertEqual(second['approvals'], [['fixture', 'original']])
        self.assertEqual(second['window_end'], 900)
        self.assertEqual(second['corpus_hash'], first['corpus_hash'])
        self.assertEqual(second['started_at'], 1000)
        self.assertEqual(second['deadline'], 4600)
        self.assertEqual(self.con.execute('SELECT value FROM approvals').fetchone(), ('unchanged',))

    def test_explicit_publication_reference_produces_stable_story_identity(self):
        first = material('origin', 'The team tested 12 examples.')
        second = material('report', f'The team tested 12 examples. {first.url}')
        units, _ = editions._plan([first, second])
        reordered, _ = editions._plan([second, first])
        self.assertEqual(len(units), 1)
        self.assertEqual(units[0].story_id, reordered[0].story_id)
        self.assertEqual(units[0].key, reordered[0].key)
        relations = {row['url']: row for row in units[0].source_relations}
        self.assertEqual(relations[first.url]['relation'], 'origin')
        self.assertEqual(relations[second.url]['relation'], 'secondary_report')
        self.assertTrue(relations[first.url]['common_origin'])

    def test_frozen_reference_edges_group_before_analysis_without_extra_calls(self):
        origin = material('frozen-origin',
                          'Acme tested Atlas in Paris on October 12, according to the original report.')
        report = material('frozen-report',
                          f'Acme tested Atlas in Paris on October 12, a follow-up report. {origin.url}')
        paris = Item('fixture', 'https://example.org/atlas-paris', 'Atlas launch in Paris',
                     published_at='2026-12-03T04:00:00+00:00', external_id='fixture:paris',
                     description='Acme launched Atlas in Paris on October 12 after its review.')
        rome = Item('fixture', 'https://example.org/atlas-rome', 'Atlas launch in Paris',
                    published_at='2026-12-03T04:00:00+00:00', external_id='fixture:rome',
                    description='Beta launched Atlas in Rome on October 14 after a separate review.')

        frozen = self.freeze(origin, report, paris, rome)
        units, _ = editions._plan(frozen['items'], frozen['event_candidates'])
        self.assertEqual(len(units), 3)
        from radar.events import event_candidates
        reversed_items = list(reversed(frozen['items']))
        reversed_units, _ = editions._plan(reversed_items, event_candidates(reversed_items))
        self.assertEqual({unit.story_id for unit in units},
                         {unit.story_id for unit in reversed_units})
        linked = next(unit for unit in units if unit.related_materials == 2)
        relations = {row['url']: row for row in linked.source_relations}
        self.assertEqual(relations[origin.url]['relation'], 'origin')
        self.assertEqual(relations[report.url]['relation'], 'secondary_report')
        self.assertEqual(self.calls, [])

    def test_canonical_url_variants_group_before_model_proposal(self):
        first = Item('fixture', 'https://EXAMPLE.org:443/atlas#overview',
                     'Atlas evaluation', published_at='2026-12-03T04:00:00+00:00',
                     external_id='feed:one', description='The team tested 12 Atlas examples.')
        second = Item('fixture', 'https://example.org/atlas',
                      'Atlas evaluation update', published_at='2026-12-03T04:00:00+00:00',
                      external_id='feed:two', description='The team tested 12 Atlas examples.')
        self.assertEqual(first.url, second.url)
        self.assertEqual(first.identity, second.identity)

        units, _ = editions._plan([first, second])
        reordered, _ = editions._plan([second, first])
        self.assertEqual(len(units), 1)
        self.assertEqual(units[0].related_materials, 1)
        self.assertEqual(units[0].story_id, reordered[0].story_id)
        self.assertEqual(units[0].key, reordered[0].key)

        self.freeze(first, second)
        report = self.analyze()
        self.assertEqual(len(report['sections']), 1)
        self.assertEqual([call['phase'] for call in self.calls], ['story', 'overview'])
        self.assertEqual({source['url'] for source in report['sections'][0]['sources']},
                         {'https://example.org/atlas'})

    def test_story_identity_changes_when_frozen_evidence_changes(self):
        original = material('one', 'The team tested 12 examples.')
        changed = material('one', 'The team tested 12 examples. A second result was recorded.')
        before, _ = editions._plan([original])
        after, _ = editions._plan([changed])
        self.assertNotEqual(before[0].story_id, after[0].story_id)

    def test_similar_titles_without_reference_remain_separate(self):
        first = material('launch-1', 'The team tested 12 examples in the first release.')
        second = Item('fixture', 'https://example.org/launch-2', first.title,
                      description='The team tested 12 examples in the second release.',
                      external_id='fixture:launch-2')
        self.assertEqual(len(editions._groups([first, second])), 2)

    def test_conflicting_event_facts_keep_same_title_publications_separate(self):
        title = 'Atlas launch update'
        first = Item('fixture', 'https://example.org/launch-paris', title,
                     description='Acme launched Atlas in Paris on October 12.')
        second = Item('fixture', 'https://example.org/launch-rome', title,
                      description='Beta withdrew Atlas in Rome on October 14.')
        self.assertEqual(len(editions._groups([first, second])), 2)

    def test_same_event_without_supported_independence_stays_unknown(self):
        first = material('confirmation-one', 'Acme launched Atlas in Paris on October 12, according to officials.')
        second = material('confirmation-two', 'Acme launched Atlas in Paris on October 12, the company said.')
        units, _ = editions._plan([first, second])
        self.assertEqual(len(units), 2)
        relations = [row for unit in units for row in unit.source_relations]
        self.assertEqual({row['relation'] for row in relations}, {'unknown'})
        self.assertTrue(all(not row['common_origin'] for row in relations))

    def test_explicit_independent_evaluation_metadata_is_not_common_origin(self):
        origin = material('origin', 'The company announced an Atlas launch.')
        analysis = Item('fixture', 'https://metr.org/research/atlas-evaluation',
                        'Atlas evaluation',
                        description=f'An independent test evaluated Atlas. {origin.url}')
        units, _ = editions._plan([origin, analysis])
        self.assertEqual(len(units), 1)
        relations = {row['url']: row for row in units[0].source_relations}
        self.assertEqual(relations[analysis.url]['relation'], 'independent_analysis')
        self.assertFalse(relations[analysis.url]['common_origin'])
        self.assertFalse(relations[origin.url]['common_origin'])

    def test_merge_proposal_requires_two_attributes_grounded_in_both_materials(self):
        first = material('event-left', 'Acme launched Atlas in Paris on October 12 during its release.')
        second = material('event-right', 'Acme launched Atlas in Paris on October 12, according to a review.')
        evidence = {
            'L1': {'material_identity': first.identity, 'text': first.description},
            'R1': {'material_identity': second.identity, 'text': second.description},
        }
        proposal = {'matches': [
            {'attribute': 'actor', 'value': 'Acme', 'left_evidence_id': 'L1', 'right_evidence_id': 'R1'},
            {'attribute': 'action', 'value': 'launched', 'left_evidence_id': 'L1', 'right_evidence_id': 'R1'},
        ]}
        self.assertEqual(editions._validate_merge_proposal(
            proposal, evidence, first.identity, second.identity), (True, None))

    def test_merge_proposal_rejects_evidence_ids_from_only_one_material(self):
        first = material('event-left', 'Acme launched Atlas in Paris on October 12.')
        second = material('event-right', 'Acme launched Atlas in Paris on October 12.')
        evidence = {
            'L1': {'material_identity': first.identity, 'text': first.description},
            'R1': {'material_identity': second.identity, 'text': second.description},
        }
        proposal = {'matches': [
            {'attribute': 'actor', 'value': 'Acme', 'left_evidence_id': 'L1', 'right_evidence_id': 'L1'},
            {'attribute': 'action', 'value': 'launched', 'left_evidence_id': 'L1', 'right_evidence_id': 'L1'},
        ]}

        accepted, reason = editions._validate_merge_proposal(
            proposal, evidence, first.identity, second.identity)

        self.assertFalse(accepted)
        self.assertEqual(reason, 'merge_requires_two_evidence_backed_attributes')

    def test_merge_proposal_rejects_titles_missing_ids_and_unsupported_attributes(self):
        first = Item('fixture', 'https://example.org/event-left',
                     'Acme launched Atlas in Paris on October 12.',
                     description='Read more about our new project.')
        second = Item('fixture', 'https://example.org/event-right',
                      'Acme launched Atlas in Paris on October 12.',
                      description='Read more about our new project.')
        evidence = {
            'L1': {'material_identity': first.identity, 'text': first.description},
            'R1': {'material_identity': second.identity, 'text': second.description},
        }
        title_only = {'matches': [
            {'attribute': 'actor', 'value': 'Acme', 'left_evidence_id': 'L1', 'right_evidence_id': 'R1'},
            {'attribute': 'action', 'value': 'launched', 'left_evidence_id': 'L1', 'right_evidence_id': 'R1'},
        ]}
        unsupported = {'matches': [
            {'attribute': 'actor', 'value': 'Acme', 'left_evidence_id': 'L1', 'right_evidence_id': 'R1'},
            {'attribute': 'event_window', 'value': 'October 14', 'left_evidence_id': 'L1', 'right_evidence_id': 'R1'},
        ]}
        for proposal in (title_only, unsupported, {'matches': []}):
            with self.subTest(proposal=proposal):
                accepted, reason = editions._validate_merge_proposal(
                    proposal, evidence, first.identity, second.identity)
                self.assertFalse(accepted)
                self.assertEqual(reason, 'merge_requires_two_evidence_backed_attributes')

    def test_merge_proposal_rejects_malformed_evidence_without_raising(self):
        proposal = {'matches': [
            {'attribute': 'actor', 'value': 'Acme', 'left_evidence_id': 'L1', 'right_evidence_id': 'R1'},
            {'attribute': 'action', 'value': 'launched', 'left_evidence_id': 'L1', 'right_evidence_id': 'R1'},
        ]}
        malformed = (
            None,
            {'L1': None, 'R1': {'material_identity': 'right', 'text': 'Acme launched'}},
            {'L1': {'material_identity': 'left', 'text': []},
             'R1': {'material_identity': 'right', 'text': 'Acme launched'}},
        )
        for evidence in malformed:
            with self.subTest(evidence=evidence):
                accepted, reason = editions._validate_merge_proposal(proposal, evidence, 'left', 'right')
                self.assertFalse(accepted)
                self.assertIn(reason, ('invalid_merge_proposal',
                                       'merge_requires_two_evidence_backed_attributes'))

    def test_duplicate_input_does_not_duplicate_evidence_or_story_identity(self):
        item = material('duplicate')
        units, _ = editions._plan([item, item])
        self.assertEqual(len(units), 1)
        self.assertEqual(units[0].related_materials, 1)
        self.assertEqual(len(editions._evidence([item, item], units[0])), 1)

    def test_common_origin_is_not_independent_confirmation(self):
        origin = material('origin', 'The team tested 12 examples.')
        copy = material('copy', f'The team tested 12 examples. {origin.url}')
        self.freeze(origin, copy)
        report = self.analyze()
        self.assertEqual(len(report['sections']), 1)
        story = report['sections'][0]
        self.assertTrue(story['common_origin'])
        self.assertEqual(story['independence'], 'shared_text_not_independent_confirmation')
        self.assertEqual({source['relation'] for source in story['sources']}, {'origin', 'secondary_report'})
        self.assertEqual(story['category'], 'research')
        self.assertEqual(story['secondary_tags'], [])
        self.assertEqual([call['phase'] for call in self.calls], ['story', 'overview'])

    def test_cross_job_cache_revalidates_raw_contradiction_citations(self):
        first = material('event-a', 'Компания запустила Atlas.')
        second = material('event-b', f'Компания не запускала Atlas. {first.url}')
        original_evidence = editions._evidence

        def event_evidence(items, unit):
            evidence = original_evidence(items, unit)
            for value in evidence.values():
                value['event_context'] = {'event_id': 'event-fixture'}
            return evidence

        story_text = 'Компания запустила Atlas, но другая публикация сообщает, что компания не запускала Atlas.'

        def run(prompt, schema, timeout):
            request = json.loads(prompt.split('\n', 1)[1])
            self.calls.append(request)
            response = answer(request['evidence'], story_text)
            if request['phase'] == 'story':
                ids = list(request['evidence'])
                response['contradictions'] = [{'evidence': [
                    {'evidence_id': ids[0], 'quote': 'Компания запустила Atlas.'},
                    {'evidence_id': ids[1], 'quote': 'Компания не запускала Atlas.'},
                ]}]
            return json.dumps(response, ensure_ascii=False)

        self.freeze(first, second)
        with patch.object(editions, '_evidence', side_effect=event_evidence):
            initial = self.analyze(run)
            self.assertEqual(initial['sections'][0]['contradictions_status'], 'model_proposed')
            self.assertEqual(initial['sections'][0]['contradictions'][0]['evidence'][0]['quote'],
                             'Компания запустила Atlas.')
            self.restart()
            editions.freeze(self.con, 'cache-reuse', radar='fixture', period='weekly', language='ru',
                            items=[first, second], now=lambda: self.clock)
            self.calls.clear()
            reused = editions.analyze(self.con, 'cache-reuse', model='fixture@digest', period='weekly',
                                      language='ru', run=run, now=lambda: self.clock)

        self.assertEqual([call['phase'] for call in self.calls], ['overview'])
        self.assertEqual(reused['story_cache_hits'], 1)
        cached_story = reused['sections'][0]
        self.assertEqual(cached_story['contradictions_status'], 'model_proposed')
        self.assertEqual(cached_story['contradictions'][0]['event_id'], 'event-fixture')
        self.assertEqual([citation['quote'] for citation in cached_story['contradictions'][0]['evidence']],
                         ['Компания запустила Atlas.', 'Компания не запускала Atlas.'])

    def test_identical_syndicated_text_is_grouped_without_claiming_an_origin(self):
        text = ('The team tested 12 examples and recorded the result. ' * 3)
        first = material('syndicated-one', text)
        second = material('syndicated-two', text)
        units, _ = editions._plan([first, second])
        self.assertEqual(len(units), 1)
        self.assertTrue(all(row['common_origin'] for row in units[0].source_relations))
        self.assertEqual({row['relation'] for row in units[0].source_relations}, {'unknown'})
        self.freeze(first, second)
        story = self.analyze()['sections'][0]
        self.assertEqual(story['independence'], 'shared_text_not_independent_confirmation')
        self.assertIn(story['editorial_category'], ('ai_research', 'ai_tools', 'ai_security',
                                                    'ai_engineering', 'expert_opinion', 'other_development'))
        self.assertEqual(set(story['ranking_signals']), {'evidence_strength', 'practical_impact', 'relevance', 'novelty'})
        self.assertEqual(story['ranking_score'], editions.rank_score(story['ranking_signals'],
                                                                     claim_statuses=story['claim_statuses']))
        self.assertTrue(all(source['role'] in ('original_research', 'official_statement', 'government_advisory',
                                                'independent_evaluation', 'practitioner_analysis',
                                                'secondary_reporting', 'community_discussion', 'other')
                            for source in story['sources']))

    def test_profile_change_invalidates_story_cache_identity(self):
        item = material('profile')
        unit, _ = editions._plan([item])
        evidence = editions._evidence([item], unit[0])
        original = editions._cache_key(evidence, 'fixture@digest', 'ru')
        with patch.object(editions, 'PROFILE', editions.PROFILE + '-next'):
            changed = editions._cache_key(evidence, 'fixture@digest', 'ru')
        self.assertNotEqual(original, changed)

    def test_legacy_profile_story_cache_is_ignored_after_database_reopen(self):
        item = material('legacy-profile')
        self.freeze(item)
        self.analyze()
        unit, _ = editions._plan([item])
        evidence = editions._evidence([item], unit[0])
        current_key = editions._cache_key(evidence, 'fixture@digest', 'ru')
        legacy_profile = 'durable-edition-14-previous-ordering'
        with patch.object(editions, 'PROFILE', legacy_profile):
            legacy_key = editions._cache_key(evidence, 'fixture@digest', 'ru')
        current_row = self.con.execute(
            'SELECT model,language,payload FROM edition_story_cache WHERE key=?',
            (current_key,),
        ).fetchone()
        self.assertIsNotNone(current_row)
        legacy_payload = current_row[2]
        with self.con:
            self.con.execute(
                'UPDATE edition_story_cache SET key=?,profile=? WHERE key=?',
                (legacy_key, legacy_profile, current_key),
            )
        legacy_row = (legacy_key, *current_row[:2], legacy_profile, legacy_payload)

        self.restart()
        persisted_before = self.con.execute(
            'SELECT key,model,language,profile,payload FROM edition_story_cache WHERE key=?',
            (legacy_key,),
        ).fetchone()
        self.assertEqual(persisted_before, legacy_row)
        editions.freeze(self.con, 'current-profile', radar='fixture', period='weekly',
                        language='ru', items=[item], now=lambda: self.clock)
        self.calls.clear()
        report = editions.analyze(
            self.con, 'current-profile', model='fixture@digest', period='weekly',
            language='ru', run=self.run_model, now=lambda: self.clock,
        )

        self.assertEqual(report['story_cache_hits'], 0)
        self.assertEqual([call['phase'] for call in self.calls], ['story', 'overview'])
        self.assertEqual(self.con.execute(
            'SELECT key,model,language,profile,payload FROM edition_story_cache WHERE key=?',
            (legacy_key,),
        ).fetchone(), legacy_row)

    def test_story_parts_keep_one_primary_category_and_union_supported_tags(self):
        units = [editions.StoryUnit(f'story-x:part:{index}', 'story-x', index, 2, (),
                                    2, 1, ()) for index in range(2)]
        def result(category, tags, part):
            signals = ({'evidence_strength': 2, 'practical_impact': 2,
                        'relevance': 2, 'novelty': 1} if part == 0 else
                       {'evidence_strength': 3, 'practical_impact': 1,
                        'relevance': 3, 'novelty': 0})
            return json.dumps({'category': category, 'editorial_category': 'ai_research' if part == 0 else 'ai_tools',
                               'ranking_signals': signals,
                               'title': 'Grouped synthetic story',
                               'paragraphs': [f'part {part}'],
                               'sources': [{'url': f'https://example.org/part-{part}',
                                            'label': f'Part {part}'}],
                               'source_evidence': {}, 'source_fragment_count': 1,
                               'secondary_tags': tags})
        latest = {
            units[0].key: [{'status': 'checked', 'result': result('research', ['ai_security'], 0)}],
            units[1].key: [{'status': 'checked', 'result': result('tools', ['ai_security', 'ai_research'], 1)}],
        }
        story = editions._stories(units, latest)[0]
        repeated = editions._stories(units, latest)[0]
        self.assertEqual(story['category'], 'research')
        self.assertEqual(story['editorial_category'], 'ai_research')
        self.assertEqual(story['secondary_tags'], ['ai_security', 'ai_tools'])
        self.assertEqual(story['ranking_signals'], {'evidence_strength': 3, 'practical_impact': 2,
                                                     'relevance': 3, 'novelty': 1})
        self.assertEqual(story['ranking_score'], 250)  # max signal per part, exact hundredths
        self.assertEqual((story['ranking_score'], story['ranking_key'], story['editorial_category'],
                          story['secondary_tags']),
                         (repeated['ranking_score'], repeated['ranking_key'], repeated['editorial_category'],
                          repeated['secondary_tags']))
        self.assertEqual(story['story_part_indices'], [0, 1])
        self.assertEqual(story['story_id'], 'story-x')
        self.assertEqual(len(story['secondary_tags']), len(set(story['secondary_tags'])))

        from radar.articles import render_markdown
        rendered = render_markdown({
            'language': 'en', 'hours': 168, 'title': 'Synthetic issue',
            'generated_at': '2026-12-03T04:00:00+00:00', 'fixture': True,
            'coverage_note': 'Synthetic fixture coverage.', 'sections': [story],
        })
        self.assertEqual(rendered.count('1. Grouped synthetic story'), 1)
        self.assertEqual(rendered.count('AI research'), 1)
        self.assertEqual(rendered.count('Topics: AI security, AI tools'), 1)

    def test_trusted_override_is_applied_and_never_saved_as_model_cache_metadata(self):
        item = material('override', 'The team tested 12 examples.')
        frozen = self.freeze(item)
        unit = editions._plan(frozen['items'])[0][0]
        trusted = {'reason': 'urgency', 'explanation': 'Проверенный срок публикации.'}
        first = self.analyze(editorial_overrides={unit.story_id: trusted})
        self.assertEqual(first['sections'][0]['editorial_override'], trusted)

        editions.freeze(self.con, 'second-job', radar='fixture', period='primary', language='ru',
                        items=[item], now=lambda: self.clock)
        second = editions.analyze(self.con, 'second-job', model='fixture@digest',
                                  period='primary', language='ru', run=self.run_model,
                                  now=lambda: self.clock)
        self.assertIsNone(second['sections'][0]['editorial_override'])

    def test_oversized_story_parts_keep_one_identity_and_render_once(self):
        long_text = ('The team tested 12 examples. ' * 110)
        first = material('large', f'{long_text} https://example.org/companion')
        second = material('companion', 'The team tested 12 examples.')
        self.freeze(first, second)
        report = self.analyze()
        self.assertEqual(len(report['sections']), 1)
        story = report['sections'][0]
        self.assertEqual(story['story_part_indices'], [0, 1])
        self.assertEqual(story['story_part_count'], 2)
        self.assertEqual(story['story_id'].count('story-'), 1)
        self.assertEqual(len(self.calls), 3)  # two bounded story units and overview

    def test_omissions_name_unchecked_story_parts(self):
        long_text = ('The team tested 12 examples. ' * 110)
        first = material('large', f'{long_text} https://example.org/companion')
        second = material('companion', 'The team tested 12 examples.')
        self.freeze(first, second)

        report = self.analyze(max_attempts=1)
        self.assertEqual(report['sections'][0]['story_part_indices'], [0])
        omitted = [part for row in report['omissions'] for part in row.get('story_parts', [])]
        self.assertEqual({(part['story_id'], part['part_index']) for part in omitted},
                         {(report['sections'][0]['story_id'], 1)})
        unchecked = next(unit for unit in editions._plan([first, second])[0]
                         if unit.part_index == 1)
        omitted_ranges = [tuple(span) for row in report['omissions']
                          if row.get('identity') in {first.identity, second.identity}
                          for span in row['ranges']]
        self.assertEqual(omitted_ranges,
                         [(start, end) for _, start, end in unchecked.fragments])
        accounting = report['fragment_accounting']
        self.assertEqual(accounting['checked'], 3)
        self.assertEqual(accounting['pending'], 3)
        self.assertEqual(accounting['omitted'], 0)
        self.assertEqual(accounting['accounted'], accounting['planned'])

    def test_invalid_story_does_not_erase_success(self):
        bad, good = material('bad'), material('good')
        self.freeze(bad, good)

        def run(prompt, schema, timeout):
            data = json.loads(prompt.split('\n', 1)[1])
            self.calls.append(data)
            if {ev['url'] for ev in data['evidence'].values()} == {bad.url}:
                return '{malformed'
            return {'raw': json.dumps(answer(data['evidence'])), 'metrics': {'duration_seconds': 1.0}}

        report = self.analyze(run)
        self.assertEqual([story['sources'][0]['url'] for story in report['sections']], [good.url])
        self.assertEqual([{key: row[key] for key in ('url','title','reason')} for row in report['omissions']],
                         [{'url': bad.url, 'title': bad.title, 'reason': 'model_invalid_json'}])
        self.assertFalse(report['complete'])
        self.assertEqual(report['attempts_total'], 4)

    def test_rejects_wrong_language_unsupported_number_unknown_id_and_polarity(self):
        cases = (
            (answer(['ignore'], 'ИИ changed the deployment failure rate.'), 'model_language_rejected'),
            (answer(['ignore'], 'Команда проверила 42 примера.'), 'model_grounding_rejected'),
            (answer(['invented']), 'model_grounding_rejected'),
            (answer(['ignore'], 'Исследователи осуществили взлом системы.'), 'model_grounding_rejected'),
        )
        for body, reason in cases:
            with self.subTest(reason=reason, body=body):
                with closing(sqlite3.connect(':memory:')) as con:
                    editions.freeze(con, 'job', radar='fixture', period='primary', language='ru',
                                    items=[material('one', 'No practical threat. The team tested 12 examples.')],
                                    now=lambda: self.clock)

                    def run(prompt, schema, timeout):
                        evidence = json.loads(prompt.split('\n', 1)[1])['evidence']
                        choice = body['paragraphs'][0]
                        ids = list(evidence) if choice['evidence_ids'] == ['ignore'] else choice['evidence_ids']
                        return json.dumps(answer(ids, choice['text']))

                    report = editions.analyze(con, 'job', model='fixture', period='primary', language='ru',
                                              run=run, now=lambda: self.clock)
                    self.assertEqual(report['sections'], [])
                    self.assertEqual(report['attempts_total'], 2)
                    self.assertEqual(report['omissions'][0]['reason'], reason)

    def test_structured_contradictions_require_grounded_same_event_quotes(self):
        evidence = {
            'E1': {'text': 'Компания запустила Atlas.', 'url': 'https://one.example/a',
                   'published_at': '2026-12-03', 'material_identity': 'source-one',
                   'event_context': {'event_id': 'event-a'}},
            'E2': {'text': 'Компания не запускала Atlas.', 'url': 'https://two.example/b',
                   'published_at': '2026-12-04', 'material_identity': 'source-two',
                   'event_context': {'event_id': 'event-a'}},
        }
        base = {'category': 'research', 'paragraphs': [{'text': 'Компания запустила Atlas, но другая публикация сообщает, что компания не запускала Atlas.',
                'kind': 'claim', 'evidence_ids': ['E1', 'E2']}],
                'claims': [{'text': 'Компания запустила Atlas, но другая публикация сообщает, что компания не запускала Atlas.',
                            'kind': 'claim', 'evidence_ids': ['E1', 'E2']}],
                'limitations': [], 'unknowns': [],
                'contradictions': [{'evidence': [
                    {'evidence_id': 'E1', 'quote': 'Компания запустила Atlas.'},
                    {'evidence_id': 'E2', 'quote': 'Компания не запускала Atlas.'}]}]}
        result = editions._validate(json.dumps(base), evidence, 'ru', 'story')
        self.assertEqual(result['contradictions'][0]['status'], 'model_proposed_unverified')
        self.assertEqual(result['contradictions'][0]['event_id'], 'event-a')
        self.assertEqual(editions._validate(json.dumps({**base, 'contradictions': []}), evidence,
                                            'ru', 'story')['contradictions_status'], 'no_findings_proposed')
        self.assertEqual(editions._validate(json.dumps({k: v for k, v in base.items()
                                                        if k != 'contradictions'}), evidence,
                                            'ru', 'story')['contradictions_status'], 'not_assessed')
        schema = editions._schema(evidence)
        self.assertEqual(schema['properties']['contradictions']['maxItems'], 5)
        self.assertTrue({'claims', 'limitations', 'unknowns'} <= set(schema['required']))
        self.assertNotIn('source_relations', schema['properties'])
        missing = {key: value for key, value in base.items() if key != 'unknowns'}
        with self.assertRaises(ValueError):
            editions._validate(json.dumps(missing), evidence, 'ru', 'story')
        malformed = json.loads(json.dumps(base))
        malformed['claims'][0]['kind'] = ['claim']
        with self.assertRaises(ValueError):
            editions._validate(json.dumps(malformed), evidence, 'ru', 'story')
        malformed = json.loads(json.dumps(base))
        malformed['claims'][0]['text'] = 'Подробности: https://example.org'
        with self.assertRaises(ValueError):
            editions._validate(json.dumps(malformed), evidence, 'ru', 'story')
        malformed = json.loads(json.dumps(base))
        malformed['claims'][0]['evidence_ids'] = ['UNKNOWN']
        with self.assertRaises(editions.EditorialFailure):
            editions._validate(json.dumps(malformed), evidence, 'ru', 'story')
        malformed = json.loads(json.dumps(base))
        malformed['unknowns'] = [{'text': 'Ссылка https://example.org не проверена.', 'evidence_ids': ['E1']}]
        with self.assertRaises(ValueError):
            editions._validate(json.dumps(malformed), evidence, 'ru', 'story')
        bad_quote = json.loads(json.dumps(base))
        bad_quote['contradictions'][0]['evidence'][1]['quote'] = 'Компания сообщила Atlas.'
        bad_id = json.loads(json.dumps(base))
        bad_id['contradictions'][0]['evidence'][1]['evidence_id'] = 'E999'
        bad_event = json.loads(json.dumps(base))
        evidence['E3'] = {**evidence['E2'], 'url': 'https://three.example/c',
                          'event_context': {'event_id': 'event-b'}}
        bad_event['contradictions'][0]['evidence'][1]['evidence_id'] = 'E3'
        same_source = json.loads(json.dumps(base))
        same_source['contradictions'][0]['evidence'][1]['evidence_id'] = 'E1'
        for raw in (bad_quote, bad_id, bad_event, same_source):
            with self.subTest(raw=raw):
                with self.assertRaises(editions.EditorialFailure):
                    editions._validate(json.dumps(raw), evidence, 'ru', 'story')

    def test_failed_attempts_survive_restart_and_budget_cannot_be_refilled(self):
        self.freeze(material('bad'), material('good'))

        def run(prompt, schema, timeout):
            raise TimeoutError('fixture timeout')

        report = self.analyze(run, max_attempts=2)
        self.assertEqual(report['attempts_total'], 2)
        self.assertEqual(report['model_calls_this_pass'], 2)
        self.assertEqual(len(report['omissions']), 2)
        self.restart()
        report = self.analyze(max_attempts=60)
        self.assertEqual(report['attempts_total'], 2)
        self.assertEqual(report['model_calls_this_pass'], 0)
        self.assertFalse(self.calls)

    def test_interrupted_dispatch_is_charged_and_observable_before_runner(self):
        self.freeze(material('one'))

        def run(prompt, schema, timeout):
            with closing(sqlite3.connect(self.path)) as reader:
                count = editions.preflight(reader, 'job', now=lambda: self.clock)['attempts_total']
                self.assertEqual(count, 1)
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            self.analyze(run, max_attempts=1)
        self.restart()
        report = self.analyze(max_attempts=1)
        self.assertEqual(report['attempts_total'], 1)
        self.assertIn(report['omissions'][0]['reason'], ('attempt_limit', 'interrupted'))
        self.assertEqual(report['fragment_accounting']['pending'], 1)
        self.assertEqual(report['fragment_accounting']['omitted'], 0)
        self.assertFalse(self.calls)

    def test_crashed_attempt_stays_charged_and_releases_after_lease(self):
        self.freeze(material('one'))
        worker = '''
import os, sqlite3, sys
from radar import editions

def crash(prompt, schema, timeout):
    os._exit(23)

with sqlite3.connect(sys.argv[1]) as con:
    editions.analyze(con, 'job', model='fixture@digest', language='ru', period='primary',
                     run=crash, now=lambda: 1000, max_attempts=3)
'''
        crashed = subprocess.run([sys.executable, '-c', worker, str(self.path)],
                                 env={'PYTHONPATH': os.environ.get('PYTHONPATH', 'src')}, timeout=10)
        self.assertEqual(crashed.returncode, 23)
        self.restart()
        with self.assertRaises(AnalysisPending):
            self.analyze()
        self.assertFalse(self.calls)
        self.clock += 60
        report = self.analyze()
        self.assertEqual(report['attempts_total'], 3)
        self.assertEqual(report['attempt_diagnostics'][0]['code'], 'interrupted')
        self.assertEqual([call['phase'] for call in self.calls], ['story', 'overview'])
        self.assertTrue(report['complete'])

    def test_cancelled_story_fragments_remain_pending_in_accounting(self):
        from radar.inference import InferenceCancelled
        self.freeze(material('cancelled'))

        def cancel(*_):
            raise InferenceCancelled()

        with self.assertRaises(InferenceCancelled):
            self.analyze(cancel)
        frozen = editions._snapshot(self.con, 'job')
        units, blank_parts = editions._plan(frozen['items'], frozen.get('event_candidates'))
        report = editions._report(frozen, editions._job(self.con, 'job'), units, blank_parts,
                                  editions._attempts(self.con, 'job'), 1)
        accounting = report['fragment_accounting']
        self.assertEqual(accounting['pending'], accounting['planned'])
        self.assertEqual(accounting['omitted'], 0)
        self.assertEqual(accounting['accounted'], accounting['planned'])

    def test_cancellation_after_checked_story_preserves_it_across_restart(self):
        from radar.inference import InferenceCancelled
        items = [material('first'), material('second')]
        self.freeze(*items)
        units, blank_parts = editions._plan(items)
        first_index = units[0].fragments[0][0]
        first_url = items[first_index].url
        calls = 0

        def cancel_after_first(prompt, schema, timeout):
            nonlocal calls
            calls += 1
            request = json.loads(prompt.split('\n', 1)[1])
            urls = {row['url'] for row in request['evidence'].values()}
            if first_url in urls:
                return json.dumps(answer(request['evidence']))
            raise InferenceCancelled()

        with self.assertRaises(InferenceCancelled):
            self.analyze(cancel_after_first)
        self.assertEqual(calls, 2)
        self.restart()

        frozen = editions._snapshot(self.con, 'job')
        report = editions._report(frozen, editions._job(self.con, 'job'), units, blank_parts,
                                  editions._attempts(self.con, 'job'), calls)
        self.assertEqual([story['sources'][0]['url'] for story in report['sections']], [first_url])
        self.assertEqual(report['fragment_accounting'], {
            'planned': 2, 'checked': 1, 'excluded': 0, 'omitted': 0, 'pending': 1,
            'accounted': 2, 'complete': True,
        })
        source_omissions = [row['url'] for row in report['omissions'] if row['url']]
        self.assertEqual(source_omissions, [items[units[1].fragments[0][0]].url])

    def test_running_attempt_cannot_be_claimed_by_overlapping_worker(self):
        self.freeze(material('one'))

        def run(prompt, schema, timeout):
            with closing(sqlite3.connect(self.path)) as other:
                with self.assertRaises(AnalysisPending):
                    editions.analyze(other, 'job', model='fixture@digest', language='ru', period='primary',
                                     run=self.run_model, now=lambda: self.clock)
            return self.run_model(prompt, schema, timeout)

        report = self.analyze(run)
        self.assertTrue(report['complete'])
        self.assertEqual(report['attempts_total'], 2)
        self.assertEqual([call['phase'] for call in self.calls], ['story', 'overview'])

    def test_deadline_does_not_allow_another_dispatch(self):
        self.freeze(material('one'), material('two'))
        self.clock = 4590

        def run(prompt, schema, timeout):
            self.fail('called inside finalization reserve')

        report = self.analyze(run)
        self.assertEqual(report['terminal_reason'], 'deadline')
        self.assertEqual(report['attempts_total'], 0)
        self.assertEqual(len(report['omissions']), 2)
        self.assertFalse(report['complete'])

    def test_dispatch_timeout_shrinks_and_expired_result_is_omitted(self):
        self.freeze(material('one'))
        self.clock = 4560

        def run(prompt, schema, timeout):
            self.assertGreater(timeout, 0)
            self.assertLess(timeout, 40)
            self.clock = 4600
            return self.run_model(prompt, schema, timeout)

        report = self.analyze(run)
        self.assertEqual(report['attempts_total'], 1)
        self.assertEqual(report['terminal_reason'], 'deadline')
        self.assertEqual(report['sections'], [])

    def test_resume_reuses_committed_stories(self):
        self.freeze(*(material(name) for name in ('a', 'b', 'c', 'd', 'e')))
        with self.assertRaises(AnalysisPending):
            self.analyze()
        self.assertEqual([call['phase'] for call in self.calls], ['story'] * 4)
        self.restart()
        report = self.analyze()
        self.assertEqual(len(report['sections']), 5)
        self.assertEqual(report['processed_parts'], 5)
        self.assertEqual(report['attempts_total'], len(self.calls))
        seen = [ev['url'] for call in self.calls if call['phase'] == 'story' for ev in call['evidence'].values()]
        self.assertEqual(len(set(seen)), 5)
        self.assertEqual(len(seen), 5)

    def test_model_digest_changes_do_not_mix_results(self):
        self.freeze(material('a'), material('b'))
        with self.assertRaises(AnalysisPending):
            self.analyze(budget=1)
        self.restart()
        with self.assertRaisesRegex(ValueError, 'model|profile'):
            self.analyze(model='fixture@replacement')
        self.assertEqual(len(self.calls), 1)

    def test_overview_failure_keeps_sections_and_marks_omission(self):
        self.freeze(material('one'))

        def run(prompt, schema, timeout):
            if json.loads(prompt.split('\n', 1)[1])['phase'] == 'overview':
                raise ValueError('synthetic failure')
            return self.run_model(prompt, schema, timeout)

        report = self.analyze(run)
        self.assertEqual(len(report['sections']), 1)
        self.assertEqual(report['overview_source_urls'], [])
        self.assertEqual(report['omissions'][0]['reason'], 'model_output_invalid')
        self.assertFalse(report['complete'])

    def test_large_edition_overview_reports_only_selected_checked_highlights(self):
        self.freeze(*(material(chr(65 + n)) for n in range(9)))
        with self.assertRaises(AnalysisPending):
            self.analyze()
        with self.assertRaises(AnalysisPending):
            self.analyze()
        report = self.analyze()
        self.assertEqual(len(report['sections']), 9)
        self.assertEqual(report['overview_scope'], 'selected_highlights')
        self.assertEqual(report['overview_total_checked'], 9)
        self.assertEqual(report['overview_included'], 7)
        self.assertEqual(len(report['overview_source_urls']), 7)
        self.assertEqual(len(set(report['overview_source_urls'])), 7)
        self.assertEqual(report['overview_included_story_ids'],
                         [story['story_id'] for story in report['sections'][:7]])
        self.assertTrue(report['fragment_accounting']['complete'])
        self.assertEqual(report['fragment_accounting']['planned'], report['fragment_accounting']['accounted'])
        self.assertTrue(report['complete'])

    def test_full_bound_corpus_accounts_for_fragment_and_display_caps(self):
        long_story = material('long', 'The team tested 12 examples. ' * 100)
        ordinary = [material(f'candidate-{n}', f'The team tested {n + 1} examples.') for n in range(8)]
        planned, _ = editions._plan([long_story, *ordinary])
        shuffled, _ = editions._plan([*reversed(ordinary), long_story])
        self.assertEqual([(unit.story_id, unit.key) for unit in planned],
                         [(unit.story_id, unit.key) for unit in shuffled])
        self.freeze(long_story, *ordinary)

        def bounded_run(prompt, schema, timeout):
            payload = json.loads(prompt.split('\n', 1)[1])
            self.calls.append(payload)
            if payload['phase'] == 'story':
                text_sizes = [len(row['text']) for row in payload['evidence'].values()]
                self.assertLessEqual(len(text_sizes), editions.STORY_FRAGMENTS)
                self.assertTrue(all(size <= editions.FRAGMENT_CHARS for size in text_sizes))
                self.assertLessEqual(sum(text_sizes), editions.STORY_FRAGMENTS * editions.FRAGMENT_CHARS)
                numbers = sorted({number for row in payload['evidence'].values()
                                  for number in re.findall(r'\d+', row['text'])}, key=int)
                text = f"Команда проверила {', '.join(numbers)} примеров."
                return json.dumps(answer(payload['evidence'], text), ensure_ascii=False)
            self.assertLessEqual(len(payload['evidence']), editions.OVERVIEW_STORIES)
            self.assertLessEqual(sum(len(row['text']) for row in payload['evidence'].values()), editions.OVERVIEW_CHARS)
            numbers = sorted({number for row in payload['evidence'].values()
                              for number in re.findall(r'\d+', row['text'])}, key=int)
            text = f"В материалах описаны {', '.join(numbers)} примеров."
            result = answer(payload['evidence'], text)
            result.update(category='research', claims=[{'kind': 'claim', 'text': text,
                                                        'evidence_ids': list(payload['evidence'])}],
                          limitations=[], unknowns=[])
            return json.dumps(result, ensure_ascii=False)

        while True:
            try:
                report = self.analyze(bounded_run)
                break
            except AnalysisPending:
                continue

        self.assertEqual(len(report['sections']), 9)
        self.assertEqual(report['overview_scope'], 'selected_highlights')
        self.assertEqual(len(report['overview_included_story_ids']), editions.OVERVIEW_STORIES)
        story_calls = [call for call in self.calls if call['phase'] == 'story']
        long_units = [call for call in story_calls if any(row.get('url') == long_story.url
                                                          for row in call['evidence'].values())]
        self.assertGreater(len(long_units), 1)
        accounting = report['fragment_accounting']
        self.assertTrue(accounting['complete'])
        self.assertEqual(accounting['planned'], accounting['accounted'])
        self.assertEqual(accounting['omitted'], 0)
        self.assertEqual(accounting['pending'], 0)

    def test_all_frozen_text_reaches_model_and_is_retained_as_provenance(self):
        item = material('long', 'Introduction. ' + 'Documented finding. ' * 91 + 'Last limitation.')
        self.freeze(item)

        def run(prompt, schema, timeout):
            data = json.loads(prompt.split('\n', 1)[1])
            self.calls.append(data)
            return json.dumps(answer(data['evidence'], 'Авторы описали результат и ограничения.'))

        report = self.analyze(run)
        fragments = [fragment for call in self.calls if call['phase'] == 'story' for fragment in call['evidence'].values()]
        self.assertEqual(''.join(fragment['text'] for fragment in fragments), item.description)
        stored = [ev for story in report['sections'] for ev in story['source_evidence'].values()]
        self.assertEqual({ev['text'] for ev in stored}, {ev['text'] for ev in fragments})
        self.assertGreater(len(stored), 1)
        self.assertTrue(report['complete'])

    def test_empty_input_never_runs_model(self):
        self.freeze()
        report = self.analyze()
        self.assertEqual(report['sections'], [])
        self.assertEqual(report['omissions'], [])
        self.assertEqual(report['attempts_total'], 0)
        self.assertFalse(self.calls)

    def test_preflight_reports_corpus_that_exceeds_attempt_capacity(self):
        self.freeze(*(material(chr(65 + n)) for n in range(10)))
        estimate = editions.preflight(self.con, 'job', max_attempts=5, now=lambda: self.clock)
        self.assertEqual(estimate['story_units'], 10)
        self.assertEqual(estimate['materials'], 10)
        self.assertEqual(estimate['corpus_articles'], 10)
        self.assertEqual(estimate['total_call_limit'], 5)
        self.assertEqual(estimate['pass_call_limit'], editions.PASS_CALLS)
        self.assertEqual(estimate['planned_model_calls'], 5)
        self.assertEqual(estimate['deferred_story_units'], 5)
        self.assertFalse(self.calls)

    def test_preflight_uses_plain_language_that_distinguishes_articles_parts_and_calls(self):
        self.freeze(material('a'), material('b'))
        estimate=editions.preflight(self.con,'job',now=lambda:self.clock)
        message=editions.format_preflight(estimate,'ru')
        self.assertIn('материалов 2',message)
        self.assertIn('частей для анализа 2',message)
        self.assertIn('0 из 60',message)
        self.assertIn('не более 4 за проход',message)

    def test_preflight_explains_charged_calls_are_prior_attempts_for_this_digest(self):
        estimate={'story_units':7,'source_parts':7,'reusable_story_units':0,
                  'remaining_attempts':56,'deferred_story_units':0,'attempts_total':4,
                  'corpus_articles':2,'planned_model_calls':56,'pass_call_limit':4,
                  'total_call_limit':60}
        message=editions.format_preflight(estimate,'ru')
        self.assertIn('попыток модели для этой задачи',message)
        self.assertIn('между проходами',message)
        self.assertIn('Это попытки анализа, а не число статей',message)

    def test_failed_dispatch_at_cutoff_defers_remaining_work(self):
        self.freeze(material('a'), material('b'))
        self.clock = 4560

        def run(prompt, schema, timeout):
            self.clock = 4585
            raise TimeoutError

        report = self.analyze(run)
        self.assertEqual(report['attempts_total'], 1)
        self.assertEqual(report['terminal_reason'], 'deadline')
        self.assertEqual(report['omissions'][1]['reason'], 'deadline')

    def test_last_failed_dispatch_at_cutoff_is_a_deadline_outcome(self):
        self.freeze(material('one'))
        self.clock = 4560

        def run(prompt, schema, timeout):
            self.clock = 4585
            raise TimeoutError

        report = self.analyze(run)
        self.assertEqual(report['terminal_reason'], 'deadline')
        self.assertEqual(report['fragment_accounting']['pending'], 1)
        self.assertEqual(report['fragment_accounting']['omitted'], 0)

    def test_blank_parts_do_not_prevent_checked_sections_from_being_saved(self):
        self.freeze(material('one', 'The team tested 12 examples.' + ' ' * 2400 + 'The scope was limited.'))
        report = self.analyze()
        self.assertTrue(report['sections'])
        self.assertGreater(report['omitted_parts'], 0)
        self.assertIn('no_substantive_fragment', [omission['reason'] for omission in report['omissions']])

    def test_same_checked_story_reuses_across_period_and_shifted_index_without_charge(self):
        target = material('target')
        self.freeze(target)
        self.assertTrue(self.analyze()['complete'])
        self.calls.clear()
        self.restart()
        editions.freeze(self.con, 'week', radar='fixture', period='weekly', language='ru',
                        items=[material('earlier'), target], now=lambda: self.clock)
        estimate = editions.preflight(self.con, 'week', model='fixture@digest', now=lambda: self.clock)
        self.assertEqual(estimate['reusable_story_units'], 1)
        result = editions.analyze(self.con, 'week', model='fixture@digest', period='weekly', language='ru',
                                  run=self.run_model, now=lambda: self.clock, max_attempts=2)
        self.assertTrue(result['complete'])
        self.assertEqual(result['story_cache_hits'], 1)
        self.assertEqual(result['attempts_total'], 2)
        self.assertEqual([ev['url'] for ev in self.calls[0]['evidence'].values()], ['https://example.org/earlier'])
        target_story = next(story for story in result['sections'] if story['sources'][0]['url'] == target.url)
        self.assertEqual(next(iter(target_story['source_evidence'].values()))['text'], target.description)
        self.assertTrue(target_story['dossier_claims'])
        self.assertEqual(target_story['limitations'], [])
        self.assertEqual(target_story['unknowns'], [])
        self.restart()
        cached = editions.analyze(self.con, 'week', model='fixture@digest', period='weekly', language='ru',
                                  run=self.run_model, now=lambda: self.clock, max_attempts=2)
        cached_target = next(story for story in cached['sections'] if story['sources'][0]['url'] == target.url)
        self.assertTrue(cached_target['dossier_claims'])
        self.assertIn('limitations', cached_target)
        self.assertIn('unknowns', cached_target)
        self.assertEqual(cached['story_cache_hits'], 1)
        self.assertEqual(cached['model_calls_this_pass'], 0)

    def test_story_cache_requires_matching_body_provenance_and_model(self):
        target = material('target')
        self.freeze(target)
        self.assertTrue(self.analyze()['complete'])
        cases = {
            'body': (replace(target, description=target.description + ' Extra detail.'), 'fixture@digest'),
            'provenance': (replace(target, channel_provenance=(('fixture', 'other', True),)), 'fixture@digest'),
            'model': (target, 'fixture@replacement'),
        }
        for job, (item, model) in cases.items():
            with self.subTest(job=job):
                editions.freeze(self.con, job, radar='fixture', period='weekly', language='ru',
                                items=[item], now=lambda: self.clock)
                report = editions.analyze(self.con, job, model=model, period='weekly', language='ru',
                                          run=self.run_model, now=lambda: self.clock)
                self.assertEqual(report['attempts_total'], 2)
                self.assertEqual(report['story_cache_hits'], 0)

    def test_cached_body_is_revalidated_against_current_evidence(self):
        target = material('target')
        self.freeze(target)
        original = self.analyze()
        evidence = original['sections'][0]['source_evidence']
        invalid = json.dumps(answer(evidence, 'Команда проверила 42 примера.'))
        with self.con:
            self.con.execute('UPDATE edition_story_cache SET payload=?', (invalid,))
        editions.freeze(self.con, 'week', radar='fixture', period='weekly', language='ru',
                        items=[target], now=lambda: self.clock)
        report = editions.analyze(self.con, 'week', model='fixture@digest', period='weekly', language='ru',
                                  run=self.run_model, now=lambda: self.clock)
        self.assertEqual(report['story_cache_hits'], 0)
        self.assertEqual(report['attempts_total'], 2)
        self.assertEqual(report['sections'][0]['paragraphs'], ['Команда проверила 12 примеров.'])

    def test_russian_publication_preserves_grouped_numbers_and_decimal_percentage(self):
        source = material('survey', 'The survey examined 19,269 financial QA items. Failure rate was 12.5%.')
        self.freeze(source)

        def run(prompt, schema, timeout):
            data=json.loads(prompt.split('\n',1)[1])
            return json.dumps(answer(data['evidence'], 'Авторы проверили 19\u202f269 примеров. Доля ошибок составила 12,5 %.'))

        report=self.analyze(run)
        self.assertTrue(report['complete'])
        self.assertIn('19\u202f269',report['sections'][0]['paragraphs'][0])
