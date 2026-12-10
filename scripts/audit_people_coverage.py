#!/usr/bin/env python3
"""Build an offline, evidence-linked audit of the 92 original people."""

import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from radar.channels import (  # noqa: E402
    apply_publication_qualifications,
    bundled_registry,
    load_publication_qualifications,
    resolve_channels,
)
from radar.config import read_file, validate_bundle  # noqa: E402
from radar.core import parse_json  # noqa: E402
from radar.inventory import BASELINE, MATRIX, reconcile  # noqa: E402

STATUSES = {
    'verified_publication_channels',
    'no_verified_free_channel',
    'inconclusive',
    'not_researched',
}


def classify_person(*, qualified, candidate_channels, research_evidence,
                    explicit_no_free_channel_evidence=False):
    """Classify publication coverage without treating a query label as evidence."""
    if qualified:
        return 'verified_publication_channels'
    if candidate_channels and research_evidence:
        return 'inconclusive'
    if explicit_no_free_channel_evidence and research_evidence:
        return 'no_verified_free_channel'
    if research_evidence:
        return 'inconclusive'
    return 'not_researched'


def validate_seed_research_rows(seed_ids, research_records):
    """Reject missing or duplicate research rows for immutable seed identities."""
    seed_ids = set(seed_ids)
    people_rows = [row for row in research_records if row.get('registry') == 'people']
    research_ids = [row.get('record_id') for row in people_rows]
    if len(research_ids) != len(set(research_ids)):
        raise ValueError('duplicate people research matrix identity')
    missing = sorted(seed_ids - set(research_ids))
    if missing:
        raise ValueError(f'missing research matrix rows for seed people: {missing}')


def research_metadata(research):
    """Preserve source-matrix research state without inventing defaults."""
    return {
        'queries_executed': research.get('queries_executed'),
        'research_complete': research.get('research_complete'),
        'no_verified_free_channel_evidence': research.get('no_verified_free_channel_evidence'),
        # Keep proposed, reviewed, policy-pending, and other candidate outcomes
        # distinct in the audit. They are not admitted collection channels.
        'alternative_channels': [dict(row) for row in research.get('alternative_channels', [])
                                 if isinstance(row, dict)],
        'evidence_gaps': list(research.get('missing_evidence', [])),
        'next_research_queries': list(research.get('next_research_queries', [])),
    }


def _load(root, name):
    return parse_json(read_file(root / name))


def audit(root=ROOT):
    root = Path(root)
    baseline = _load(root, BASELINE)
    matrix_doc = _load(root, MATRIX)
    matrix = {row['record_id']: row for row in matrix_doc['records']}
    if len(matrix) != len(matrix_doc['records']):
        raise ValueError('duplicate source access matrix identity')

    bundle, blocks, policies = bundled_registry(root)
    validate_bundle(root / 'presets/ai-engineering', root)
    inventory = reconcile(root)
    plans = resolve_channels(bundle, bundle, blocks, record_policies=policies)
    receipts = load_publication_qualifications(root)
    qualified = apply_publication_qualifications(plans, receipts)
    people = {f'people:{entry["id"]}': entry for entry in bundle['people']['entries']}
    source_registry = {f'sources:{entry["id"]}': entry
                       for entry in bundle['sources']['entries']}

    seeds = [row for row in baseline['records'] if row['registry'] == 'people']
    seed_ids = [row['baseline_id'] for row in seeds]
    if len(seed_ids) != 92 or len(set(seed_ids)) != 92:
        raise ValueError('the immutable people baseline must contain 92 unique identities')
    validate_seed_research_rows(seed_ids, matrix_doc['records'])
    missing = sorted(set(seed_ids) - people.keys())
    if missing:
        raise ValueError(f'missing original people from preset: {missing}')

    rows = []
    for seed in seeds:
        ident = seed['baseline_id']
        entry = people[ident]
        research = matrix.get(ident, {})
        authored = [plan for plan in qualified.values()
                    if ident in plan.get('author_record_ids', [])]
        exact = [plan for plan in authored if plan['publication_qualified']]
        candidate = [plan for plan in authored if not plan['publication_qualified']]
        evidence_rows = (
            [('validation', item) for item in research.get('validation_evidence', [])]
            + [('identity', item) for item in research.get('identity_evidence', [])]
            + [('activity', item) for item in research.get('activity_evidence', [])]
        )
        # A recorded search status alone does not show that a source was opened.
        evidence_rows = [(kind, item) for kind, item in evidence_rows
                         if item.get('url') and (item.get('checked_on') or item.get('observed_on'))]
        negative_finding = research.get('no_verified_free_channel_evidence')
        if (research.get('research_complete') is True
                and isinstance(negative_finding, dict)
                and negative_finding.get('url') and negative_finding.get('checked_on')
                and negative_finding.get('scope')):
            evidence_rows.append(('negative_coverage_finding', {
                **negative_finding,
                'evidence_kind': negative_finding.get('evidence_kind', 'completed_public_channel_search'),
            }))
        status = classify_person(
            qualified=exact, candidate_channels=candidate,
            research_evidence=bool(evidence_rows),
            explicit_no_free_channel_evidence=bool(negative_finding and evidence_rows[-1][0] == 'negative_coverage_finding'),
        )

        evidence = []
        for kind, item in evidence_rows:
            evidence.append({
                'url': item['url'],
                'evidence_type': item.get('evidence_kind', f'{kind}_review'),
                'observed_on': item.get('observed_on') or item.get('checked_on'),
                'publication_date': item.get('publication_date'),
                'scope': item.get('detail', item.get('scope')),
                'source_matrix_record_id': ident,
                **({key: item[key] for key in ('access_class', 'retrieval_method', 'retrieval_scope')
                    if key in item}),
            })

        channels = []
        lineage_by_channel = {
            item['channel_id']: item
            for item in research.get('publication_lineage', [])
            if isinstance(item, dict) and item.get('channel_id')
        }
        for plan in sorted(authored, key=lambda item: item['id']):
            receipt = receipts.get(plan['id']) if plan['publication_qualified'] else None
            lineage = lineage_by_channel.get(plan['id'])
            channel = {
                'channel_id': plan['id'],
                'endpoint': plan['endpoint'],
                'adapter': plan['adapter_id'],
                'person_id': ident,
                # Preserve the exact preset associations for attribution audits.
                # These IDs establish registry links, not syndication lineage.
                'associated_record_ids': sorted(plan.get('record_ids', [])),
                'lineage': dict(lineage) if lineage else {
                    'state': 'not_recorded',
                    'relationships': [],
                    'reason': (
                        'The offline source matrix and qualification receipt do not '
                        'contain publication-pair syndication or common-origin evidence.'
                    ),
                },
                'access_class': plan['access'],
                'publication_scope': (
                    'Dated substantive publications observed in the exact-plan qualification sample.'
                    if plan['publication_qualified'] else
                    'Unverified; no current exact-plan qualification receipt.'
                ),
                'publication_qualified': bool(plan['publication_qualified']),
                'runtime_admission': 'qualification_only_not_activation',
            }
            if receipt:
                channel['qualification'] = {
                    'checked_on': _load(root, 'docs/publication-qualifications.json')['checked_on'],
                    'evidence_url': receipt['sample']['url'],
                    'evidence_type': 'exact_plan_publication_qualification',
                    'published_at': receipt['sample']['published_at'],
                    'substantive_dated_items': receipt['substantive_dated_items'],
                    'fingerprint': receipt['fingerprint'],
                    'provided_text_characters': receipt['sample']['provided_text_characters'],
                }
                evidence.append({
                    'url': receipt['sample']['url'],
                    'evidence_type': 'exact_plan_publication_qualification',
                    'observed_on': _load(root, 'docs/publication-qualifications.json')['checked_on'],
                    'publication_date': receipt['sample']['published_at'],
                    'scope': f"{receipt['substantive_dated_items']} dated substantive items from {plan['endpoint']}",
                    'channel_id': plan['id'],
                    'source_matrix_record_id': ident,
                    'access_class': plan['access'],
                })
            else:
                channel['reason'] = (
                    'No current exact endpoint, adapter, and fingerprint qualification receipt.'
                )
            channels.append(channel)

        if status == 'verified_publication_channels' and not any(
                channel.get('qualification') for channel in channels):
            raise ValueError(f'{ident} is verified without a qualification receipt')
        if status not in STATUSES:
            raise ValueError(f'invalid person coverage status for {ident}')
        evidence = [item for item in evidence if item.get('url')]
        last_evidence_date = max((item['observed_on'] for item in evidence), default=None)
        rows.append({
            'person_id': ident,
            'name': entry['name'],
            'baseline_member': True,
            'terminal_research_status': status,
            'research_status': research.get('research_status', 'not_researched'),
            'identity_status': research.get('identity_status', 'unverified'),
            # A terminal coverage label must not erase the research trail.
            **research_metadata(research),
            'last_evidence_observed_on': last_evidence_date,
            'evidence': evidence,
            'channels': channels,
            'reason': (
                None if status == 'verified_publication_channels' else
                '; '.join(research.get('missing_evidence', [])) or
                ('No reviewed author channel is represented in the bundled channel registry.'
                 if not authored else
                 'Candidate author channels lack a current exact-plan qualification receipt.')
            ),
            'next_review_state': {
                'verified_publication_channels': 'recheck_on_preset_or_qualification_change',
                'no_verified_free_channel': 'new_public_evidence_required',
                'inconclusive': 'resolve_candidate_identity_access_or_qualification',
                'not_researched': 'research_not_started',
            }[status],
        })

    counts = Counter(row['terminal_research_status'] for row in rows)
    if sum(counts.values()) != 92:
        raise ValueError('terminal coverage states do not reconcile to the 92-person denominator')
    additions = sorted(set(people) - set(seed_ids))
    qualification_date = _load(root, 'docs/publication-qualifications.json')['checked_on']
    matrix_date = matrix_doc.get('checked_on')
    checked_on = max(date.fromisoformat(value) for value in (qualification_date, matrix_date) if value)
    latest_row_evidence = max(
        (date.fromisoformat(row['last_evidence_observed_on']) for row in rows
         if row['last_evidence_observed_on']), default=None,
    )
    qualified_channels = [channel for row in rows for channel in row['channels']
                          if channel['publication_qualified']]
    unqualified_channels = [channel for row in rows for channel in row['channels']
                            if not channel['publication_qualified']]
    source_records = [row for row in matrix_doc['records'] if row.get('registry') == 'sources']
    source_status_counts = Counter(row.get('status', 'not_recorded') for row in source_records)
    source_inventory_records = []
    source_kind_counts = Counter()
    source_kind_status_counts = {}
    for source in sorted(source_records, key=lambda row: row['record_id']):
        registry = source_registry.get(source['record_id'], {})
        kind = registry.get('kind') or 'not_classified'
        status = source.get('status') or 'not_recorded'
        source_kind_counts[kind] += 1
        source_kind_status_counts.setdefault(kind, Counter())[status] += 1
        source_inventory_records.append((source, registry))
    source_inventory = {
        'matrix_record_count': len(source_records),
        'status_counts': dict(sorted(source_status_counts.items())),
        'kind_counts': dict(sorted(source_kind_counts.items())),
        'kind_status_counts': {
            kind: dict(sorted(statuses.items()))
            for kind, statuses in sorted(source_kind_status_counts.items())
        },
        'records_with_dated_evidence': sum(
            any(item.get('checked_on') or item.get('observed_on')
                for field in ('validation_evidence', 'identity_evidence', 'activity_evidence')
                for item in row.get(field, []) if isinstance(item, dict))
            for row in source_records
        ),
        'records': [],
    }
    for source, registry in source_inventory_records:
        source_inventory['records'].append({
            'source_record_id': source['record_id'],
            'name': registry.get('name', source.get('name')),
            'kind': registry.get('kind'),
            # Preserve declared research intent and access boundary. These
            # fields are review evidence, not runtime admission or a current
            # reachability claim.
            'intended_data': source.get('intended_data'),
            'proposed_method': source.get('proposed_method'),
            'authorized_retrieval_method': source.get('authorized_retrieval_method'),
            'robots_terms_api_restrictions': source.get('robots_terms_api_restrictions'),
            'authentication': source.get('authentication'),
            'cost': source.get('cost'),
            'seed_url': source.get('seed_url'),
            'canonical_endpoint': source.get('canonical_endpoint'),
            'status': source.get('status'),
            'enabled': source.get('enabled'),
            'identity_status': source.get('identity_status'),
            'identity_scope': source.get('identity_scope'),
            'access_status': source.get('access_status'),
            'research_status': source.get('research_status'),
            'validation_evidence': [dict(item) for item in source.get('validation_evidence', [])
                                    if isinstance(item, dict)],
            'data_lineage': source.get('data_lineage'),
            'identity_evidence': [dict(item) for item in source.get('identity_evidence', [])
                                  if isinstance(item, dict)],
            'activity_evidence': [dict(item) for item in source.get('activity_evidence', [])
                                  if isinstance(item, dict)],
            'alternative_channels': [dict(item) for item in source.get('alternative_channels', [])
                                     if isinstance(item, dict)],
            'missing_evidence': list(source.get('missing_evidence', [])),
            'next_research_queries': list(source.get('next_research_queries', [])),
        })
    reconciled_people = [row for row in inventory['records'] if row['registry'] == 'people']
    unexplained_people = [row['baseline_id'] for row in reconciled_people
                          if row['disposition'] not in {'exact_match', 'corrected'}]
    return {
        'schema_version': 1,
        'checked_on': checked_on.isoformat(),
        'latest_row_evidence_observed_on': (
            latest_row_evidence.isoformat() if latest_row_evidence else None
        ),
        'denominator': {'original_seed_people': 92, 'additional_people': len(additions)},
        'status_counts': {status: counts.get(status, 0) for status in sorted(STATUSES)},
        'identity_reconciliation': {
            'seed_people_reconciled': {
                'count': len(reconciled_people) - len(unexplained_people),
                'total': len(reconciled_people),
            },
            'evidence_verified_seed_identities': inventory['counts']['people_identities_verified'],
            'seed_people_with_verified_usable_channel': inventory['counts']['people_with_verified_usable_channel'],
            'unexplained_seed_people': unexplained_people,
            'matrix_checked_on': matrix_date,
        },
        'channel_coverage': {
            'seed_people_with_qualified_publication_channel': sum(
                any(channel['publication_qualified'] for channel in row['channels']) for row in rows),
            'qualified_publication_channels': len(qualified_channels),
            'unqualified_author_channels': len(unqualified_channels),
        },
        'source_inventory': source_inventory,
        'additional_people_ids': additions,
        'scope': (
            'Offline evidence audit. checked_on is the channel-qualification and '
            'source-matrix snapshot date; person-row evidence may be newer, with the '
            'latest observation reported separately. Verified status requires a successful exact-plan '
            'publication qualification receipt. It does not grant runtime approval, '
            'prove ongoing availability, or establish exhaustive author coverage.'
        ),
        'people': rows,
    }


def main():
    result = audit()
    target = ROOT / 'docs/people-source-coverage.json'
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'path': str(target), 'denominator': result['denominator'],
                      'status_counts': result['status_counts']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
