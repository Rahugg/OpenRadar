"""Strict JSON-compatible YAML validation against the repository schemas.

Only the keywords used by the two bundled schemas are supported. This is not
a general JSON Schema implementation, YAML loader or remote-reference loader.
"""

import hashlib
import os
import re
import stat
from collections import Counter

from radar.core import canonical_url, parse_json


# Pin the shipped seed manifest separately from the manifest it authenticates.
# Changes require an explicitly reviewed seed-migration update.
SEED_MANIFEST_SHA256 = '272d26f54ce6e228b8bd34b7fdeaea0014f308b7a25c2276d90320369a34b3eb'
SEED_COUNTS = {'people': 92, 'sources': 73, 'projects': 32, 'discovery': 9}


def read_file(path):
    if path.is_symlink():
        raise ValueError('symlink configuration forbidden')
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > 2 * 1024 * 1024:
            raise ValueError('unsafe configuration file')
        with os.fdopen(fd, 'rb', closefd=False) as stream:
            raw = stream.read(2 * 1024 * 1024 + 1)
        if len(raw) > 2 * 1024 * 1024:
            raise ValueError('configuration limit')
        return raw
    finally:
        os.close(fd)


def validate_schema(value, schema, depth=0, path='$'):
    if depth > 32:
        raise ValueError(f'{path}: configuration nesting limit')
    supported = {'$schema', 'title', 'description', 'type', 'const', 'enum', 'properties', 'required', 'additionalProperties', 'maxItems', 'items', 'minLength', 'maxLength', 'pattern', 'format', 'minimum', 'maximum', 'allOf'}
    if not schema.keys() <= supported:
        raise ValueError(f'{path}: unsupported schema keyword; review validator before schema upgrade')
    kinds = {'object': lambda x: type(x) is dict, 'array': lambda x: type(x) is list, 'string': lambda x: type(x) is str, 'integer': lambda x: type(x) is int, 'boolean': lambda x: type(x) is bool, 'null': lambda x: x is None}
    if 'type' in schema:
        types = schema['type'] if isinstance(schema['type'], list) else [schema['type']]
        if not any(kinds[t](value) for t in types):
            raise ValueError(f'{path}: configuration type mismatch')
    if 'const' in schema and (type(value) is not type(schema['const']) or value != schema['const']):
        raise ValueError(f'{path}: invalid fixed configuration value')
    if 'enum' in schema and value not in schema['enum']:
        raise ValueError(f'{path}: invalid configuration choice')
    if type(value) is dict:
        props = schema.get('properties', {})
        missing = sorted(set(schema.get('required', [])) - value.keys())
        if missing:
            raise ValueError(f'{path}.{missing[0]}: missing required configuration field')
        if schema.get('additionalProperties') is False and not value.keys() <= props.keys():
            field = sorted(value.keys() - props.keys())[0]
            raise ValueError(f'{path}.{field}: unexpected configuration field')
        for key, sub in props.items():
            if key in value:
                validate_schema(value[key], sub, depth + 1, f'{path}.{key}')
    elif type(value) is list:
        if len(value) > schema.get('maxItems', 2000):
            raise ValueError(f'{path}: configuration list limit')
        for index, entry in enumerate(value):
            validate_schema(entry, schema.get('items', {}), depth + 1, f'{path}[{index}]')
    elif type(value) is str:
        if not schema.get('minLength', 0) <= len(value) <= schema.get('maxLength', 20000):
            raise ValueError(f'{path}: configuration string limit')
        if 'pattern' in schema and not re.search(schema['pattern'], value):
            raise ValueError(f'{path}: invalid configuration identifier')
        if schema.get('format') == 'uri':
            try:
                canonical_url(value)
            except ValueError as exc:
                raise ValueError(f'{path}: invalid canonical URL') from exc
    elif type(value) is int:
        if value < schema.get('minimum', value) or value > schema.get('maximum', value):
            raise ValueError(f'{path}: configuration numeric limit')
    for clause in schema.get('allOf', []):
        if 'if' in clause:
            try:
                validate_schema(value, clause['if'], depth + 1, path)
            except ValueError:
                continue
            validate_schema(value, clause.get('then', {}), depth + 1, path)
        else:
            validate_schema(value, clause, depth + 1, path)


def _validate_seed_manifest(path, bundle):
    raw = read_file(path)
    if hashlib.sha256(raw).hexdigest() != SEED_MANIFEST_SHA256:
        raise ValueError(f'{path}: immutable seed manifest changed; use a reviewed migration')
    manifest = parse_json(raw)
    records = manifest.get('records') if isinstance(manifest, dict) else None
    if not isinstance(manifest, dict) or manifest.get('schema_version') != 1 or not isinstance(records, list):
        raise ValueError(f'{path}: invalid seed manifest schema')
    counts = Counter()
    identities = set()
    entries = {kind: {entry['id']: entry for entry in bundle[kind]['entries']}
               for kind in SEED_COUNTS}
    for index, record in enumerate(records):
        where = f'{path}.records[{index}]'
        if (not isinstance(record, dict) or
                set(record) != {'baseline_id', 'registry', 'category', 'original_name', 'original_handle', 'original_url'}):
            raise ValueError(f'{where}: invalid seed record fields')
        registry = record['registry']
        baseline_id = record['baseline_id']
        if registry not in SEED_COUNTS or not isinstance(baseline_id, str) or not baseline_id.startswith(registry + ':'):
            raise ValueError(f'{where}.baseline_id: invalid registry identity')
        if baseline_id in identities:
            raise ValueError(f'{where}.baseline_id: duplicate seed identity {baseline_id}')
        identities.add(baseline_id)
        counts[registry] += 1
        entry_id = baseline_id.split(':', 1)[1]
        entry = entries[registry].get(entry_id)
        if entry is None:
            raise ValueError(f'{path}: missing baseline identity {baseline_id}')
        if entry.get('name') != record['original_name']:
            raise ValueError(f'{path}: changed baseline identity {baseline_id}.name')
        identity_field = 'profile_url' if registry == 'people' else 'url'
        expected_url = (f"https://x.com/{record['original_handle'][1:]}"
                        if registry == 'people' and record['original_handle'] else record['original_url'])
        if expected_url:
            try:
                same_url = canonical_url(entry.get(identity_field, '')) == canonical_url(expected_url)
            except ValueError:
                same_url = False
            if not same_url:
                raise ValueError(f'{path}: changed baseline identity {baseline_id}.{identity_field}')
        category_field = 'category' if registry == 'people' else 'kind'
        if entry.get(category_field) != record['category']:
            raise ValueError(f'{path}: changed baseline identity {baseline_id}.{category_field}')
    if counts != Counter(SEED_COUNTS):
        raise ValueError(f'{path}: seed registry counts differ from immutable baseline')


def _validate_registry_identity_urls(path, kind, entries):
    field = 'profile_url' if kind == 'people' else 'url'
    seen = {}
    for entry in entries:
        value = entry.get(field)
        if not value:
            continue
        canonical = canonical_url(value)
        previous = seen.get(canonical)
        if previous is not None:
            raise ValueError(
                f'{path}.entries: duplicate canonical identity URL {canonical} '
                f'shared by {previous} and {entry["id"]}'
            )
        seen[canonical] = entry['id']


def validate_bundle(directory, root, *, validate_seed=True):
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError('invalid preset directory')
    result = {}
    radar_path = directory / 'radar.yaml'
    try:
        result['radar'] = parse_json(read_file(radar_path))
    except (OSError, ValueError) as exc:
        raise ValueError(f'{radar_path}: invalid configuration') from exc
    validate_schema(result['radar'], parse_json(read_file(root / 'schemas/radar.schema.json')), path=str(radar_path))
    files = result['radar'].get('files', {})
    allowed = {'radar.yaml', 'README.md'}
    mapped = {}
    for kind in ('people', 'sources', 'projects', 'discovery'):
        name = files.get(kind, kind + '.yaml')
        if not isinstance(name, str) or '/' in name or name in {'.', '..'}:
            raise ValueError(f'{radar_path}.files.{kind}: invalid preset file mapping')
        mapped[kind] = name
        allowed.add(name)
    report_name = files.get('report', 'report.md')
    if not isinstance(report_name, str) or '/' in report_name or report_name in {'.', '..'}:
        raise ValueError(f'{radar_path}.files.report: invalid preset file mapping')
    allowed.add(report_name)
    channels_name = files.get('channels', 'channels.json')
    if not isinstance(channels_name, str) or '/' in channels_name or channels_name in {'.', '..'}:
        raise ValueError(f'{radar_path}.files.channels: invalid preset file mapping')
    allowed.add(channels_name)
    # Stable identity metadata is used by offline catalog reconciliation;
    # it is not an active collection plan or approval list.
    allowed.add('identity-baseline.json')
    if any(p.name not in allowed for p in directory.iterdir()):
        raise ValueError('unexpected preset file')
    radar_schema = parse_json(read_file(root / 'schemas/radar.schema.json'))
    registry_schema = parse_json(read_file(root / 'schemas/registry.schema.json'))
    for kind in ('people', 'sources', 'projects', 'discovery'):
        registry_path = directory / mapped[kind]
        try:
            value = parse_json(read_file(registry_path))
        except (OSError, ValueError) as exc:
            raise ValueError(f'{registry_path}: invalid registry configuration') from exc
        validate_schema(value, registry_schema, path=str(registry_path))
        ids = [e['id'] for e in value['entries']]
        if len(ids) != len(set(ids)):
            duplicate = next(ident for ident in ids if ids.count(ident) > 1)
            raise ValueError(f'{registry_path}.entries: duplicate registry identifier {duplicate}')
        _validate_registry_identity_urls(registry_path, kind, value['entries'])
        result[kind] = value
    baseline_path = directory / 'identity-baseline.json'
    if validate_seed and result['radar']['id'] == 'ai-engineering':
        if not baseline_path.is_file() or baseline_path.is_symlink():
            raise ValueError(f'{baseline_path}: required immutable seed manifest is missing')
        _validate_seed_manifest(baseline_path, result)
    channel_path = directory / channels_name
    if not channel_path.is_file() or channel_path.is_symlink():
        raise ValueError(f'{channel_path}: required preset file is missing')
    try:
        result['channels'] = parse_json(read_file(channel_path))
        from radar.channels import validate_channels
        validate_channels(result['channels'], result)
    except (OSError, ValueError) as exc:
        raise ValueError(f'{channel_path}: invalid channel configuration: {exc}') from exc
    report = read_file(directory / report_name).decode('utf-8')
    if len(report) > 20000:
        raise ValueError('report template limit')
    result['report_template'] = report
    validate_saved_bundle(result, root)
    return result


def validate_saved_bundle(bundle, root):
    if not isinstance(bundle, dict) or set(bundle) - {'channels'} != {'radar', 'people', 'sources', 'projects', 'discovery', 'report_template'}:
        raise ValueError('invalid saved preset shape')
    for kind in ('radar', 'people', 'sources', 'projects', 'discovery'):
        schema = parse_json(read_file(root / 'schemas' / ('radar.schema.json' if kind == 'radar' else 'registry.schema.json')))
        validate_schema(bundle[kind], schema)
        if kind != 'radar':
            ids = [e['id'] for e in bundle[kind]['entries']]
            if len(ids) != len(set(ids)): raise ValueError('duplicate saved identifier')
            _validate_registry_identity_urls(f'saved {kind}', kind, bundle[kind]['entries'])
    if not isinstance(bundle['report_template'], str) or len(bundle['report_template']) > 20000:
        raise ValueError('saved report template limit')
    if 'channels' in bundle:
        from radar.channels import validate_channels
        validate_channels(bundle['channels'], bundle)
