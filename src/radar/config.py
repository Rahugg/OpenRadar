"""Strict JSON-compatible YAML validation against the repository schemas.

Only the keywords used by the two bundled schemas are supported. This is not
a general JSON Schema implementation, YAML loader or remote-reference loader.
"""

import hashlib
import json
import os
import re
import stat
from collections import Counter
from datetime import date

from radar.core import canonical_url, parse_json


# Pin original records independently from the reviewed migration list. Adding
# a migration can never rewrite the original seed identities.
SEED_RECORDS_SHA256 = '493b366a3c5b5f181e7123182c9fce2e986d86ae6988761c484afb58f56b900d'
SEED_MIGRATIONS_SHA256 = '4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945'
SEED_PROVENANCE = ('Stable public identity baseline for the curated catalog. Contains no collection '
                   'history, research log, or runtime approval state.')
SEED_COUNTS = {'people': 92, 'sources': 73, 'projects': 32, 'discovery': 9}


def _display_path(path):
    """Render a bounded path without terminal-control or multiline injection."""
    value = os.fspath(path)
    truncated = len(value) > 300
    if truncated:
        value = value[:297] + '...'
    return json.dumps(value, ensure_ascii=True) if truncated or not value.isprintable() else value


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


def _canonical_digest(value):
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()
    return hashlib.sha256(encoded).hexdigest()


def _seed_identity(registry, entry):
    return {
        'name': entry['name'],
        'x_handle': entry.get('x_handle'),
        'url': entry.get('profile_url') if registry == 'people' else entry.get('url'),
        'category': entry.get('category' if registry == 'people' else 'kind'),
    }


def _validate_seed_manifest(path, bundle, *, check_current=True, raw=None):
    shown_path = _display_path(path)
    if raw is None:
        try:
            raw = read_file(path)
        except (OSError, ValueError):
            raise ValueError(f'{shown_path}: unable to read immutable seed manifest') from None
    try:
        manifest = parse_json(raw)
    except ValueError:
        raise ValueError(f'{shown_path}: invalid immutable seed manifest JSON') from None
    if (not isinstance(manifest, dict)
            or set(manifest) not in ({'schema_version', 'provenance', 'records'},
                                     {'schema_version', 'provenance', 'records', 'migrations'})
            or type(manifest.get('schema_version')) is not int
            or manifest.get('schema_version') != 1
            or manifest.get('provenance') != SEED_PROVENANCE
            or not isinstance(manifest.get('records'), list)):
        raise ValueError(f'{shown_path}: invalid seed manifest schema')
    records = manifest['records']
    if _canonical_digest(records) != SEED_RECORDS_SHA256:
        raise ValueError(f'{shown_path}.records: immutable seed records changed; use a reviewed migration')
    migrations = manifest.get('migrations', [])
    if (not isinstance(migrations, list)
            or _canonical_digest(migrations) != SEED_MIGRATIONS_SHA256):
        raise ValueError(f'{shown_path}.migrations: seed migrations differ from the reviewed migration set')
    counts = Counter()
    identities = set()
    by_baseline_id = {}
    entries = {kind: {entry['id']: entry for entry in bundle[kind]['entries']}
               for kind in SEED_COUNTS}
    for index, record in enumerate(records):
        where = f'{shown_path}.records[{index}]'
        if (not isinstance(record, dict) or
                set(record) != {'baseline_id', 'registry', 'category', 'original_name', 'original_handle', 'original_url'}):
            raise ValueError(f'{where}: invalid seed record fields')
        registry = record['registry']
        baseline_id = record['baseline_id']
        if (not isinstance(registry, str) or registry not in SEED_COUNTS
                or not isinstance(baseline_id, str) or not baseline_id.startswith(registry + ':')):
            raise ValueError(f'{where}.baseline_id: invalid registry identity')
        if baseline_id in identities:
            raise ValueError(f'{where}.baseline_id: duplicate seed identity {baseline_id}')
        identities.add(baseline_id)
        by_baseline_id[baseline_id] = record
        counts[registry] += 1
    if counts != Counter(SEED_COUNTS):
        raise ValueError(f'{shown_path}.records: seed registry counts differ from immutable baseline')

    migration_by_id = {}
    destinations = {}
    for index, migration in enumerate(migrations):
        where = f'{shown_path}.migrations[{index}]'
        required = {'baseline_id', 'current_id', 'identity', 'reason', 'checked_on', 'evidence_urls'}
        if not isinstance(migration, dict) or set(migration) != required:
            raise ValueError(f'{where}: invalid seed migration fields')
        baseline_id = migration['baseline_id']
        if not isinstance(baseline_id, str) or baseline_id not in by_baseline_id:
            raise ValueError(f'{where}.baseline_id: unknown original seed identity')
        if baseline_id in migration_by_id:
            raise ValueError(f'{where}.baseline_id: duplicate seed migration {baseline_id}')
        registry = by_baseline_id[baseline_id]['registry']
        current_id = migration['current_id']
        if (not isinstance(current_id, str) or ':' not in current_id
                or current_id.split(':', 1)[0] != registry
                or not re.fullmatch(r'[a-z0-9_-]+', current_id.split(':', 1)[1])):
            raise ValueError(f'{where}.current_id: migration must keep the original registry')
        if current_id != baseline_id and current_id in by_baseline_id:
            raise ValueError(f'{where}.current_id: migration chains and cycles are not supported')
        identity = migration['identity']
        identity_fields = {'name', 'x_handle', 'url', 'category'}
        if (not isinstance(identity, dict) or set(identity) != identity_fields
                or not isinstance(identity['name'], str) or not identity['name'].strip()
                or (identity['x_handle'] is not None and not isinstance(identity['x_handle'], str))
                or (identity['url'] is not None and not isinstance(identity['url'], str))
                or not isinstance(identity['category'], str) or not identity['category'].strip()):
            raise ValueError(f'{where}.identity: invalid exact current identity')
        if identity['url'] is not None:
            try:
                if canonical_url(identity['url']) != identity['url']:
                    raise ValueError('noncanonical URL')
            except ValueError as exc:
                raise ValueError(f'{where}.identity.url: invalid canonical URL') from exc
        reason = migration['reason']
        if not isinstance(reason, str) or not reason.strip() or len(reason) > 2000:
            raise ValueError(f'{where}.reason: migration reason is required')
        try:
            if not isinstance(migration['checked_on'], str):
                raise ValueError('date must be text')
            date.fromisoformat(migration['checked_on'])
        except ValueError as exc:
            raise ValueError(f'{where}.checked_on: invalid migration date') from exc
        evidence_urls = migration['evidence_urls']
        if (not isinstance(evidence_urls, list) or not evidence_urls
                or not all(isinstance(url, str) for url in evidence_urls)
                or len(evidence_urls) != len(set(evidence_urls))):
            raise ValueError(f'{where}.evidence_urls: canonical evidence URLs are required')
        for url in evidence_urls:
            try:
                if not isinstance(url, str) or canonical_url(url) != url:
                    raise ValueError('noncanonical URL')
            except ValueError as exc:
                raise ValueError(f'{where}.evidence_urls: invalid canonical URL') from exc
        migration_by_id[baseline_id] = migration

    # The effective mapping is a bijection over the original seed set. A
    # migration cannot claim another unchanged seed's current ID.
    for baseline_id, record in by_baseline_id.items():
        migration = migration_by_id.get(baseline_id)
        current_id = migration['current_id'] if migration else baseline_id
        if current_id in destinations:
            raise ValueError(f'{shown_path}.migrations: duplicate effective seed destination {current_id}')
        destinations[current_id] = baseline_id
        registry, entry_id = current_id.split(':', 1)
        entry = entries[registry].get(entry_id)
        if entry is None:
            if check_current:
                raise ValueError(f'{shown_path}.records: missing baseline identity {current_id} (from {baseline_id})')
            continue
        if migration:
            if check_current and _seed_identity(registry, entry) != migration['identity']:
                raise ValueError(f'{shown_path}.migrations: changed migrated identity {baseline_id} -> {current_id}')
            continue
        if not check_current:
            continue
        if entry.get('name') != record['original_name']:
            raise ValueError(f'{shown_path}.records: changed baseline identity {baseline_id}.name')
        if registry == 'people':
            expected_handle = record['original_handle'][1:] if record['original_handle'] else None
            if entry.get('x_handle') != expected_handle:
                raise ValueError(f'{shown_path}.records: changed baseline identity {baseline_id}.x_handle')
        identity_field = 'profile_url' if registry == 'people' else 'url'
        expected_url = (f"https://x.com/{record['original_handle'][1:]}"
                        if registry == 'people' and record['original_handle'] else record['original_url'])
        if expected_url:
            try:
                same_url = canonical_url(entry.get(identity_field, '')) == canonical_url(expected_url)
            except ValueError:
                same_url = False
            if not same_url:
                raise ValueError(f'{shown_path}.records: changed baseline identity {baseline_id}.{identity_field}')
        category_field = 'category' if registry == 'people' else 'kind'
        if entry.get(category_field) != record['category']:
            raise ValueError(f'{shown_path}.records: changed baseline identity {baseline_id}.{category_field}')
    lineage = []
    for migration in migrations:
        record = by_baseline_id[migration['baseline_id']]
        handle = record['original_handle']
        original_identity = {
            'name': record['original_name'],
            'x_handle': handle[1:] if handle else None,
            'url': f"https://x.com/{handle[1:]}" if handle else record['original_url'],
            'category': record['category'],
        }
        lineage.append({**migration, 'original_identity': original_identity,
                        'lineage': {'baseline_id': migration['baseline_id'],
                                    'current_id': migration['current_id']}})
    return {'manifest': manifest, 'migrations': lineage}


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


def validate_bundle(directory, root, *, validate_seed=True, include_seed_migrations=False):
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError('invalid preset directory')
    result = {}
    radar_path = directory / 'radar.yaml'
    shown_radar_path = _display_path(radar_path)
    try:
        result['radar'] = parse_json(read_file(radar_path))
    except (OSError, ValueError):
        raise ValueError(f'{shown_radar_path}: invalid configuration') from None
    validate_schema(result['radar'], parse_json(read_file(root / 'schemas/radar.schema.json')), path=shown_radar_path)
    files = result['radar'].get('files', {})
    allowed = {'radar.yaml', 'README.md'}
    mapped = {}
    for kind in ('people', 'sources', 'projects', 'discovery'):
        name = files.get(kind, kind + '.yaml')
        if not isinstance(name, str) or '/' in name or name in {'.', '..'}:
            raise ValueError(f'{shown_radar_path}.files.{kind}: invalid preset file mapping')
        mapped[kind] = name
        allowed.add(name)
    report_name = files.get('report', 'report.md')
    if not isinstance(report_name, str) or '/' in report_name or report_name in {'.', '..'}:
        raise ValueError(f'{shown_radar_path}.files.report: invalid preset file mapping')
    allowed.add(report_name)
    channels_name = files.get('channels', 'channels.json')
    if not isinstance(channels_name, str) or '/' in channels_name or channels_name in {'.', '..'}:
        raise ValueError(f'{shown_radar_path}.files.channels: invalid preset file mapping')
    allowed.add(channels_name)
    # Stable identity metadata is used by offline catalog reconciliation;
    # it is not an active collection plan or approval list.
    allowed.add('identity-baseline.json')
    unexpected = next((p for p in directory.iterdir() if p.name not in allowed), None)
    if unexpected is not None:
        raise ValueError(f'{_display_path(unexpected)}: unexpected preset file')
    radar_schema = parse_json(read_file(root / 'schemas/radar.schema.json'))
    registry_schema = parse_json(read_file(root / 'schemas/registry.schema.json'))
    for kind in ('people', 'sources', 'projects', 'discovery'):
        registry_path = directory / mapped[kind]
        shown_registry_path = _display_path(registry_path)
        try:
            value = parse_json(read_file(registry_path))
        except (OSError, ValueError):
            raise ValueError(f'{shown_registry_path}: invalid registry configuration') from None
        validate_schema(value, registry_schema, path=shown_registry_path)
        ids = [e['id'] for e in value['entries']]
        if len(ids) != len(set(ids)):
            duplicate = next(ident for ident in ids if ids.count(ident) > 1)
            raise ValueError(f'{shown_registry_path}.entries: duplicate registry identifier {duplicate}')
        _validate_registry_identity_urls(shown_registry_path, kind, value['entries'])
        result[kind] = value
    baseline_path = directory / 'identity-baseline.json'
    seed_migrations = []
    if validate_seed and result['radar']['id'] == 'ai-engineering':
        if not baseline_path.is_file() or baseline_path.is_symlink():
            raise ValueError(f'{_display_path(baseline_path)}: required immutable seed manifest is missing')
        seed_migrations = _validate_seed_manifest(baseline_path, result)['migrations']
    channel_path = directory / channels_name
    shown_channel_path = _display_path(channel_path)
    if not channel_path.is_file() or channel_path.is_symlink():
        raise ValueError(f'{shown_channel_path}: required preset file is missing')
    try:
        result['channels'] = parse_json(read_file(channel_path))
        from radar.channels import validate_channels
        validate_channels(result['channels'], result)
    except (OSError, ValueError) as exc:
        raise ValueError(f'{shown_channel_path}: invalid channel configuration: {exc}') from None
    report_path = directory / report_name
    shown_report_path = _display_path(report_path)
    try:
        report_bytes = read_file(report_path)
    except FileNotFoundError:
        raise ValueError(f'{shown_report_path}: report template file is missing') from None
    except ValueError as exc:
        message = str(exc)
        reason = ('symlink report template is forbidden' if message == 'symlink configuration forbidden'
                  else 'report template file is unsafe or exceeds the file-size limit'
                  if message in {'unsafe configuration file', 'configuration limit'}
                  else 'report template file could not be read')
        raise ValueError(f'{shown_report_path}: {reason}') from None
    except OSError:
        raise ValueError(f'{shown_report_path}: report template file could not be read') from None
    try:
        report = report_bytes.decode('utf-8')
    except UnicodeDecodeError:
        raise ValueError(f'{shown_report_path}: report template is not valid UTF-8') from None
    if len(report) > 20000:
        raise ValueError(f'{shown_report_path}: report template exceeds 20000 characters')
    result['report_template'] = report
    validate_saved_bundle(result, root)
    return (result, seed_migrations) if include_seed_migrations else result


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
