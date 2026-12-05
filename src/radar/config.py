"""Strict JSON-compatible YAML validation against the repository schemas.

Only the keywords used by the two bundled schemas are supported. This is not
a general JSON Schema implementation, YAML loader or remote-reference loader.
"""

import os
import re
import stat

from radar.core import canonical_url, parse_json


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


def validate_schema(value, schema, depth=0):
    if depth > 32:
        raise ValueError('configuration nesting limit')
    supported = {'$schema', 'title', 'description', 'type', 'const', 'enum', 'properties', 'required', 'additionalProperties', 'maxItems', 'items', 'minLength', 'maxLength', 'pattern', 'format', 'minimum', 'maximum', 'allOf'}
    if not schema.keys() <= supported:
        raise ValueError('unsupported schema keyword; review validator before schema upgrade')
    kinds = {'object': lambda x: type(x) is dict, 'array': lambda x: type(x) is list, 'string': lambda x: type(x) is str, 'integer': lambda x: type(x) is int, 'boolean': lambda x: type(x) is bool, 'null': lambda x: x is None}
    if 'type' in schema:
        types = schema['type'] if isinstance(schema['type'], list) else [schema['type']]
        if not any(kinds[t](value) for t in types):
            raise ValueError('configuration type mismatch')
    if 'const' in schema and (type(value) is not type(schema['const']) or value != schema['const']):
        raise ValueError('invalid fixed configuration value')
    if 'enum' in schema and value not in schema['enum']:
        raise ValueError('invalid configuration choice')
    if type(value) is dict:
        props = schema.get('properties', {})
        if not set(schema.get('required', [])) <= value.keys():
            raise ValueError('missing required configuration field')
        if schema.get('additionalProperties') is False and not value.keys() <= props.keys():
            raise ValueError('unexpected configuration field')
        for key, sub in props.items():
            if key in value:
                validate_schema(value[key], sub, depth + 1)
    elif type(value) is list:
        if len(value) > schema.get('maxItems', 2000):
            raise ValueError('configuration list limit')
        for entry in value:
            validate_schema(entry, schema.get('items', {}), depth + 1)
    elif type(value) is str:
        if not schema.get('minLength', 0) <= len(value) <= schema.get('maxLength', 20000):
            raise ValueError('configuration string limit')
        if 'pattern' in schema and not re.search(schema['pattern'], value):
            raise ValueError('invalid configuration identifier')
        if schema.get('format') == 'uri':
            canonical_url(value)
    elif type(value) is int:
        if value < schema.get('minimum', value) or value > schema.get('maximum', value):
            raise ValueError('configuration numeric limit')
    for clause in schema.get('allOf', []):
        if 'if' in clause:
            try:
                validate_schema(value, clause['if'], depth + 1)
            except ValueError:
                continue
            validate_schema(value, clause.get('then', {}), depth + 1)
        else:
            validate_schema(value, clause, depth + 1)


def validate_bundle(directory, root):
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError('invalid preset directory')
    result = {}
    result['radar'] = parse_json(read_file(directory / 'radar.yaml'))
    validate_schema(result['radar'], parse_json(read_file(root / 'schemas/radar.schema.json')))
    files = result['radar'].get('files', {})
    allowed = {'radar.yaml', 'README.md'}
    mapped = {}
    for kind in ('people', 'sources', 'projects', 'discovery'):
        name = files.get(kind, kind + '.yaml')
        if not isinstance(name, str) or '/' in name or name in {'.', '..'}:
            raise ValueError('invalid declared preset file mapping')
        mapped[kind] = name
        allowed.add(name)
    report_name = files.get('report', 'report.md')
    if not isinstance(report_name, str) or '/' in report_name or report_name in {'.', '..'}:
        raise ValueError('invalid declared preset report mapping')
    allowed.add(report_name)
    channels_name = files.get('channels', 'channels.json')
    if channels_name is not None:
        if not isinstance(channels_name, str) or '/' in channels_name or channels_name in {'.', '..'}:
            raise ValueError('invalid declared preset channels mapping')
        allowed.add(channels_name)
    else:
        channels_name = 'channels.json'
    # Stable identity metadata is used by offline catalog reconciliation;
    # it is not an active collection plan or approval list.
    allowed.add('identity-baseline.json')
    if any(p.name not in allowed for p in directory.iterdir()):
        raise ValueError('unexpected preset file')
    radar_schema = parse_json(read_file(root / 'schemas/radar.schema.json'))
    registry_schema = parse_json(read_file(root / 'schemas/registry.schema.json'))
    for kind in ('people', 'sources', 'projects', 'discovery'):
        value = parse_json(read_file(directory / mapped[kind]))
        validate_schema(value, registry_schema)
        ids = [e['id'] for e in value['entries']]
        if len(ids) != len(set(ids)):
            raise ValueError('duplicate registry identifier')
        result[kind] = value
    channel_path = directory / channels_name
    if channel_path.exists() or channel_path.is_symlink():
        result['channels'] = parse_json(read_file(channel_path))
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
    if not isinstance(bundle['report_template'], str) or len(bundle['report_template']) > 20000:
        raise ValueError('saved report template limit')
    if 'channels' in bundle:
        from radar.channels import validate_channels
        validate_channels(bundle['channels'], bundle)
