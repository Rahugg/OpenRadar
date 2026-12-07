import unittest

from radar.core import Item
from radar.events import event_candidates, related_item_groups


def item(url, title, body, *, source='feed', date='2026-12-01T12:00:00Z', author=''):
    return Item(source, url, title, date, author=author, description=body,
                channel_provenance=((source, 'sources:' + source, False),))


class EventDiscoveryTests(unittest.TestCase):
    def test_unknown_author_remains_eligible_with_explicit_undated_state(self):
        candidate = item('https://example.org/a', 'OpenAI announces a safety study',
                         'OpenAI announces a safety study with a bounded evaluation and detailed limitations.',
                         date=None, author='')
        bundles = event_candidates([candidate])
        self.assertEqual(len(bundles), 1)
        lead = bundles[0]['provenance'][0]
        self.assertIsNone(lead['author'])
        self.assertEqual(lead['date_state'], 'undated')
        self.assertTrue(bundles[0]['event_id'].startswith('EVT'))

    def test_routine_release_and_bot_notice_do_not_become_event_candidates(self):
        routine = item('https://example.org/release', 'Release notes: version 4.2',
                       'Release notes list routine changes and maintenance updates for the software.',
                       source='releases')
        bot = item('https://example.org/bot', 'OpenAI announces a safety study',
                   'OpenAI announces a safety study with a bounded evaluation and detailed limitations.',
                   author='release-bot')
        self.assertEqual(event_candidates([routine, bot]), [])

    def test_release_context_with_substantive_capability_survives(self):
        release = item('https://example.org/release', 'OpenAI releases offline agent cache',
                       'The AI agent tool adds an encrypted context checkpoint and offline session memory '
                       'for local model evaluation with documented limits.')
        self.assertEqual(len(event_candidates([release])), 1)

    def test_exact_link_forms_event_and_hands_off_provenance(self):
        first = item('https://example.org/lead', 'OpenAI reports a model evaluation',
                     'OpenAI reports a model evaluation with detailed results and limitations. '
                     'Original source: https://research.example/paper')
        second = item('https://research.example/paper', 'Independent evaluation published',
                      'A separate evaluation describes the model tests, dataset, and measured limitations.',
                      source='research')
        bundle = event_candidates([first, second])[0]
        self.assertEqual(len(bundle['evidence_ids']), 2)
        self.assertEqual(bundle['relationships'][0]['rule'], 'exact_reference')
        source_id = next(row['evidence_id'] for row in bundle['provenance'] if row['url'] == first.url)
        target_id = next(row['evidence_id'] for row in bundle['provenance'] if row['url'] == second.url)
        self.assertEqual(bundle['lead_evidence_id'], source_id)
        self.assertEqual(bundle['lead_selection'], 'explicit_reference_referrer')
        self.assertEqual(bundle['linked_original_evidence_ids'], [target_id])
        self.assertEqual(bundle['relationships'][0]['source_evidence_id'], source_id)
        self.assertEqual(bundle['relationships'][0]['target_evidence_id'], target_id)
        self.assertEqual({p['source_id'] for p in bundle['provenance']}, {'feed', 'research'})
        self.assertEqual(bundle['contradictions'], [])
        self.assertEqual(bundle['contradictions_state'], 'to_be_assessed_from_supplied_evidence')

    def test_mutual_references_do_not_invent_a_referrer_lead(self):
        first_url, second_url = 'https://example.org/a', 'https://example.net/b'
        first = item(first_url, 'OpenAI reports a model evaluation',
                     f'OpenAI reports a model evaluation with results and limitations. See {second_url}')
        second = item(second_url, 'OpenAI reports a model evaluation',
                      f'OpenAI reports a model evaluation with results and limitations. See {first_url}',
                      source='second', date='2026-12-02T12:00:00Z')
        bundle, = event_candidates([first, second])
        self.assertEqual(bundle['lead_selection'], 'recent_dated_fallback')
        later_id = next(row['evidence_id'] for row in bundle['provenance'] if row['url'] == second_url)
        self.assertEqual(bundle['lead_evidence_id'], later_id)
        self.assertEqual(bundle['linked_original_evidence_ids'], [])
        self.assertNotIn('source_evidence_id', bundle['relationships'][0])

    def test_reference_edges_survive_when_originals_share_common_origin(self):
        lead_url = 'https://example.org/lead'
        original_b_url = 'https://research.example/paper-b'
        original_c_url = 'https://research.example/paper-c'
        lead = item(lead_url, 'OpenAI reports a model evaluation',
                    'OpenAI reports a model evaluation with detailed results and limitations. '
                    f'Originals: {original_b_url} {original_c_url}')
        shared_text = ('Independent evaluation describes model tests, dataset design, measured '
                       'limitations, and complete methodology for the reported results.')
        original_b = item(original_b_url, 'Independent evaluation published', shared_text,
                          source='research')
        original_c = item(original_c_url, 'Independent evaluation published', shared_text,
                          source='research')
        bundle, = event_candidates([lead, original_b, original_c])
        ids_by_url = {row['url']: row['evidence_id'] for row in bundle['provenance']}
        self.assertEqual(bundle['lead_evidence_id'], ids_by_url[lead_url])
        self.assertEqual(bundle['linked_original_evidence_ids'],
                         sorted([ids_by_url[original_b_url], ids_by_url[original_c_url]]))
        directional = {(row['source_evidence_id'], row['target_evidence_id'])
                       for row in bundle['relationships'] if row['rule'] == 'exact_reference'}
        self.assertEqual(directional, {
            (ids_by_url[lead_url], ids_by_url[original_b_url]),
            (ids_by_url[lead_url], ids_by_url[original_c_url]),
        })
        self.assertTrue(any(row['rule'] == 'identical_collected_text'
                            for row in bundle['relationships']))

    def test_prompt_handoff_retains_lead_linked_originals_and_channel_provenance(self):
        import json
        import sqlite3
        from radar.editions import _evidence, _plan, _prompt, freeze
        first = item('https://example.org/lead', 'OpenAI reports a model evaluation',
                     'OpenAI reports a model evaluation with detailed results and limitations. '
                     'Original source: https://research.example/paper')
        second = item('https://research.example/paper', 'Independent evaluation published',
                      'A separate evaluation describes the model tests, dataset, and measured limitations.',
                      source='research')
        con = sqlite3.connect(':memory:')
        self.addCleanup(con.close)
        frozen = freeze(con, 'event-provenance', radar='ai-engineering', period='primary',
                        language='en', items=[first, second], now=lambda: 1000)
        bundle, = frozen['event_candidates']
        units, _ = _plan(frozen['items'], frozen['event_candidates'])
        evidence = _evidence(frozen['items'], units[0])
        context = next(iter(evidence.values()))['event_context']
        self.assertEqual(context['lead_evidence_id'], bundle['lead_evidence_id'])
        self.assertEqual(context['linked_original_evidence_ids'], bundle['linked_original_evidence_ids'])
        self.assertEqual(context['lead_selection'], 'explicit_reference_referrer')
        relationship = context['relationships'][0]
        self.assertEqual(relationship['source_evidence_id'], bundle['lead_evidence_id'])
        self.assertEqual(relationship['target_evidence_id'], bundle['linked_original_evidence_ids'][0])
        self.assertTrue(context['provenance'])
        self.assertEqual({row['source_id'] for row in context['provenance']}, {'feed', 'research'})
        self.assertTrue(all(row['channel_ids'] and row['model_evidence_ids'] for row in context['provenance']))
        prompt = _prompt(evidence, language='en', period='primary', phase='story', correction=None)
        payload = json.loads(prompt[prompt.rfind('\n') + 1:])
        prompt_evidence = next(iter(payload['evidence'].values()))
        self.assertEqual(prompt_evidence['event_context']['lead_evidence_id'], bundle['lead_evidence_id'])
        self.assertIn('channel_provenance', prompt_evidence)
        self.assertIn('all_channel_provenance', prompt_evidence)

    def test_shared_named_entity_action_and_time_match_deterministically(self):
        first = item('https://example.org/a', 'OpenAI announces new safety evaluation',
                     'The evaluation compares model performance under documented attack conditions.')
        second = item('https://example.net/b', 'OpenAI announces a second safety evaluation',
                      'The evaluation compares model performance under documented attack conditions.',
                      source='second', date='2026-12-03T12:00:00Z')
        bundles = event_candidates([first, second], window_seconds=3 * 86400)
        self.assertEqual(len(bundles), 1)
        self.assertEqual(bundles[0]['relationships'][0]['rule'], 'entity_action_time')
        self.assertIn('event_term', bundles[0]['relationships'][0]['matched_fields'])
        self.assertEqual(bundles[0]['lead_selection'], 'recent_dated_fallback')
        self.assertEqual(bundles[0]['linked_original_evidence_ids'], [])
        self.assertEqual(related_item_groups([first, second], window_seconds=3 * 86400), [[0, 1]])
        from radar.editions import _evidence, _groups, _plan, _prompt, freeze, lookup
        import sqlite3
        con = sqlite3.connect(':memory:')
        self.addCleanup(con.close)
        frozen = freeze(con, 'event-test', radar='ai-engineering', period='primary',
                        language='en', items=[first, second], now=lambda: 1000)
        self.assertEqual(len(frozen['event_candidates']), 1)
        units, _ = _plan([first, second], frozen['event_candidates'])
        self.assertEqual(len(units), 1)
        evidence = _evidence([first, second], units[0], frozen['event_candidates'])
        context = next(iter(evidence.values()))['event_context']
        self.assertEqual(context['relationships'][0]['rule'], 'entity_action_time')
        self.assertEqual(set(context['evidence_ids']), set(evidence))
        self.assertEqual(set(context['relationships'][0]['evidence_ids']), set(evidence))
        self.assertIn('event_context', _prompt(evidence, language='en', period='primary', phase='story', correction=None))
        self.assertEqual(lookup(con, 'event-test')['event_candidates'], frozen['event_candidates'])

    def test_same_topic_without_matching_action_or_entity_stays_separate(self):
        first = item('https://example.org/a', 'OpenAI publishes model evaluation',
                     'A model evaluation documents its dataset and measured limitations.')
        second = item('https://example.net/b', 'Anthropic launches a new model',
                      'The model announcement describes a capability and evaluation results.',
                      source='second', date='2026-12-01T13:00:00Z')
        self.assertEqual(len(event_candidates([first, second])), 2)
        self.assertEqual(related_item_groups([first, second]), [[0], [1]])

    def test_same_actor_and_action_with_distinct_objects_stays_separate(self):
        atlas = item('https://example.org/atlas', 'OpenAI releases Atlas model',
                     'OpenAI releases the Atlas model for local inference with a documented context cache.')
        orion = item('https://example.net/orion', 'OpenAI releases Orion model',
                     'OpenAI releases the Orion model for local inference with a documented context cache.',
                     source='second', date='2026-12-01T13:00:00Z')
        bundles = event_candidates([atlas, orion])
        self.assertEqual(len(bundles), 2)
        self.assertEqual(bundles[0]['possible_related'][0]['status'], 'possible_related')

    def test_near_match_is_marked_possible_related_not_merged(self):
        first = item('https://example.org/a', 'OpenAI announces evaluation',
                     'A safety study measures performance on a defined test set.')
        second = item('https://example.net/b', 'OpenAI evaluation methodology',
                      'The analysis describes performance on a defined test set.', source='second')
        bundles = event_candidates([first, second])
        self.assertEqual(len(bundles), 2)
        relation = bundles[0]['possible_related'][0]
        self.assertEqual(relation['status'], 'possible_related')
        self.assertEqual(relation['reason'], 'insufficient_match_fields')

    def test_copied_text_is_not_independent_confirmation(self):
        text = 'OpenAI reports a safety evaluation with results and limitations. ' * 4
        first = item('https://example.org/a', 'OpenAI reports safety results', text)
        second = item('https://example.net/b', 'OpenAI reports safety results', text, source='second')
        bundle = event_candidates([first, second])[0]
        self.assertEqual(bundle['independence'], 'shared_origin_copy_detected')
        self.assertFalse(bundle['common_origin'][0]['independent_confirmation'])

    def test_link_deferrals_remain_visible_without_followup_permission(self):
        lead = item('https://example.org/lead', 'OpenAI reports a safety study',
                    'OpenAI reports a safety study with bounded methods and a full discussion. '
                    'Related work: https://unknown.example/paper')
        bundle = event_candidates([lead])[0]
        self.assertEqual(bundle['unresolved_links'], [
            {'url': 'https://unknown.example/paper', 'state': 'review_required',
             'reason': 'no_approved_article_scope'}])
        with_reason = event_candidates([lead], link_outcomes={
            'https://unknown.example/paper': {'state': 'deferred_budget', 'reason': 'daily_budget'}})[0]
        self.assertEqual(with_reason['unresolved_links'][0]['state'], 'deferred_budget')
        self.assertEqual(with_reason['unresolved_links'][0]['reason'], 'daily_budget')
        fetched = event_candidates([lead], link_outcomes={
            'https://unknown.example/paper': {'state': 'fetched', 'reason': 'article_scope_allowed'}})[0]
        self.assertEqual(fetched['unresolved_links'], [])
        self.assertEqual(fetched['resolved_links'], [
            {'url': 'https://unknown.example/paper', 'state': 'fetched', 'reason': 'article_scope_allowed'}])
        import sqlite3
        from radar.editions import freeze
        con = sqlite3.connect(':memory:')
        self.addCleanup(con.close)
        frozen = freeze(con, 'link-state', radar='ai-engineering', period='primary',
                        language='en', items=[lead], collection={
                            'linked_publications': {'outcomes': [
                                {'url': 'https://unknown.example/paper', 'state': 'deferred_budget',
                                 'error_code': 'daily_budget'}]}}, now=lambda: 1000)
        self.assertEqual(frozen['event_candidates'][0]['unresolved_links'][0]['reason'], 'daily_budget')

    def test_denied_duplicate_and_cyclic_link_outcomes_keep_machine_reasons(self):
        lead = item('https://example.org/lead', 'OpenAI reports an evaluation',
                    'OpenAI reports an evaluation with measured results and methods. '
                    'Links https://example.org/denied https://example.org/duplicate '
                    'https://example.org/cycle https://example.org/lead')
        outcomes = {
            'https://example.org/denied': {'state': 'restricted', 'reason': 'robots_denial'},
            'https://example.org/duplicate': {'state': 'duplicate', 'reason': 'already_collected'},
            'https://example.org/cycle': {'state': 'deferred', 'reason': 'cycle_detected'},
        }
        links = {row['url']: row for row in event_candidates([lead], link_outcomes=outcomes)[0]['unresolved_links']}
        self.assertEqual(links['https://example.org/denied']['reason'], 'robots_denial')
        self.assertEqual(links['https://example.org/duplicate']['state'], 'duplicate')
        self.assertEqual(links['https://example.org/cycle']['reason'], 'cycle_detected')
        self.assertEqual(links['https://example.org/lead']['reason'], 'already_collected_or_cycle')

    def test_linked_events_do_not_create_new_item_or_network_attempt(self):
        source = item('https://example.org/a', 'OpenAI announces a safety study',
                      'OpenAI announces a safety study with a bounded evaluation and detailed limitations.')
        import tempfile
        from pathlib import Path
        from radar.app import Application
        from radar.editions import freeze
        with tempfile.TemporaryDirectory() as tmp, Application(Path(tmp) / 'data') as app:
            before = app.attempts
            freeze(app.con, 'no-event-fetch', radar='ai-engineering', period='primary',
                   language='en', items=[source], now=app.now)
            self.assertEqual(app.attempts, before)
            self.assertFalse(app.approved())

    def test_window_is_bounded(self):
        with self.assertRaises(ValueError):
            event_candidates([], window_seconds=365 * 86400)

    def test_duplicate_materials_do_not_create_independent_evidence(self):
        source = item('https://example.org/a', 'OpenAI reports a safety evaluation',
                      'OpenAI reports a safety evaluation with methods, measured results, and limitations.')
        duplicate = Item(source.source, source.url, source.title, source.published_at,
                         author=source.author, description=source.description,
                         channel_provenance=(('second-channel', 'sources:second', False),))
        bundle, = event_candidates([source, duplicate])
        self.assertEqual(len(bundle['evidence_ids']), 1)
        self.assertEqual(len(bundle['provenance']), 1)
        self.assertEqual(bundle['provenance'][0]['channel_ids'], ['feed', 'second-channel'])
        self.assertEqual(related_item_groups([source, duplicate]), [[0, 1]])

    def test_event_identity_is_order_stable_and_evidence_sensitive(self):
        first = item('https://example.org/a', 'OpenAI announces a safety evaluation',
                     'OpenAI announces a safety evaluation with reported methods and limits.')
        second = item('https://example.net/b', 'OpenAI announces a safety evaluation',
                      'OpenAI announces a safety evaluation with reported methods and limits.', source='second')
        forward = event_candidates([first, second])
        reverse = event_candidates([second, first])
        self.assertEqual([row['event_id'] for row in forward], [row['event_id'] for row in reverse])
        changed = item(first.url, first.title, first.description + ' Updated results.', source=first.source)
        self.assertNotEqual(event_candidates([first])[0]['evidence_ids'],
                            event_candidates([changed])[0]['evidence_ids'])


if __name__ == '__main__':
    unittest.main()
