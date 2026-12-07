"""Resolve reviewed channel declarations into exact, bounded adapter plans."""
import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlsplit

from radar.bsky import author_handle, parse_author_feed
from radar.core import canonical_url, parse_feed, parse_json, parse_json_feed, parse_releases
from radar.github_activity import activity_login, parse_activity

PRESET = 'presets/ai-engineering'
MATRIX = 'docs/source-access-matrix.json'
REGISTRIES = ('people', 'sources', 'projects', 'discovery')
ACCESS_BLOCKS = {'restricted': 'restricted', 'inaccessible': 'unavailable', 'unavailable': 'unavailable'}
ACCESS = {'public_allowed', 'authorized_optional', 'policy_unknown', 'restricted', 'unavailable', 'discovery_only'}
OK = {'fetched', 'cached', 'unchanged'}


# Shared by planning, readiness and saved-observation selection. Keep adapters
# registered for custom radars without making routine events newspaper inputs.
NEWSPAPER_EXCLUDED_ADAPTERS = frozenset({'releases', 'github_activity'})
EDITORIAL_POLICY_VERSION = 2


def editorial_channel(radar, plan):
    return radar != 'ai-engineering' or plan['adapter_id'] not in NEWSPAPER_EXCLUDED_ADAPTERS


def publication_channel(radar, plan):
    """Working newspaper channels; unresolved references are research candidates."""
    return (radar != 'ai-engineering' or
            (editorial_channel(radar, plan) and policy_state(plan) is None
             and plan.get('publication_qualified', True)))


def load_publication_qualifications(root):
    """Local reviewed collection receipts, never website identity or fixture proof."""
    from datetime import date, datetime
    from radar.config import read_file
    path = Path(root) / 'docs/publication-qualifications.json'
    if not path.exists():
        return {}
    data = parse_json(read_file(path))
    if (not isinstance(data, dict) or type(data.get('schema_version')) is not int or data['schema_version'] != 1
            or not isinstance(data.get('entries'), list)):
        raise ValueError('invalid publication qualification catalog')
    try:
        checked_on = date.fromisoformat(data['checked_on'])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError('invalid publication qualification review date') from exc
    entries = data['entries']
    if any(not isinstance(row, dict) or not isinstance(row.get('source'), str) for row in entries):
        raise ValueError('invalid publication qualification entries')
    entry_ids = {row['source'] for row in entries}
    if len(entry_ids) != len(entries):
        raise ValueError('duplicate publication qualification source')
    reconciliation = data.get('reconciliation')
    if not isinstance(reconciliation, dict):
        raise ValueError('missing publication qualification reconciliation')
    try:
        review_date = date.fromisoformat(reconciliation['review_date'])
        denominator = reconciliation['eligible_plan_denominator']
        authorized = reconciliation['requests_authorized_maximum']
        used = reconciliation['requests_used']
        qualified_count = reconciliation['qualified_count']
        unqualified_count = reconciliation['not_qualified_count']
        missing_rows = reconciliation['unrecorded_outcomes']
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError('invalid publication qualification reconciliation') from exc
    counts = (denominator, authorized, used, qualified_count, unqualified_count)
    if (review_date != checked_on or any(type(count) is not int or count < 0 for count in counts)
            or used > authorized or qualified_count != len(entries)
            or not isinstance(missing_rows, list) or unqualified_count != len(missing_rows)
            or denominator != qualified_count + unqualified_count):
        raise ValueError('inconsistent publication qualification reconciliation')
    found = {}
    missing_ids = set()
    for row in missing_rows:
        if (not isinstance(row, dict) or not isinstance(row.get('source'), str)
                or row['source'] in missing_ids or row['source'] in entry_ids
                or not re.fullmatch(r'[a-f0-9]{64}', row.get('fingerprint', ''))
                or row.get('adapter') not in ADAPTERS or row.get('outcome') != 'not_recorded'
                or row.get('checked_at') is not None or not isinstance(row.get('reason'), str) or not row['reason']):
            raise ValueError('invalid unrecorded qualification outcome')
        canonical_url(row.get('endpoint', ''))
        missing_ids.add(row['source'])
    for row in entries:
        if (not isinstance(row, dict) or not isinstance(row.get('source'), str)
                or row['source'] in found or not re.fullmatch(r'[a-f0-9]{64}', row.get('fingerprint', ''))
                or row.get('adapter') not in ADAPTERS
                or type(row.get('substantive_dated_items')) is not int or row['substantive_dated_items'] < 1
                or row.get('access_basis') != 'public_allowed'
                or not isinstance(row.get('scope'), str) or not row['scope']
                or row.get('reviewed_on') != checked_on.isoformat()
                or not isinstance(row.get('identity_evidence'), list) or not row['identity_evidence']
                or not isinstance(row.get('policy_evidence'), list) or not row['policy_evidence']
                or not isinstance(row.get('sample'), dict)
                or type(row['sample'].get('provided_text_characters')) is not int
                or row['sample']['provided_text_characters'] < 80 or not row['sample'].get('published_at')
                or not row['sample'].get('title')):
            raise ValueError('invalid publication collection proof')
        stamp = row['sample']['published_at']
        if not isinstance(stamp, str):
            raise ValueError('invalid publication timestamp')
        parsed = datetime.fromisoformat(stamp.replace('Z', '+00:00'))
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError('publication timestamp requires timezone')
        canonical_url(row['endpoint'])
        canonical_url(row['sample']['url'])
        for evidence_url in (*row['identity_evidence'], *row['policy_evidence']):
            canonical_url(evidence_url)
        found[row['source']] = row
    return found


def apply_publication_qualifications(plans, evidence):
    """Bind admission to the exact reviewed plan; endpoint/scope edits fail closed."""
    result = {}
    for ident, plan in plans.items():
        proof = evidence.get(ident, {})
        qualified = (proof.get('fingerprint') == plan['fingerprint']
                     and proof.get('endpoint') == plan['endpoint']
                     and proof.get('adapter') == plan['adapter_id'])
        result[ident] = {**plan, 'publication_qualified': qualified}
    return result


def hn_ids(body, source, **kwargs):
    ids = parse_json(body)
    if not isinstance(ids, list) or len(ids) > 500 or any(type(i) is not int or not 1 <= i < 10**12 for i in ids):
        raise ValueError('invalid HN list')
    return list(dict.fromkeys(ids))[:2]


def releases(body, source, **kwargs):
    return parse_releases(body, source)


def arxiv_atom(body, source, **kwargs):
    return parse_feed(body, source, arxiv=True, **kwargs)


ADAPTERS = {'feed': parse_feed, 'rss': parse_feed, 'atom': parse_feed, 'arxiv_atom': arxiv_atom,
            'json_feed': parse_json_feed, 'releases': releases, 'hn': hn_ids, 'github_activity': parse_activity,
            'bsky_author_feed': parse_author_feed}
WEB_FEEDS = {'feed', 'rss', 'atom', 'json_feed'}
XML = {'feed', 'rss', 'atom', 'arxiv_atom'}
REQUIRED = {'id', 'endpoint', 'record_ids', 'author_record_ids', 'adapter_id', 'access', 'auth_required',
            'policy_evidence', 'identity_evidence', 'priority', 'minimum_poll_seconds', 'rotation_group'}


def service_bucket(endpoint):
    host = urlsplit(endpoint).hostname
    if host == 'hacker-news.firebaseio.com' or host == 'news.ycombinator.com':
        return 'hn'
    if any(host == domain or host.endswith('.' + domain) for domain in ('github.com', 'githubusercontent.com', 'github.io')):
        return 'github'
    # Without a reviewed PSL, over-group shared multi-label suffixes (e.g. co.uk).
    return '.'.join(host.split('.')[-2:])


def validate_channels(document, bundle):
    ids = {f'{registry}:{row["id"]}' for registry in REGISTRIES for row in bundle[registry]['entries']}
    if (not isinstance(document, dict) or set(document) != {'schema_version', 'entries'}
            or type(document['schema_version']) is not int or document['schema_version'] != 1
            or not isinstance(document['entries'], list) or len(document['entries']) > 2000):
        raise ValueError('invalid channels document')
    seen = set()
    endpoint_adapters = {}
    for row in document['entries']:
        if not isinstance(row, dict) or not REQUIRED <= row.keys() <= REQUIRED | {'fixture_tested','article_paths','article_policy_evidence'}:
            raise ValueError('invalid channel fields')
        for key in ('id', 'adapter_id', 'rotation_group'):
            if not isinstance(row[key], str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,79}', row[key]):
                raise ValueError('invalid channel identifier')
        if row['id'] in seen:
            raise ValueError('duplicate channel id')
        seen.add(row['id'])
        url = row['endpoint']
        if canonical_url(url) != url or not url.isascii() or urlsplit(url).netloc != urlsplit(url).hostname:
            raise ValueError('expected exact canonical HTTPS endpoint')
        host = urlsplit(url).hostname
        if not re.fullmatch(r'(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,62}', host):
            raise ValueError('reviewed DNS name required')
        adapter = row['adapter_id']
        if adapter != endpoint_adapters.setdefault(url, adapter):
            raise ValueError('conflicting adapter at shared endpoint')
        for key in ('record_ids', 'author_record_ids', 'policy_evidence', 'identity_evidence'):
            values = row[key]
            if (not isinstance(values, list) or len(values) > 500 or not all(isinstance(x, str) for x in values)
                    or len(values) != len(set(values))):
                raise ValueError('invalid channel associations or evidence')
        records, authors = set(row['record_ids']), set(row['author_record_ids'])
        if not records or not records <= ids or not authors <= records:
            raise ValueError('unknown channel association')
        if authors and (not row['identity_evidence'] or not all(r.startswith('people:') for r in authors)
                        or adapter in ('releases', 'hn')):
            raise ValueError('unsupported author association')
        for link in row['policy_evidence'] + row['identity_evidence']:
            canonical_url(link)
        if (row['access'] not in ACCESS or row['priority'] not in {'core', 'secondary', 'discovery'}
                or (row['auth_required'] is not None and type(row['auth_required']) is not bool)
                or type(row.get('fixture_tested', False)) is not bool
                or type(row['minimum_poll_seconds']) is not int or not 21600 <= row['minimum_poll_seconds'] <= 31536000):
            raise ValueError('invalid channel policy')
        if 'article_paths' in row or 'article_policy_evidence' in row:
            from radar.publications import valid_paths
            if adapter not in WEB_FEEDS or not valid_paths(row.get('article_paths')) or not isinstance(row.get('article_policy_evidence'),list) or not 1<=len(row['article_policy_evidence'])<=10:
                raise ValueError('invalid linked-publication scope')
            for link in row['article_policy_evidence']:canonical_url(link)
        if row['access'] in {'public_allowed', 'authorized_optional'} and not row['policy_evidence']:
            raise ValueError('eligible channel requires policy evidence')


def matrix_blocks(records):
    blocks = {}
    for row in records:
        state = ACCESS_BLOCKS.get(row.get('status')) or ACCESS_BLOCKS.get(row.get('access_status'))
        if state:
            for url in filter(None, (row.get('seed_url'), row.get('canonical_endpoint'))):
                endpoint = canonical_url(url)
                if state == 'restricted' or endpoint not in blocks:
                    blocks[endpoint] = state
    return blocks


def matrix_record_policies(records):
    return {row['record_id']: row for row in records}


def policy_state(channel):
    if channel['access'] in {'restricted', 'unavailable', 'policy_unknown', 'discovery_only'}:
        return channel['access']
    if not channel['wired']:
        return 'not_implemented'
    if channel['access'] != 'public_allowed' or channel['auth_required'] is not False:
        return 'auth_required'
    if channel['priority'] == 'discovery':
        return 'discovery_only'
    return None


def registry_fingerprints(bundle):
    return {
        f'{registry}:{record["id"]}': hashlib.sha256(
            json.dumps(record, sort_keys=True, ensure_ascii=False).encode()
        ).hexdigest()
        for registry in REGISTRIES
        for record in bundle[registry]['entries']
    }


def resolve_channels(bundle, reviewed, blocks, *, registry_fallback=True, record_policies=None):
    record_policies = record_policies or {}
    trusted = {r['id']: r for r in reviewed.get('channels', {}).get('entries', [])}
    def identities(doc):
        return {f'{kind}:{r["id"]}': tuple(r.get(k) for k in ('name', 'url', 'profile_url', 'x_handle'))
                for kind in REGISTRIES for r in doc[kind]['entries']}
    ours, originals = identities(bundle), identities(reviewed)
    blocks = dict(blocks)
    poll_floors = {}
    for row in trusted.values():
        url = row['endpoint']
        if row['access'] in {'restricted', 'unavailable'} and blocks.get(url) != 'restricted':
            blocks[url] = row['access']
        poll_floors[url] = max(poll_floors.get(url, 0), row['minimum_poll_seconds'])
    plans = {}
    # Merge explicitly predefined mappings with first-class registry records.
    # Landing pages and discovery directories are not inferred as feeds.
    generated = []
    endpoint_adapters = {}
    allow_registry_resolution = registry_fallback
    mapped_endpoints = defaultdict(set)
    for row in bundle.get('channels', {}).get('entries', []):
        endpoint = canonical_url(row['endpoint'])
        for record in row.get('record_ids', []):
            mapped_endpoints[record].add(endpoint)

    def add_generated(identifier, endpoint, adapter, record_ids, *, author_ids=None,
                      access='policy_unknown', auth_required=None, evidence=None,
                      priority='secondary', rotation='secondary'):
        canonical = canonical_url(endpoint)
        if access == 'public_allowed' and any(
                (record := record_policies.get(record_id)) is None
                or record.get('access_status') != 'public_allowed'
                or record.get('canonical_endpoint') != canonical
                or not record.get('authorized_retrieval_method')
                for record_id in record_ids):
            access = 'policy_unknown'
        previous = endpoint_adapters.setdefault(canonical, adapter)
        if previous != adapter:
            return
        evidence = evidence or []
        generated.append({
            'id': identifier,
            'endpoint': canonical,
            'adapter_id': adapter,
            'record_ids': sorted(set(record_ids)),
            'author_record_ids': sorted(set(author_ids or [])),
            'access': access,
            'auth_required': auth_required,
            'policy_evidence': evidence,
            'identity_evidence': evidence if author_ids else [],
            'priority': priority,
            'minimum_poll_seconds': 21600,
            'rotation_group': rotation,
            'fixture_tested': False,
        })
        for record_id in record_ids:
            mapped_endpoints[record_id].add(canonical)

    for person in bundle.get('people', {}).get('entries', []):
        record = 'people:' + person['id']
        if not allow_registry_resolution:
            continue
        for index, declared in enumerate(person.get('channels', [])):
            kind = declared.get('kind')
            collection = declared.get('collection_endpoint') or (declared.get('url') if kind in ('rss', 'atom') else None)
            if not collection:
                continue
            if canonical_url(collection) in mapped_endpoints[record]:
                continue
            if kind in ('rss', 'atom', 'feed', 'json_feed'):
                adapter = 'json_feed' if kind == 'json_feed' else 'atom' if kind == 'atom' else 'rss'
                add_generated(f'p-{person["id"]}-{index}', collection, adapter, [record],
                              author_ids=[record], access='policy_unknown', auth_required=False,
                              priority=person.get('priority', 'secondary'),
                              rotation='secondary')

    for source in bundle.get('sources', {}).get('entries', []):
        record = 'sources:' + source['id']
        if not allow_registry_resolution:
            continue
        endpoint = source.get('collection_endpoint')
        kind = source.get('kind')
        if kind == 'github_releases' and source.get('repository'):
            endpoint = f'https://api.github.com/repos/{source["repository"]}/releases?per_page=5'
        if not endpoint:
            continue
        if canonical_url(endpoint) in mapped_endpoints[record]:
            continue
        parts = urlsplit(canonical_url(endpoint))
        if kind == 'github_releases' or (parts.hostname == 'api.github.com' and '/releases' in parts.path):
            add_generated(f's-{source["id"]}-releases', endpoint, 'releases', [record],
                          access='public_allowed', auth_required=False,
                          evidence=['https://docs.github.com/en/rest/releases/releases'],
                          priority=source.get('priority', 'secondary'), rotation='secondary')
        elif kind == 'hacker_news' and endpoint == 'https://hacker-news.firebaseio.com/v0/newstories.json':
            add_generated(f's-{source["id"]}-hn', endpoint, 'hn', [record],
                          access='public_allowed', auth_required=False,
                          evidence=['https://github.com/HackerNews/API'],
                          priority=source.get('priority', 'secondary'), rotation='secondary')
        elif kind == 'reddit' or urlsplit(endpoint).hostname.endswith('reddit.com'):
            add_generated(f's-{source["id"]}-reddit', endpoint, 'feed', [record],
                          access='authorized_optional', auth_required=True,
                          priority=source.get('priority', 'secondary'), rotation='secondary')
        elif kind == 'x' or urlsplit(endpoint).hostname == 'x.com':
            add_generated(f's-{source["id"]}-x', endpoint, 'feed', [record],
                          access='authorized_optional', auth_required=True,
                          priority=source.get('priority', 'secondary'), rotation='secondary')
        elif kind in ('rss', 'atom') or endpoint.lower().endswith(('.rss', '.xml', '/feed', '/atom')):
            add_generated(f's-{source["id"]}-feed', endpoint,
                          'atom' if kind == 'atom' or endpoint.lower().endswith('/atom') else 'rss',
                          [record], access='policy_unknown', auth_required=False,
                          priority=source.get('priority', 'secondary'), rotation='secondary')

    for project in bundle.get('projects', {}).get('entries', []):
        record = 'projects:' + project['id']
        if not allow_registry_resolution:
            continue
        repository = project.get('repository')
        if not repository or project.get('kind') not in ('github_repository', 'project_candidate'):
            continue
        if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', repository):
            continue
        endpoint = f'https://api.github.com/repos/{repository}/releases?per_page=5'
        if endpoint in mapped_endpoints[record]:
            continue
        add_generated(f'pr-{project["id"]}-releases', endpoint,
                      'releases', [record], access='public_allowed', auth_required=False,
                      evidence=['https://docs.github.com/en/rest/releases/releases'],
                      priority=project.get('priority', 'secondary'), rotation='secondary')

    merged = list(bundle.get('channels', {}).get('entries', []))
    merged.extend(generated)
    deduped = {}
    for row in merged:
        endpoint = canonical_url(row['endpoint'])
        key = row['id']
        if key in deduped:
            continue
        deduped[key] = row

    generated_ids = {row['id'] for row in generated}
    for row in deduped.values():
        exact = (row['id'] in generated_ids) or (
            row == trusted.get(row['id']) and all(ours.get(r) == originals.get(r) for r in row['record_ids']))
        url, kind = row['endpoint'], row['adapter_id']
        parts = urlsplit(url)
        mechanism = kind in ADAPTERS
        if kind == 'hn':
            mechanism = url == 'https://hacker-news.firebaseio.com/v0/newstories.json'
        if kind == 'releases':
            mechanism = (parts.hostname == 'api.github.com' and bool(re.fullmatch(r'/repos/[\w.-]+/[\w.-]+/releases', parts.path))
                         and bool(re.fullmatch(r'per_page=([1-9]|1[0-9]|20)', parts.query)))
        if kind == 'arxiv_atom':
            mechanism = parts.hostname == 'export.arxiv.org' and parts.path == '/api/query'
        if kind == 'github_activity':
            try:
                activity_login(url)
            except ValueError:
                mechanism = False
            mechanism = mechanism and len(row['author_record_ids']) == 1 and row['record_ids'] == row['author_record_ids']
        if kind == 'bsky_author_feed':
            try:
                author_handle(url)
            except ValueError:
                mechanism = False
            mechanism = mechanism and len(row['author_record_ids']) == 1 and row['record_ids'] == row['author_record_ids']
        plan = {**row, 'wired': mechanism, 'access': blocks.get(url, row['access'] if exact else 'policy_unknown'),
                'fixture_tested': exact and row.get('fixture_tested', False), 'service': service_bucket(url)}
        plan['minimum_poll_seconds'] = max(plan['minimum_poll_seconds'], poll_floors.get(url, 0))
        if not exact:
            plan.update(author_record_ids=[], identity_evidence=[], policy_evidence=[])
        plan['fingerprint'] = hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()
        plans[row['id']] = plan
    return plans


def bundled_registry(root=None):
    from radar.config import read_file, validate_bundle
    root = Path(root) if root is not None else Path(__file__).resolve().parents[2]
    reviewed = validate_bundle(root / PRESET, root)
    records = parse_json(read_file(root / MATRIX))['records']
    return reviewed, matrix_blocks(records), matrix_record_policies(records)
