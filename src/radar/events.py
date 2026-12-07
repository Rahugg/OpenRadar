"""Bounded, deterministic event candidates from already collected publications.

This module never fetches URLs or changes source approval. It returns a stable
handoff bundle for the local edition composer.
"""
import hashlib
import json
import re
from datetime import datetime

from radar.core import Item
from radar.editorial import substantive_tool_update

RULE_VERSION = 'event-links-entity-action-time-2'
DEFAULT_WINDOW_SECONDS = 7 * 24 * 60 * 60
MAX_EVENT_ITEMS = 2004
MAX_POSSIBLE_RELATIONS = 2000
_ACTIONS = frozenset({
    'announce', 'announces', 'announced', 'release', 'releases', 'released',
    'launch', 'launches', 'launched', 'publish', 'publishes', 'published',
    'find', 'finds', 'found', 'show', 'shows', 'showed', 'report', 'reports',
    'reported', 'test', 'tests', 'tested', 'measure', 'measures', 'measured',
    'warn', 'warns', 'warned', 'disclose', 'discloses', 'disclosed',
    'introduce', 'introduces', 'introduced', 'open', 'opens', 'opened',
    'объявил', 'объявила', 'выпустил', 'выпустила', 'запустил', 'запустила',
    'опубликовал', 'опубликовала', 'нашёл', 'нашла', 'показал', 'показала',
    'сообщил', 'сообщила', 'проверил', 'проверила', 'измерил', 'измерила',
})
_VERSION_ONLY = re.compile(r'^v?\d+\.\d+(?:\.\d+)?(?:[-+][\w.-]+)?$', re.I)
_NOTICE = re.compile(r'^(?:release notes?|changelog|version|обновление|список изменений)\b', re.I)
_BOT = re.compile(r'\b(?:bot|automation|noreply|github-actions)\b', re.I)
_WORD = re.compile(r"[A-Za-zА-Яа-яЁё][\w.+#-]{2,}", re.UNICODE)
_ENTITY_STOP = {
    'The', 'A', 'An', 'In', 'On', 'At', 'For', 'From', 'With', 'New', 'Latest',
    'Agent', 'Agents', 'Model', 'Models', 'AI', 'LLM', 'Research', 'Researchers',
    'Study', 'Paper', 'Tool', 'Tools', 'Company', 'Team', 'Update', 'Release',
    'В', 'На', 'Для', 'Это', 'Новый', 'Новая', 'ИИ', 'Модель', 'Исследование',
    'Исследователи', 'Компания', 'Команда', 'Обновление', 'Релиз',
}
_EVENT_STOP = {'a', 'an', 'and', 'at', 'by', 'for', 'from', 'in', 'into', 'is', 'of', 'on', 'the', 'to', 'with',
               'new', 'latest', 'first', 'second', 'update', 'updated', 'version', 'support', 'supports', 'model', 'models',
               'в', 'во', 'на', 'для', 'из', 'к', 'с', 'по', 'новый', 'новая', 'первый', 'второй', 'версия'}


def _stable_id(item):
    raw = json.dumps([item.source, item.external_id, item.url, item.version,
                      item.published_at, item.title, item.description], ensure_ascii=False,
                     separators=(',', ':'))
    return 'EV' + hashlib.sha256(raw.encode()).hexdigest()[:20]


def _date(item):
    value = item.published_at or item.submitted_at
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace('Z', '+00:00')).timestamp()
    except (ValueError, OverflowError):
        return None


def _references(item):
    from radar.newspaper import _references as references
    return references(item)


def _entities(title):
    # Keep only explicit named tokens/phrases from the title. Generic topic
    # words are not sufficient to join two event candidates.
    values = re.findall(r'(?<!\w)(?:[A-Z][A-Za-z0-9.+#-]*|[А-ЯЁ][а-яё]+)(?:\s+[A-Z][A-Za-z0-9.+#-]*)*', title)
    return {re.sub(r'\s+', ' ', value).casefold() for value in values
            if value.split()[0] not in _ENTITY_STOP and len(value) > 2}


def _actions(text):
    words = {word.casefold() for word in _WORD.findall(text)}
    if 'test' in words and not re.search(r'\btests?\b(?!\s+set)|\btested\b', text, re.I):
        words.remove('test')
    return words & _ACTIONS


def _event_terms(title, entities, actions):
    words = {word.casefold() for word in _WORD.findall(title)}
    named = {part for entity in entities for part in entity.split()}
    return words - named - actions - _EVENT_STOP


def _substantive(item):
    if not item.title.strip() or len(item.description.split()) < 8:
        return False
    if _BOT.search(item.author) or _VERSION_ONLY.fullmatch(item.title.strip()):
        return False
    if _NOTICE.search(item.title.strip()) and not substantive_tool_update(item):
        return False
    if re.match(r'^(?:release|changelog|release notes)\s*:', item.description.strip(), re.I):
        return False
    return True


def event_candidates(items, *, window_seconds=DEFAULT_WINDOW_SECONDS,
                     link_outcomes=None):
    """Build stable event bundles from selected, collected Item records.

    `items` must already be selected from approved collection plans. Candidate
    eligibility here never grants collection or follow-up permission.
    """
    if type(window_seconds) is not int or not 0 < window_seconds <= 31 * 86400:
        raise ValueError('invalid event window')
    if len(items) > MAX_EVENT_ITEMS:
        raise ValueError('event candidate item limit')
    link_outcomes = link_outcomes or {}
    candidates = []
    for index, item in enumerate(items):
        if not isinstance(item, Item) or not item.source or not _substantive(item):
            continue
        normalized_description = re.sub(r'\W+', ' ', item.description.casefold()).strip()
        candidates.append({
            'index': index, 'evidence_id': _stable_id(item), 'source_id': item.source,
            'channel_ids': sorted({row[0] for row in item.channel_provenance if row and row[0]}),
            'author': item.author or None, 'published_at': item.published_at,
            'date_state': 'dated' if _date(item) is not None else 'undated',
            'url': item.url, 'title': item.title, 'item': item,
            'entities': _entities(item.title), 'actions': _actions(item.title + ' ' + item.description),
            'references': _references(item), 'timestamp': _date(item),
            'text_fingerprint': hashlib.sha256(normalized_description.encode()).hexdigest(),
            'text_length': len(normalized_description),
        })
        candidates[-1]['event_terms'] = _event_terms(item.title, candidates[-1]['entities'],
                                                     candidates[-1]['actions'])
    by_evidence = {}
    for row in candidates:
        previous = by_evidence.get(row['evidence_id'])
        if previous is None:
            by_evidence[row['evidence_id']] = row
        else:
            previous['channel_ids'] = sorted(set(previous['channel_ids']) | set(row['channel_ids']))
    candidates = sorted(by_evidence.values(), key=lambda row: (row['evidence_id'], row['index']))

    parent = list(range(len(candidates)))
    links = []
    possible = []
    possible_truncated = False
    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i, lead in enumerate(candidates):
        for j in range(i + 1, len(candidates)):
            other = candidates[j]
            left_refers = other['url'] in lead['references']
            right_refers = lead['url'] in other['references']
            shared_refs = left_refers or right_refers
            if shared_refs:
                left_root, right_root = root(i), root(j)
                if left_root != right_root:
                    parent[right_root] = left_root
                    if left_refers and not right_refers:
                        referrer, target = lead, other
                    elif right_refers and not left_refers:
                        referrer, target = other, lead
                    else:
                        referrer, target = None, None
                    links.append((i, j, 'exact_reference',
                                  ['canonical_reference'] if referrer else ['mutual_canonical_reference'],
                                  {'canonical_reference': target['url']} if target else
                                  {'canonical_references': sorted([lead['url'], other['url']])},
                                  referrer['evidence_id'] if referrer else None,
                                  target['evidence_id'] if target else None))
                continue
            if (lead['text_length'] >= 80 and other['text_length'] >= 80 and
                    lead['text_fingerprint'] == other['text_fingerprint']):
                left_root, right_root = root(i), root(j)
                if left_root != right_root:
                    parent[right_root] = left_root
                    links.append((i, j, 'identical_collected_text', ['identical_collected_text'], {}, None, None))
                continue
            shared_entities = lead['entities'] & other['entities']
            shared_actions = lead['actions'] & other['actions']
            shared_terms = lead['event_terms'] & other['event_terms']
            delta = (abs(lead['timestamp'] - other['timestamp'])
                     if lead['timestamp'] is not None and other['timestamp'] is not None else None)
            if shared_entities and shared_actions and shared_terms and delta is not None and delta <= window_seconds:
                left_root, right_root = root(i), root(j)
                if left_root != right_root:
                    parent[right_root] = left_root
                    links.append((i, j, 'entity_action_time', ['canonical_entity', 'action_term', 'event_term', 'time_window'],
                                  {'entities': sorted(shared_entities), 'actions': sorted(shared_actions),
                                   'event_terms': sorted(shared_terms)}, None, None))
            elif shared_entities and (delta is None or delta <= window_seconds):
                if len(possible) < MAX_POSSIBLE_RELATIONS:
                    possible.append((i, j, 'insufficient_match_fields'))
                else:
                    possible_truncated = True

    grouped = {}
    for i in range(len(candidates)):
        grouped.setdefault(root(i), []).append(i)
    bundles = []
    for members in grouped.values():
        rows = sorted((candidates[i] for i in members), key=lambda row: row['evidence_id'])
        evidence_ids = sorted({row['evidence_id'] for row in rows})
        event_id = 'EVT' + hashlib.sha256('|'.join(sorted(evidence_ids)).encode()).hexdigest()[:20]
        member_set = set(members)
        matching = [edge for edge in links if edge[0] in member_set and edge[1] in member_set]
        provenance = []
        for row in rows:
            item = row['item']
            provenance.append({'item_index': row['index'], 'evidence_id': row['evidence_id'], 'source_id': row['source_id'],
                               'channel_ids': row['channel_ids'], 'author': row['author'],
                               'published_at': row['published_at'], 'date_state': row['date_state'],
                               'url': row['url'], 'relevance': 'selected_by_current_radar',
                               'uncertainty': 'candidate_not_fact_or_corroboration'})
        common_origin = []
        seen_text = {}
        for row in rows:
            fingerprint = row['text_fingerprint']
            if row['text_length'] >= 80:
                if fingerprint in seen_text:
                    common_origin.append({'evidence_ids': [seen_text[fingerprint], row['evidence_id']],
                                          'relation': 'identical_collected_text',
                                          'independent_confirmation': False})
                else:
                    seen_text[fingerprint] = row['evidence_id']
        references = sorted(set().union(*(row['references'] for row in rows)))
        resolved_links = []
        unresolved_links = []
        collected_urls = {row['url'] for row in rows}
        referrers_by_url = {url: [row for row in rows if url in row['references']]
                            for url in references}
        for url in references:
            result = link_outcomes.get(url)
            if isinstance(result, dict) and result.get('state') in ('fetched', 'cached', 'unchanged'):
                resolved_links.append({'url': url, 'state': result['state'],
                                       'reason': result.get('reason') or result['state']})
            elif (url in collected_urls and
                  any(row['url'] != url for row in referrers_by_url[url])):
                resolved_links.append({'url': url, 'state': 'collected',
                                       'reason': 'already_in_event_evidence'})
            else:
                state = result.get('state', 'review_required') if isinstance(result, dict) else 'review_required'
                reason = result.get('reason') if isinstance(result, dict) else 'no_approved_article_scope'
                if reason is None:
                    reason = state
                if url in collected_urls:
                    state, reason = 'not_fetched', 'already_collected_or_cycle'
                unresolved_links.append({'url': url, 'state': state, 'reason': reason})
        relationships = []
        for i, j, rule, fields, values, source_evidence_id, target_evidence_id in matching:
            relationship = {'evidence_ids': [candidates[i]['evidence_id'], candidates[j]['evidence_id']],
                            'rule': rule, 'matched_fields': fields,
                            'matched_values': values, 'window_seconds': window_seconds}
            if source_evidence_id and target_evidence_id:
                relationship.update(source_evidence_id=source_evidence_id,
                                    target_evidence_id=target_evidence_id)
            relationships.append(relationship)
        referrers = {edge['source_evidence_id'] for edge in relationships
                     if edge['rule'] == 'exact_reference' and edge.get('source_evidence_id')}
        lead_pool = [row for row in rows if row['evidence_id'] in referrers] or rows
        lead_row = min(lead_pool, key=lambda row: (
            0 if row['timestamp'] is not None else 1,
            -(row['timestamp'] or 0), row['index'], row['evidence_id']))
        lead_evidence_id = lead_row['evidence_id']
        lead_selection = ('explicit_reference_referrer' if referrers else
                          'recent_dated_fallback' if any(row['timestamp'] is not None for row in rows)
                          else 'stable_input_fallback')
        lead_uncertainty = ('candidate_not_fact_or_source_rank' if referrers else
                            'presentation_fallback_no_reference_direction')
        linked_original_evidence_ids = sorted({evidence_id for edge in relationships
                                               if edge['rule'] == 'exact_reference'
                                               and edge.get('source_evidence_id') == lead_evidence_id
                                               for evidence_id in (edge.get('target_evidence_id'),)
                                               if evidence_id})
        bundles.append({'event_id': event_id, 'rule_version': RULE_VERSION,
                        'evidence_ids': evidence_ids, 'lead_evidence_id': lead_evidence_id,
                        'lead_selection': lead_selection, 'lead_uncertainty': lead_uncertainty,
                        'linked_original_evidence_ids': linked_original_evidence_ids,
                        'provenance': provenance, 'relationships': relationships,
                        'common_origin': common_origin, 'contradictions': [],
                        'contradictions_state': 'to_be_assessed_from_supplied_evidence',
                        'resolved_links': resolved_links, 'unresolved_links': unresolved_links,
                        'independence': 'not_established' if not common_origin else 'shared_origin_copy_detected',
                        'possible_related_truncated': possible_truncated})
    for bundle in bundles:
        bundle.setdefault('possible_related', [])
    event_for_evidence = {eid: bundle['event_id'] for bundle in bundles for eid in bundle['evidence_ids']}
    bundle_for_evidence = {eid: bundle for bundle in bundles for eid in bundle['evidence_ids']}
    for i, j, reason in possible:
        left, right = candidates[i], candidates[j]
        relation = {'event_ids': [event_for_evidence[left['evidence_id']],
                                  event_for_evidence[right['evidence_id']]],
                    'status': 'possible_related', 'reason': reason,
                    'matched_entities': sorted(left['entities'] & right['entities']),
                    'matched_actions': sorted(left['actions'] & right['actions']),
                    'window_seconds': window_seconds}
        for eid in (left['evidence_id'], right['evidence_id']):
            bundle_for_evidence[eid]['possible_related'].append(relation)
    return sorted(bundles, key=lambda bundle: bundle['event_id'])


def related_item_groups(items, *, window_seconds=DEFAULT_WINDOW_SECONDS):
    """Indices for definite candidate groups; ambiguous relations stay separate."""
    groups = event_candidates(items, window_seconds=window_seconds)
    indices = {}
    for i, item in enumerate(items):
        indices.setdefault(_stable_id(item), []).append(i)
    result = [sorted(i for eid in bundle['evidence_ids'] for i in indices.get(eid, []))
              for bundle in groups if any(eid in indices for eid in bundle['evidence_ids'])]
    return sorted(result, key=lambda group: group[0])
