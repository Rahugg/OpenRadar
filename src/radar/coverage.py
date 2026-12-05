"""Offline audit of complete seed coverage, without activating any sources."""

import hashlib
from collections import Counter

from radar.core import parse_json


def read_bounded(path):
    if path.is_symlink() or path.stat().st_size > 2 * 1024 * 1024:
        raise ValueError('unsafe configuration file')
    return path.read_bytes()


def audit_coverage(root):
    matrix = parse_json(read_bounded(root / 'docs/source-access-matrix.json'))
    if not isinstance(matrix, dict) or matrix.get('schema_version') != 1 or not isinstance(matrix.get('seed_file_sha256'), dict) or not isinstance(matrix.get('records'), list):
        raise ValueError('invalid access matrix shape')
    expected = set()
    for registry in ('people', 'sources', 'projects', 'discovery'):
        raw = read_bounded(root / 'presets/ai-engineering' / (registry + '.yaml'))
        if hashlib.sha256(raw).hexdigest() != matrix['seed_file_sha256'][registry]:
            raise ValueError('seed changed; review matrix before refreshing fingerprint')
        entries = parse_json(raw)['entries']
        for entry in entries:
            ident = registry + ':' + entry['id']
            if ident in expected or entry['enabled'] is not False:
                raise ValueError('duplicate or activated seed')
            expected.add(ident)
    records = matrix['records']
    actual = [r['record_id'] for r in records]
    if set(actual) != expected or len(actual) != len(expected):
        raise ValueError('matrix must cover every seed exactly once')
    required = {'source_id', 'intended_data', 'canonical_endpoint', 'proposed_method', 'authorized_retrieval_method', 'robots_terms_api_restrictions', 'authentication', 'cost', 'rate_limits', 'local_minimum_poll_seconds', 'effective_minimum_poll_seconds', 'pagination', 'timestamps', 'conditional_requests', 'expected_format', 'validation_evidence', 'status', 'failure_policy', 'missing_evidence', 'alternative_channels'}
    for record in records:
        if not isinstance(record, dict) or not required <= record.keys() or record.get('enabled') is not False:
            raise ValueError('incomplete or activated access record')
    return {'total': len(records), 'enabled': 0, 'gate_status': matrix['gate_status'], 'states': dict(Counter(r['status'] for r in records)), 'methods': dict(Counter(r['proposed_method'] for r in records))}
