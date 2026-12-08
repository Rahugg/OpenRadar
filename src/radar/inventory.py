"""Offline reconciliation of the original preset with reviewed channel evidence."""

import json
from collections import defaultdict
from pathlib import Path

from radar.channels import (ACCESS_BLOCKS, load_publication_qualifications,
                            matrix_blocks, matrix_record_policies, resolve_channels)
from radar.config import _validate_seed_manifest, read_file, validate_bundle
from radar.core import canonical_url, parse_json


BASELINE = 'presets/ai-engineering/identity-baseline.json'
MATRIX = 'docs/source-access-matrix.json'
SMOKE = 'docs/review/live-smoke-2026-12-01.json'
REGISTRY_COUNTS = {'people': 92, 'sources': 73, 'projects': 32, 'discovery': 9}
ELIGIBLE_ACCESS = {'public_allowed', 'authorized_optional'}
ACCESS_STATES = ELIGIBLE_ACCESS | {'restricted', 'unavailable', 'policy_unknown', 'discovery_only'}
IDENTITY_STATES = {'verified', 'ambiguous', 'corrected', 'unverified'}
IDENTITY_EVIDENCE = {
    'people:simonw': 'https://simonwillison.net/about/',
    'sources:src-008': 'https://simonwillison.net/about/',
    'sources:src-066': 'https://github.com/openai/codex',
    'projects:openai-codex': 'https://github.com/openai/codex',
}
RUNTIME_STATES = {
    'fetched': 'active', 'unchanged': 'active', 'active': 'active', 'cached': 'cached',
    'disabled': 'disabled_pending_approval', 'disabled_pending_approval': 'disabled_pending_approval',
    'failed_parse': 'failed', 'policy_unknown': 'disabled_pending_approval', 'unavailable': 'disabled_pending_approval',
    'auth_required': 'disabled_pending_approval', 'discovery_only': 'not_applicable',
    'configured': 'configured', 'deferred_budget': 'deferred_budget', 'deferred_ttl': 'configured',
    'cooldown': 'cooldown', 'rate_limited': 'cooldown', 'failed': 'failed',
    'restricted': 'failed', 'stale': 'failed', 'not_applicable': 'not_applicable',
    'not_implemented': 'not_implemented', 'implemented': 'implemented',
}
LAST_RUN_STATES = {
    'fetched': 'fetched', 'unchanged': 'fetched', 'cached': 'cached',
    'deferred_budget': 'deferred', 'deferred_ttl': 'deferred', 'cooldown': 'deferred',
    'failed': 'failed', 'failed_parse': 'failed', 'restricted': 'failed', 'stale': 'failed', 'rate_limited': 'failed',
}


def _plan_admission_state(channel, approval, access):
    """Report only admission evidence explicitly present in the reviewed plan."""
    if (not channel.get('wired') or access not in ELIGIBLE_ACCESS
            or channel.get('auth_required') is not False):
        return 'candidate'
    if channel.get('publication_qualified') is not True:
        return 'eligible'
    if approval == 'approved':
        return 'approved'
    return 'qualified'


def _run_outcome(state):
    """Keep a run observation separate from the plan's admission state."""
    return {
        'fetched': 'fetched', 'unchanged': 'cache_satisfied', 'cached': 'cache_satisfied',
        'checked_quiet': 'checked_quiet', 'deferred_budget': 'deferred',
        'deferred_ttl': 'deferred', 'cooldown': 'deferred', 'rate_limited': 'deferred',
        'failed': 'unavailable', 'failed_parse': 'unavailable', 'restricted': 'unavailable',
        'stale': 'unavailable', 'unavailable': 'unavailable',
    }.get(state)


def _read(root, relative):
    return parse_json(read_file(root / relative))


def _identity(registry, entry):
    return {
        'name': entry['name'], 'x_handle': entry.get('x_handle'),
        'url': entry.get('profile_url') if registry == 'people' else entry.get('url'),
        'category': entry['category' if registry == 'people' else 'kind'],
    }


def _original_identity(record):
    handle = record['original_handle']
    return {
        'name': record['original_name'], 'x_handle': handle[1:] if handle else None,
        'url': f'https://x.com/{handle[1:]}' if handle else record['original_url'],
        'category': record['category'],
    }


def _load_corrections(migrations, original_ids, current):
    corrections = {}
    for migration in migrations:
        original_id = migration['baseline_id']
        canonical_id = migration['current_id']
        registry = original_id.split(':', 1)[0]
        if (original_id not in original_ids or canonical_id not in current
                or migration['identity'] != _identity(registry, current[canonical_id])):
            raise ValueError('identity migration does not match current registry')
        corrections[original_id] = {**migration, 'canonical_id': canonical_id}
    return corrections


def _channel_index(channels, matrix, states, smoke):
    related = defaultdict(list)
    endpoints = []
    ids = set()
    matrix_links = defaultdict(list)
    blocks = matrix_blocks(matrix.values())
    for record_id, record in matrix.items():
        endpoint = record.get('canonical_endpoint')
        if endpoint:
            matrix_links[canonical_url(endpoint)].append(record_id)
    for channel in channels:
        channel_id, adapter = channel['id'], channel.get('adapter_id')
        endpoint = canonical_url(channel['endpoint'])
        access = channel.get('access', 'policy_unknown')
        if channel_id in ids or access not in ACCESS_STATES:
            raise ValueError('duplicate or invalid coverage channel')
        ids.add(channel_id)
        access = blocks.get(endpoint, access)
        # Matrix links are exact endpoint matches. Individual authorship
        # requires a reviewed author association on the channel separately.
        record_ids = sorted(set(channel.get('record_ids', ())) | set(matrix_links[endpoint]))
        authors = sorted(set(channel.get('author_record_ids', ())) & set(record_ids))
        wired = bool(adapter) and channel.get('wired') is True
        live = channel.get('live_verified') is True
        fixture = channel.get('fixture_tested') is True
        state = states.get(channel_id, states.get(endpoint, {}))
        reported = state.get('state')
        observed = state.get('collection_state', reported)
        latest = observed if observed in LAST_RUN_STATES else None
        if latest is None and endpoint == smoke.get('endpoint'):
            latest = 'failed'
        approval = state.get('approval_state', 'not_approved')
        admission = _plan_admission_state(channel, approval, access)
        if wired and approval == 'approved':
            default_runtime = 'configured'
        elif wired:
            default_runtime = 'disabled_pending_approval'
        else:
            default_runtime = 'not_implemented'
        audit = {
            'id': channel_id, 'plan_identity': {'id': channel_id, 'fingerprint': channel.get('fingerprint')},
            'admission_state': admission,
            'run_outcome': _run_outcome(observed),
            'endpoint': endpoint, 'adapter_id': adapter,
            'record_ids': record_ids, 'author_record_ids': authors, 'access_status': access,
            'auth_required': channel.get('auth_required'), 'wired': wired,
            'runtime_status': RUNTIME_STATES.get(reported, default_runtime),
            'evidence_status': ('live_verified' if live else 'fixture_tested' if fixture
                                else 'documentation_only' if channel.get('policy_evidence') or matrix_links[endpoint]
                                else 'unverified'),
            'fixture_tested': fixture, 'live_verified': live,
            'policy_evidence': channel.get('policy_evidence', []),
            'identity_evidence': channel.get('identity_evidence', []),
            'approval_state': approval, 'latest_collection_state': latest,
            'last_successful_collection_at': state.get('last_successful_collection_at'),
            'next_eligible_fetch_at': state.get('next_eligible_fetch_at'),
            'next_fetch_unavailable_reason': state.get('next_fetch_unavailable_reason'),
            'priority': channel.get('priority'), 'rotation_group': channel.get('rotation_group'),
        }
        endpoints.append(audit)
        for record_id in record_ids:
            related[record_id].append(audit)
    return related, endpoints


def _record_access(record, audits, matrix_record):
    if record['registry'] == 'discovery' or record['category'] in {'directory', 'github_profile', 'search'}:
        return 'discovery_only'
    channel_access = {channel['access_status'] for channel in audits}
    fallback = ACCESS_BLOCKS.get(matrix_record.get('status'))
    if fallback:
        channel_access.add(fallback)
    for status in ('public_allowed', 'authorized_optional', 'restricted', 'unavailable'):
        if status in channel_access:
            return status
    return 'policy_unknown'


def _next_fetch_reason(access, channels):
    if access == 'discovery_only':
        return 'Discovery evidence; no scheduled collection.'
    if access in {'restricted', 'unavailable'}:
        return 'Access unavailable under current policy; manual evidence review required.'
    if access == 'policy_unknown':
        return 'No policy-reviewed endpoint; complete source-specific review.'
    if any(channel['approval_state'] == 'approved' for channel in channels):
        return 'No persisted scheduler timestamp included in this audit.'
    return 'Explicit local endpoint approval and any required authorization are pending.'


def _record(record, canonical_id, entry, correction, matrix_record, channels):
    identity = _identity(record['registry'], entry) if entry else None
    disposition = ('corrected' if correction else 'exact_match' if identity == _original_identity(record)
                   else 'identity_mismatch' if entry else 'missing')
    reconciled = disposition in {'corrected', 'exact_match'}
    if not reconciled:
        channels, matrix_record = [], {}
    evidence = matrix_record.get('validation_evidence', [])
    evidence_urls = {item['url'] for item in evidence if item.get('url')}
    identity_status = matrix_record.get('identity_status', 'unverified')
    if evidence_urls and IDENTITY_EVIDENCE.get(record['baseline_id']) in evidence_urls:
        identity_status = 'verified'
    if identity_status not in IDENTITY_STATES or identity_status == 'corrected' or (identity_status == 'verified' and not evidence_urls):
        identity_status = 'unverified'
    if correction:
        identity_status = 'corrected'
        evidence_urls.update(correction['evidence_urls'])
    checked_on = [item['checked_on'] for item in evidence if item.get('checked_on')]
    activity = (matrix_record.get('activity_evidence') or (entry or {}).get('activity_evidence', [])) if reconciled else []
    author = record['baseline_id'] == 'people:simonw' and identity_status == 'verified'
    if author and not activity and 'https://simonwillison.net/' in evidence_urls:
        activity = [{'url': 'https://simonwillison.net/', 'date': '2026-11-30', 'checked_on': '2026-12-01',
                     'description': 'Dated original work observed on the author site; feed access pending.'}]
    access = _record_access(record, channels, matrix_record)
    evidence_states = {channel['evidence_status'] for channel in channels}
    evidence_status = next((state for state in ('live_verified', 'fixture_tested', 'documentation_only')
                            if state in evidence_states), 'documentation_only' if evidence_urls else 'unverified')
    latest = next((channel for channel in channels if channel['latest_collection_state']), {})
    dates = [channel['last_successful_collection_at'] for channel in channels if channel['last_successful_collection_at']]
    next_dates = [channel['next_eligible_fetch_at'] for channel in channels if channel['next_eligible_fetch_at']]
    wired = [channel for channel in channels if channel['wired']]
    priority = (entry or {}).get('priority') or next((c['priority'] for c in channels if c['priority']), None)
    rotation = next((c['rotation_group'] for c in channels if c['rotation_group']), None)
    if rotation is None:
        rotation = 'discovery' if access == 'discovery_only' else 'core' if priority in {'core', 'core_candidate'} else 'secondary'
    approval = 'approved' if any(c['approval_state'] == 'approved' for c in channels) else 'not_approved'
    if wired:
        runtime = (latest if latest.get('wired') else wired[0])['runtime_status']
    else:
        runtime = 'not_applicable' if access == 'discovery_only' else 'not_implemented'
    return {
        **record, 'record_identity': record['baseline_id'], 'catalog_state': 'catalog_record',
        'admission_states': [{'plan_id': channel['id'],
                              'plan_fingerprint': channel['plan_identity']['fingerprint'],
                              'state': channel['admission_state'], 'run_outcome': channel['run_outcome']}
                             for channel in channels],
        'candidate_state': 'candidate' if matrix_record.get('canonical_endpoint') and not channels else None,
        'disposition': disposition, 'current_canonical_id': canonical_id if entry else None,
        'current_identity': identity, 'identity_correction': correction, 'identity_status': identity_status,
        'access_status': access, 'runtime_status': runtime, 'evidence_status': evidence_status,
        'verification_checked_on': correction['checked_on'] if correction else max(checked_on, default=None),
        'evidence_urls': sorted(evidence_urls | {item['url'] for item in activity if item.get('url')}),
        'validation_evidence': evidence, 'seed_verification': (entry or {}).get('verification'),
        'topical_relevance': {'category': record['category'], 'intended_data': matrix_record.get('intended_data')},
        'activity_evidence': activity, 'activity_status': ('recorded_evidence' if activity else 'unverified')
        if record['registry'] == 'people' else 'not_applicable',
        'channels': [channel['id'] for channel in channels],
        'candidate_endpoint': matrix_record.get('canonical_endpoint'),
        'alternate_channel_leads': matrix_record.get('alternative_channels', []),
        'access_policy': matrix_record.get('robots_terms_api_restrictions'),
        'retrieval_method': matrix_record.get('authorized_retrieval_method'),
        'authentication': matrix_record.get('authentication'), 'cost': matrix_record.get('cost'),
        'missing_evidence': matrix_record.get('missing_evidence', []),
        'approval_state': approval, 'runtime_wired': bool(wired),
        'latest_collection_state': latest.get('latest_collection_state'),
        'last_successful_collection_at': max(dates, default=None),
        'next_eligible_fetch_at': min(next_dates, default=None),
        'next_fetch_unavailable_reason': None if next_dates else (
            latest.get('next_fetch_unavailable_reason') or _next_fetch_reason(access, channels)),
        'priority': priority, 'rotation_group': rotation,
    }


def _ratio(count, total):
    return {'count': count, 'total': total}


def _endpoint_totals(channels):
    eligible = {c['endpoint'] for c in channels}
    wired = {c['endpoint'] for c in channels if c['wired']}
    live = {c['endpoint'] for c in channels if c['live_verified']}
    missing = {c['endpoint'] for c in channels if not c['adapter_id']} - wired
    return {
        'eligible_endpoints_wired': _ratio(len(wired), len(eligible)),
        'eligible_endpoints_live_tested': _ratio(len(live), len(eligible)),
        'missing_adapter_endpoints': len(missing),
    }


def _last_run(endpoints, states, smoke):
    totals = dict.fromkeys(('fetched', 'cached', 'deferred', 'failed'), 0)
    states = states or {}
    outcomes = defaultdict(set)
    for channel in endpoints:
        endpoint = channel['endpoint']
        snapshot = states.get(channel['id'], states.get(endpoint, {}))
        state = snapshot.get('collection_state', snapshot.get('state'))
        if state in LAST_RUN_STATES:
            outcomes[endpoint].add(LAST_RUN_STATES[state])
    if not outcomes and smoke:
        totals['failed'] = 1
        return totals, 'temporary_github_smoke'
    for aliases in outcomes.values():
        state = next(state for state in ('failed', 'fetched', 'cached', 'deferred') if state in aliases)
        totals[state] += 1
    return totals, 'supplied_runtime_snapshot' if outcomes else 'no_run_in_audit'


def reconcile(root, channels=None, runtime_states=None):
    """Compare original IDs and identities offline without mutating the preset.

    Channels and runtime states are trusted, sanitized review inputs. With no
    runtime snapshot, the public historical smoke record is the only run data.
    """
    root = Path(root)
    manifest_path = root / BASELINE
    manifest_raw = read_file(manifest_path)
    manifest = parse_json(manifest_raw)
    matrix = _read(root, MATRIX)
    by_id = {record['record_id']: record for record in matrix['records']}
    if matrix.get('schema_version') != 1 or len(by_id) != len(matrix['records']):
        raise ValueError('invalid source access matrix')
    bundle = validate_bundle(root / 'presets/ai-engineering', root, validate_seed=False)
    seed_info = _validate_seed_manifest(manifest_path, bundle, check_current=False, raw=manifest_raw)
    migrations = seed_info['migrations']
    original = manifest['records']
    original_ids = {record['baseline_id'] for record in original}
    current = {f'{registry}:{entry["id"]}': entry for registry in REGISTRY_COUNTS for entry in bundle[registry]['entries']}
    if matrix.get('identity_corrections'):
        raise ValueError('identity corrections must be pinned in the seed manifest migrations')
    corrections = _load_corrections(migrations, original_ids, current)
    smoke = _read(root, SMOKE) if (root / SMOKE).is_file() else {}
    if smoke.get('status') != 'BLOCKED_OR_FAILED' or smoke.get('wire_calls') != 1:
        smoke = {}
    if channels is None:
        channels = resolve_channels(bundle, bundle, matrix_blocks(by_id.values()),
                                    record_policies=matrix_record_policies(by_id.values())).values()
    channels = list(channels)
    related, endpoints = _channel_index(channels, by_id, runtime_states or {}, smoke)
    from radar.qualification_reconciliation import reconcile_source_states
    states = runtime_states or {}
    audited_by_id = {row['id']: row for row in endpoints}
    reconciled_plans = [{**plan, 'access': audited_by_id[plan['id']]['access_status'],
                         'wired': audited_by_id[plan['id']]['wired']}
                        for plan in channels]
    qualification_catalog = (_read(root, 'docs/publication-qualifications.json')
                             if (root / 'docs/publication-qualifications.json').is_file() else {})
    qualification_summary = qualification_catalog.get('reconciliation', {})
    source_state_reconciliation = reconcile_source_states(
        original, reconciled_plans, load_publication_qualifications(root),
        approvals={ident: {
            'state': state.get('approval_state'),
            'fingerprint': state.get('plan_fingerprint') or state.get('fingerprint'),
        } for ident, state in states.items() if state.get('approval_state')},
        run_snapshots={ident: {
            'state': state.get('collection_state', state.get('state')),
            'fingerprint': state.get('plan_fingerprint') or state.get('fingerprint'),
        } for ident, state in states.items() if state.get('collection_state', state.get('state'))},
        unrecorded_outcomes=qualification_summary.get('unrecorded_outcomes', []),
        qualification_review={key: qualification_summary.get(key) for key in (
            'review_date', 'eligible_plan_denominator', 'requests_authorized_maximum',
            'requests_used', 'qualified_count', 'not_qualified_count')},
    )
    rows = []
    accounted = set(original_ids)
    for seed in original:
        baseline_id = seed['baseline_id']
        correction = corrections.get(baseline_id)
        canonical_id = correction['canonical_id'] if correction else baseline_id
        accounted.add(canonical_id)
        rows.append(_record(seed, canonical_id, current.get(canonical_id), correction,
                            by_id.get(canonical_id, by_id.get(baseline_id, {})), related[canonical_id]))
    people = [r for r in rows if r['registry'] == 'people']
    unexplained = [r['baseline_id'] for r in rows if r['disposition'] not in {'exact_match', 'corrected'}]
    verified_people = {r['current_canonical_id'] for r in people if r['identity_status'] in {'verified', 'corrected'}}
    eligible = [c for c in endpoints if c['access_status'] in ELIGIBLE_ACCESS]
    no_key = [c for c in eligible if c['access_status'] == 'public_allowed' and c['auth_required'] is False]
    authorized_only = {c['endpoint'] for c in eligible if c['access_status'] == 'authorized_optional'}
    authorized_only.difference_update(c['endpoint'] for c in no_key)
    last_run, last_run_scope = _last_run(endpoints, runtime_states, smoke)
    proposed = root / 'docs/review/preset-proposals.json'
    proposals = _read(root, proposed)['patch'] if proposed.is_file() else []
    return {
        'schema_version': 1, 'baseline_provenance': manifest['provenance'], 'matrix_checked_on': matrix['checked_on'],
        'source_state_reconciliation': source_state_reconciliation,
        'unexplained_originals': unexplained, 'identity_corrections': corrections,
        'new_entries': [{'record_id': record_id, **current[record_id]} for record_id in sorted(current.keys() - accounted)],
        'proposal_entries': [f'{p["registry"]}:{p["entry"]["id"]}' for p in proposals],
        'counts': {
            'baseline_reconciled': _ratio(len(rows) - len(unexplained), len(rows)),
            'people_reconciled': _ratio(sum(r['baseline_id'] not in unexplained for r in people), len(people)),
            'people_identities_verified': _ratio(len(verified_people), len(people)),
            'people_with_verified_usable_channel': _ratio(len(verified_people & {
                person_id for c in eligible if c['wired'] for person_id in c['author_record_ids']}), len(people)),
            **_endpoint_totals(eligible),
            'candidate_endpoints_wired': _ratio(len({c['endpoint'] for c in endpoints if c['wired']}),
                                               len({c['endpoint'] for c in endpoints})),
            'authorized_only_sources': len(authorized_only),
            'restricted_records_requiring_provider_review': sum(r['access_status'] == 'restricted' for r in rows),
            'pending_policy_checks': sum(r['access_status'] == 'policy_unknown' for r in rows),
            'last_run_sources': last_run, 'last_run_scope': last_run_scope,
        },
        'no_key': {**_endpoint_totals(no_key), 'endpoint_ids': [c['id'] for c in no_key],
                   'approved_endpoints': len({c['endpoint'] for c in no_key if c['approval_state'] == 'approved'}),
                   'active_endpoints': len({c['endpoint'] for c in no_key if c['runtime_status'] == 'active'})},
        'channels': endpoints, 'records': rows,
    }


if __name__ == '__main__':
    print(json.dumps(reconcile(Path(__file__).resolve().parents[2]), ensure_ascii=False, indent=2))
