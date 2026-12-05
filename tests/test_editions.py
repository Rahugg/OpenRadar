import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from dataclasses import replace
from pathlib import Path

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
        self.assertEqual(report['editorial_status'],'partial')
        self.assertEqual(report['story_units'],2)
        self.assertEqual(report['checked_story_units'],1)
        self.assertEqual(report['source_parts'],2)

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
        self.assertEqual(report['editorial_status'],'partial')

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
        self.assertEqual(report['overview_source_urls'], [f'https://example.org/{letter}' for letter in 'ABCDEFG'])
        self.assertTrue(report['complete'])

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
        self.assertIn('В дайджесте: материалов 2',message)
        self.assertIn('материалов 2',message)
        self.assertIn('единиц анализа 2',message)
        self.assertIn('фрагментов источников 2',message)
        self.assertIn('0 из 60',message)
        self.assertIn('не более 4 за проход',message)

    def test_preflight_uses_canonical_attempt_and_unit_names(self):
        estimate={'story_units':7,'source_parts':12,'reusable_story_units':1,
                  'remaining_attempts':56,'deferred_story_units':2,'attempts_total':4,
                  'corpus_articles':2,'planned_model_calls':56,'pass_call_limit':4,
                  'total_call_limit':60}
        message=editions.format_preflight(estimate,'ru')
        self.assertIn('материалов 2',message)
        self.assertIn('единиц анализа 7',message)
        self.assertIn('фрагментов источников 12',message)
        self.assertIn('попыток модели для этой задачи: 4 из 60',message)
        self.assertNotIn('статей: 4',message)
        self.assertNotIn('частей для анализа',message)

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
        self.restart()
        cached = editions.analyze(self.con, 'week', model='fixture@digest', period='weekly', language='ru',
                                  run=self.run_model, now=lambda: self.clock, max_attempts=2)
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
