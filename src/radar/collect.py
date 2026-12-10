"""One serial governed dispatch boundary for reviewed public endpoints."""

import time
import uuid
import http.client
import math
import json
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser
import ssl
from dataclasses import dataclass

from radar.channels import ADAPTERS, OK, WEB_FEEDS, XML, bundled_registry, policy_state, registry_fingerprints, resolve_channels
from radar.core import MAX_BYTES, parse_hn, parse_json
from radar.governor import Deferred, Governor
from radar.net import Response, TransportFailure, fetch_https, validate_endpoint

RUN_BYTE_LIMIT = 50 * 1024 * 1024

@dataclass(frozen=True)
class FetchResult:
    state: str
    body: bytes = b''
    error_code: str | None = None
    deferral_reason: str | None = None
    next_at: float | None = None


class Collector(Governor):
    def __init__(self, path, *, transport=fetch_https, now=time.time, sleep=time.sleep, jitter=None, run_limit=100, day_limit=500, service_limit=None, root=None, bind_default=True):
        (self.reviewed, self.matrix_denials, self.matrix_record_policies,
         self.seed_migrations) = bundled_registry(root, with_seed_migrations=True)
        self.plans = resolve_channels(self.reviewed, self.reviewed, self.matrix_denials,
                                      record_policies=self.matrix_record_policies)
        self.scope = 'ai-engineering'
        self._details = {}
        kwargs = {'now': now, 'run_limit': run_limit, 'day_limit': day_limit, 'service_limit': service_limit}
        if jitter is not None:
            kwargs['jitter'] = jitter
        super().__init__(path, **kwargs)
        self.transport, self.sleep = transport, sleep
        self.run_id = str(uuid.uuid4())
        self.attempts = self.cache_hits = self.bytes = 0
        self.begin_run(self.run_id)
        self.stopped_services = set()
        with self.con:
            old_cache = self.con.execute("SELECT 1 FROM sqlite_master WHERE name='fetch_cache'").fetchone()
            bound = self.con.execute("SELECT 1 FROM sqlite_master WHERE name='channel_approvals'").fetchone()
            if old_cache and not bound:
                # Pre-fingerprint approvals cannot certify the identity of retained bodies.
                self.con.execute('UPDATE fetch_cache SET body=NULL,etag=NULL,modified=NULL')
            self.con.execute('CREATE TABLE IF NOT EXISTS fetch_cache (url TEXT PRIMARY KEY, body BLOB, etag TEXT, modified TEXT, fresh_until REAL NOT NULL)')
            self.con.execute('CREATE TABLE IF NOT EXISTS source_health (url TEXT PRIMARY KEY, state TEXT NOT NULL, failures INTEGER NOT NULL DEFAULT 0, checked_at REAL NOT NULL)')
            self.con.execute('CREATE TABLE IF NOT EXISTS service_blocks (service TEXT PRIMARY KEY, state TEXT NOT NULL)')
            self.con.execute('CREATE TABLE IF NOT EXISTS service_failures (service TEXT PRIMARY KEY, failures INTEGER NOT NULL)')
            self.con.execute('CREATE TABLE IF NOT EXISTS channel_approvals (radar TEXT, source TEXT, fingerprint TEXT NOT NULL, endpoint TEXT NOT NULL, PRIMARY KEY(radar,source))')
            self.con.execute('CREATE TABLE IF NOT EXISTS channel_exclusions (radar TEXT, source TEXT, excluded_at REAL NOT NULL, PRIMARY KEY(radar,source))')
            self.con.execute('CREATE TABLE IF NOT EXISTS preset_scope_approvals (radar TEXT PRIMARY KEY, records TEXT NOT NULL, approved_at REAL NOT NULL)')
            self.con.execute('CREATE TABLE IF NOT EXISTS preset_channel_grants (radar TEXT, source TEXT, PRIMARY KEY(radar,source))')
            self.con.execute('CREATE TABLE IF NOT EXISTS resolved_channel_registry (radar TEXT, source TEXT, fingerprint TEXT NOT NULL, plan TEXT NOT NULL, PRIMARY KEY(radar,source))')
            self.con.execute('CREATE TABLE IF NOT EXISTS channel_cache_urls (fingerprint TEXT, url TEXT, PRIMARY KEY(fingerprint,url))')
            self.con.execute('CREATE TABLE IF NOT EXISTS rotation (endpoint TEXT PRIMARY KEY, visits INTEGER NOT NULL, last_visit REAL NOT NULL, last_success REAL)')
            if 'owner' not in {r[1] for r in self.con.execute('PRAGMA table_info(service_blocks)')}:
                self.con.execute('ALTER TABLE service_blocks ADD COLUMN owner TEXT')
            if 'error_code' not in {r[1] for r in self.con.execute('PRAGMA table_info(source_health)')}:
                self.con.execute('ALTER TABLE source_health ADD COLUMN error_code TEXT')

        if bind_default:
            self.bind(self.scope, self.plans, record_fingerprints=registry_fingerprints(self.reviewed))

    def bind(self, scope, plans, *, record_fingerprints=None):
        self.scope, self.plans = scope, plans
        with self.con:
            self.con.execute('DELETE FROM resolved_channel_registry WHERE radar=?', (scope,))
            for source, plan in plans.items():
                self.con.execute(
                    'INSERT INTO resolved_channel_registry VALUES (?,?,?,?)',
                    (scope, source, plan['fingerprint'], json.dumps(plan, sort_keys=True)),
                )
            rows = self.con.execute('SELECT source,fingerprint,endpoint FROM channel_approvals WHERE radar=?', (scope,)).fetchall()
            for source, fingerprint, endpoint in rows:
                if source not in plans or plans[source]['fingerprint'] != fingerprint:
                    self._expire_binding(source, fingerprint, endpoint)
            approval = self.con.execute(
                'SELECT records FROM preset_scope_approvals WHERE radar=?', (scope,)
            ).fetchone()
            if approval and record_fingerprints is not None:
                approved_records = json.loads(approval[0])
                excluded = {row[0] for row in self.con.execute(
                    'SELECT source FROM channel_exclusions WHERE radar=?', (scope,)
                )}
                grants = self.con.execute(
                    'SELECT source FROM preset_channel_grants WHERE radar=?', (scope,)
                ).fetchall()
                for (source,) in grants:
                    plan = plans.get(source)
                    if (plan is None or any(
                            approved_records.get(record) != record_fingerprints.get(record)
                            for record in plan['record_ids'])):
                        if plan is not None:
                            self._expire_binding(source, plan['fingerprint'], plan['endpoint'])
                        self.con.execute(
                            'DELETE FROM preset_channel_grants WHERE radar=? AND source=?',
                            (scope, source),
                        )
                # A registry-record approval is not consent for newly discovered
                # endpoints. Existing exact channel approvals remain; changed or
                # additional channels require another explicit review.

    def _expire_binding(self, source, fingerprint, endpoint):
        self.con.execute('DELETE FROM channel_approvals WHERE radar=? AND source=?', (self.scope, source))
        self.con.execute('UPDATE fetch_cache SET body=NULL,etag=NULL,modified=NULL WHERE url=? OR url IN (SELECT url FROM channel_cache_urls WHERE fingerprint=?)',
                         (endpoint, fingerprint))
        self.con.execute('DELETE FROM channel_cache_urls WHERE fingerprint=?', (fingerprint,))

    def approved(self):
        return [source for source, fingerprint in self.con.execute(
            'SELECT source,fingerprint FROM channel_approvals WHERE radar=? ORDER BY source', (self.scope,))
                if source in self.plans and self.plans[source]['fingerprint'] == fingerprint]

    def approve(self, source):
        plan = self.plans[source]
        if policy_state(plan):
            raise ValueError('channel lacks reviewed eligible public access')
        with self.con:
            self.con.execute('DELETE FROM channel_exclusions WHERE radar=? AND source=?',
                             (self.scope, source))
            self.con.execute('DELETE FROM preset_channel_grants WHERE radar=? AND source=?',
                             (self.scope, source))
            self.con.execute('INSERT OR REPLACE INTO channel_approvals VALUES (?,?,?,?)',
                             (self.scope, source, plan['fingerprint'], plan['endpoint']))
            self.con.execute("DELETE FROM source_health WHERE url=? AND state IN ('restricted','stale')", (plan['endpoint'],))
            self.con.execute('DELETE FROM service_blocks WHERE service=? AND (owner=? OR owner IS NULL)',
                             (plan['service'], plan['endpoint']))

    def disable(self, source):
        plan = self.plans[source]
        with self.con:
            self.con.execute('INSERT OR REPLACE INTO channel_exclusions VALUES (?,?,?)',
                             (self.scope, source, self.now()))
            self.con.execute('DELETE FROM preset_channel_grants WHERE radar=? AND source=?',
                             (self.scope, source))
            self._expire_binding(source, plan['fingerprint'], plan['endpoint'])

    def gate(self, source):
        plan = self.plans[source]
        state = policy_state(plan)
        if state:
            return state
        approved = self.con.execute('SELECT 1 FROM channel_approvals WHERE radar=? AND source=? AND fingerprint=?',
                                    (self.scope, source, plan['fingerprint'])).fetchone()
        return None if approved else 'disabled'

    def _state(self, url, state, failure=False, error_code=None):
        with self.con:
            self.con.execute('INSERT INTO source_health(url,state,failures,checked_at,error_code) VALUES (?,?,?,?,?) ON CONFLICT(url) DO UPDATE SET state=excluded.state,failures=CASE WHEN ? THEN failures+1 ELSE 0 END,checked_at=excluded.checked_at,error_code=excluded.error_code', (url, state, int(failure), self.now(), error_code, failure))
        failures = self.con.execute('SELECT failures FROM source_health WHERE url=?', (url,)).fetchone()[0]
        return failures

    def fetch(self, source, *, detail_id=None, robots=False, article_url=None):
        plan = self.plans[source]
        denied = self.gate(source)
        if denied:
            return FetchResult(denied)
        if self.scope == 'ai-engineering':
            from radar.channels import editorial_channel, publication_channel
            if (editorial_channel(self.scope, plan)
                    and not publication_channel(self.scope, plan)):
                # An old/manual approval cannot bypass the qualification
                # receipt check at the transport boundary.
                return FetchResult('qualification_required')
        url, kind, service = plan['endpoint'], plan['adapter_id'], plan['service']
        blocked = self.con.execute('SELECT state,owner FROM service_blocks WHERE service=?', (service,)).fetchone()
        if blocked:
            health = self.con.execute('SELECT error_code FROM source_health WHERE url=?', (blocked[1],)).fetchone()
            return FetchResult(blocked[0], error_code=health[0] if health else None)
        allowed_urls = {url}
        if article_url is not None:
            if robots or detail_id is not None or kind not in WEB_FEEDS:
                raise ValueError('article dispatch mismatch')
            from radar.publications import authorize
            authorize(self,source,article_url)
            allowed_urls.add(article_url)
        if kind in WEB_FEEDS:
            robots_url = 'https://' + urlsplit(url).netloc + '/robots.txt'
            allowed_urls.add(robots_url)
        if kind == 'hn':
            allowed_urls.update(f'https://hacker-news.firebaseio.com/v0/item/{ident}.json'
                                for ident in self._details.get(source, ()))
        if detail_id is not None:
            if kind != 'hn' or type(detail_id) is not int or detail_id not in self._details.get(source, ()):
                raise ValueError('detail outside bounded selection from authorized list')
            url = f'https://hacker-news.firebaseio.com/v0/item/{detail_id}.json'
        if article_url is not None:
            url=article_url
        if robots:
            if kind not in WEB_FEEDS or detail_id is not None:
                raise ValueError('robots source mismatch')
            url = robots_url
        elif kind in WEB_FEEDS:
            previous = self.con.execute('SELECT state,error_code,checked_at FROM source_health WHERE url=?', (url,)).fetchone()
            if previous and previous[0] in ('restricted', 'stale'):
                return FetchResult(previous[0], error_code=previous[1])
            # A feed in source backoff must not trigger a fresh robots request.
            # Fresh reusable bodies retain the ordinary robots/permission checks.
            if previous and previous[0] == 'failed' and previous[2] + plan['minimum_poll_seconds'] > self.now():
                cached = self.con.execute('SELECT body,fresh_until FROM fetch_cache WHERE url=?', (url,)).fetchone()
                if not cached or cached[0] is None or cached[1] <= self.now():
                    return FetchResult('deferred_ttl', error_code=previous[1], deferral_reason='source_backoff',
                                       next_at=previous[2] + plan['minimum_poll_seconds'])
            robots_result = self._robots(source,target_url=article_url)
            if robots_result:
                if robots_result.state == 'restricted':
                    self._state(url, 'restricted', error_code=robots_result.error_code)
                return robots_result
        validate_endpoint(url, allowed_urls)
        state = self.con.execute('SELECT state,checked_at,error_code FROM source_health WHERE url=?', (url,)).fetchone()
        absent_robots = robots and state and state[0]=='stale' and state[2] in ('endpoint_not_found','endpoint_gone')
        if absent_robots and state[1]+min(plan['minimum_poll_seconds'],86400)>self.now():
            # RFC 9309 section 2.3.1.3: known absent robots, not a gone feed.
            return FetchResult('cached',b'')
        if state and state[0] in ('restricted', 'stale') and not absent_robots:
            return FetchResult(state[0], error_code=state[2])
        cache = self.con.execute('SELECT body,etag,modified,fresh_until FROM fetch_cache WHERE url=?', (url,)).fetchone()
        if cache and cache[3] > self.now():
            if cache[0] is not None:
                self.cache_hits += 1
                return FetchResult('cached', cache[0])
            return FetchResult('deferred_ttl', error_code=state[2] if state else None, deferral_reason='cache_ttl', next_at=cache[3])
        cooldown = self.con.execute('SELECT until FROM cooldowns WHERE service=?', (service,)).fetchone()
        if service in self.stopped_services or (cooldown and cooldown[0] > self.now()):
            return FetchResult('cooldown', deferral_reason='service_cooldown', next_at=cooldown[0] if cooldown else None)
        if state and state[0] == 'failed' and state[1] + plan['minimum_poll_seconds'] > self.now():
            return FetchResult('deferred_ttl', error_code=state[2], deferral_reason='source_backoff', next_at=state[1]+plan['minimum_poll_seconds'])
        elapsed = self.active_elapsed(self.run_id)
        self.persist_active_time(self.run_id)
        if elapsed >= 900:
            return FetchResult('deferred_budget', deferral_reason='run_duration')
        byte_reservation = MAX_BYTES + 1
        if self.run_bytes(self.run_id) + byte_reservation > RUN_BYTE_LIMIT:
            return FetchResult('deferred_budget', deferral_reason='run_bytes')
        next_start = self.con.execute('SELECT next_start FROM starts WHERE service=?', (service,)).fetchone()
        if next_start and next_start[0] > self.now():
            self.sleep(min(7, next_start[0] - self.now()))
        if not self.reserve_run_bytes(self.run_id, byte_reservation, RUN_BYTE_LIMIT):
            return FetchResult('deferred_budget', deferral_reason='run_bytes')
        try:
            self.reserve(self.run_id, service)
        except Deferred as exc:
            self.settle_run_bytes(self.run_id, byte_reservation, 0)
            return FetchResult('deferred_budget', deferral_reason=exc.reason, next_at=exc.next_at)
        self.attempts += 1
        headers = {'Accept': 'text/plain' if robots else ('application/atom+xml, application/rss+xml, application/xml, text/xml' if kind in XML else 'application/feed+json, application/json')}
        if cache and cache[0] is not None:
            if cache[1]: headers['If-None-Match'] = cache[1]
            if cache[2]: headers['If-Modified-Since'] = cache[2]
        byte_reservation_pending = True
        try:
            if self.transport is fetch_https:
                response = self.transport(url, headers, allowed_urls=allowed_urls)
            else:
                response = self.transport(url, headers)
            h = {k.lower(): v for k, v in response.headers.items()}
            # Bluesky uses RateLimit-*; GitHub uses X-RateLimit-*.
            for field in ('remaining','reset'):
                if 'ratelimit-'+field in h:
                    h.setdefault('x-ratelimit-'+field,h['ratelimit-'+field])
            self.bytes += len(response.body)
            self.settle_run_bytes(self.run_id, byte_reservation, len(response.body))
            byte_reservation_pending = False
            self.persist_active_time(self.run_id)
            if len(response.body) > MAX_BYTES or h.get('content-encoding', 'identity').lower() not in ('identity', ''):
                raise ValueError('response limit')
            if response.status == 429 or (response.status == 403 and (h.get('x-ratelimit-remaining') == '0' or 'retry-after' in h)):
                self.rate_limited(service, h.get('retry-after'))
                if h.get('x-ratelimit-remaining') == '0':
                    try: reset = float(h['x-ratelimit-reset'])
                    except (KeyError, ValueError): reset = self.now() + 3600
                    if math.isfinite(reset): self.cooldown(service, max(reset,self.now()+3600))
                self.stopped_services.add(service)
                self._state(url, 'rate_limited', error_code='http_rate_limited')
                return FetchResult('rate_limited', error_code='http_rate_limited')
            if 'retry-after' in h:
                self.rate_limited(service,h['retry-after'])
            if h.get('x-ratelimit-remaining') == '0':
                try: reset = float(h['x-ratelimit-reset'])
                except (KeyError, ValueError): reset = self.now() + 3600
                if not math.isfinite(reset): reset = self.now() + 3600
                self.cooldown(service, max(reset, self.now() + 3600))
            missing_robots = robots and response.status in (404,410)
            if response.status in (401, 403, 451, 404, 410) and not missing_robots:
                state = 'stale' if response.status in (404, 410) else 'restricted'
                code = {401: 'authentication_required', 403: 'access_denied', 451: 'legal_restriction',
                        404: 'endpoint_not_found', 410: 'endpoint_gone'}[response.status]
                self._state(url, state, error_code=code)
                if state == 'restricted':
                    with self.con:
                        self.con.execute('INSERT INTO service_blocks(service,state,owner) VALUES (?,?,?) ON CONFLICT(service) DO UPDATE SET state=excluded.state,owner=excluded.owner', (service, state, plan['endpoint']))
                return FetchResult(state, error_code=code)
            if response.status == 304:
                if not cache or cache[0] is None:
                    raise ValueError('304 without cache')
                body, state = cache[0], 'unchanged'
            elif missing_robots:
                # Cache only the empty rules representation, never a 404 HTML body.
                body, state = b'', 'fetched'
            elif response.status == 200:
                mime = h.get('content-type', '').split(';', 1)[0].strip().lower()
                allowed = ('text/plain',) if robots else ('text/html','application/xhtml+xml') if article_url is not None else (('application/atom+xml', 'application/rss+xml', 'application/xml', 'text/xml') if kind in XML else (('application/feed+json', 'application/json') if kind == 'json_feed' else ('application/json',)))
                if mime not in allowed:
                    raise ValueError('unexpected response type')
                body, state = response.body, 'fetched'
            else:
                raise TransportFailure('http_redirect_rejected' if 300 <= response.status < 400 else
                                       'http_server_failure' if 500 <= response.status < 600 else 'http_status_rejected')
            # Conservatively discard no-cache bodies too: never present an
            # unvalidated response as fresh or bypass the six-hour floor.
            control = h.get('cache-control', '').lower()
            no_store = 'no-store' in control or 'no-cache' in control
            import re
            match = re.search(r'(?:^|,)\s*max-age=(\d+)', h.get('cache-control', ''))
            ttl = max(plan['minimum_poll_seconds'], min(int(match[1]), 31536000)) if match else plan['minimum_poll_seconds']
            if robots:
                ttl = min(ttl, 86400)
            if h.get('x-poll-interval', '').isdigit():
                ttl = max(ttl, min(int(h['x-poll-interval']), 31536000))
            with self.con:
                self.con.execute('INSERT OR IGNORE INTO channel_cache_urls VALUES (?,?)', (plan['fingerprint'], url))
                self.con.execute('INSERT INTO fetch_cache VALUES (?,?,?,?,?) ON CONFLICT(url) DO UPDATE SET body=excluded.body,etag=excluded.etag,modified=excluded.modified,fresh_until=excluded.fresh_until', (url, None if no_store else body, None if no_store else h.get('etag', cache[1] if cache else None), None if no_store else h.get('last-modified', cache[2] if cache else None), self.now() + ttl))
            self._state(url, state)
            with self.con:
                self.con.execute('INSERT INTO service_failures VALUES (?,0) ON CONFLICT(service) DO UPDATE SET failures=0', (service,))
            return FetchResult(state, body)
        except (OSError, ValueError, TimeoutError, http.client.HTTPException) as exc:
            if byte_reservation_pending:
                self.settle_run_bytes(self.run_id, byte_reservation, 0)
            self.persist_active_time(self.run_id)
            if isinstance(exc, TransportFailure):
                code = exc.code if exc.code in ('dns_failure', 'dns_timeout', 'http_redirect_rejected',
                                               'http_server_failure', 'http_status_rejected') else 'transport_failure'
            elif isinstance(exc, ssl.SSLError): code = 'tls_failure'
            elif isinstance(exc, TimeoutError): code = 'request_timeout'
            elif isinstance(exc, http.client.HTTPException): code = 'http_protocol_failure'
            elif isinstance(exc, ValueError):
                # Only fixed internal reasons become diagnostics; never expose
                # exception/response text supplied by an external service.
                code = {'response size limit': 'response_size_limit',
                        'response limit': 'response_size_limit',
                        'raw response limit': 'response_size_limit',
                        'response header limit': 'response_header_limit',
                        'unexpected response type': 'unexpected_content_type',
                        'compressed response unsupported': 'unsupported_compression',
                        'truncated response': 'truncated_response'}.get(str(exc), 'policy_or_response_rejection')
            else: code = 'connection_failure'
            self._state(url, 'failed', True, code)
            with self.con:
                self.con.execute('INSERT INTO service_failures VALUES (?,1) ON CONFLICT(service) DO UPDATE SET failures=failures+1', (service,))
            if self.con.execute('SELECT failures FROM service_failures WHERE service=?', (service,)).fetchone()[0] >= 3:
                self.cooldown(service, self.now() + 3600)
            return FetchResult('failed', error_code=code)

    def _robots(self, source, *, target_url=None):
        result = self.fetch(source, robots=True)
        if result.state not in OK:
            return FetchResult(result.state, error_code=result.error_code or 'robots_unavailable', deferral_reason=result.deferral_reason, next_at=result.next_at)
        try:
            text = result.body.decode('utf-8', errors='strict')
        except UnicodeError:
            return FetchResult('restricted', error_code='robots_invalid')
        meaningful = False
        agents = False
        for line in text.splitlines():
            directive, _, value = line.partition('#')[0].partition(':')
            if directive.strip():
                meaningful = True
            if directive.strip().lower() == 'user-agent' and value.strip():
                agents = True
                if value.strip() == '*':
                    continue
            if '*' in value or '$' in value or directive.strip().lower() in ('crawl-delay', 'request-rate'):
                return FetchResult('restricted', error_code='robots_requires_review')
        if meaningful and not agents:
            return FetchResult('restricted', error_code='robots_invalid')
        parser = RobotFileParser()
        parser.parse(text.splitlines())
        if not parser.can_fetch('Radar', target_url or self.plans[source]['endpoint']):
            return FetchResult('restricted', error_code='robots_denial')
        return None

    def collect(self, source):
        plan = self.plans[source]
        result = self.fetch(source)
        coverage = {'source': source, 'state': result.state}
        if result.error_code:
            coverage['error_code'] = result.error_code
        if result.deferral_reason:
            coverage.update(deferral_reason=result.deferral_reason, next_at=result.next_at)
        if result.state not in OK:
            return [], coverage
        kind, record = plan['adapter_id'], plan['record_ids'][0]
        try:
            warnings = []
            parsed = ADAPTERS[kind](result.body, record, base_url=plan['endpoint'], warnings=warnings)
            if kind == 'hn':
                items = []
                coverage['detail_states'] = []
                self._details[source] = parsed
                for ident in parsed:
                    detail = self.fetch(source, detail_id=ident)
                    coverage['detail_states'].append(detail.state)
                    if detail.state not in OK:
                        coverage['state'] = detail.state
                        if detail.error_code:
                            coverage['error_code'] = detail.error_code
                        if detail.deferral_reason:
                            coverage.update(deferral_reason=detail.deferral_reason, next_at=detail.next_at)
                        break
                    row = parse_json(detail.body)
                    if row is not None and (not isinstance(row, dict) or row.get('id') != ident):
                        raise ValueError('HN detail identity mismatch')
                    items.extend(parse_hn(json.dumps([row]).encode(), record))
            else:
                items = parsed
            coverage.update(items=len(items), invalid_entries=sum(w != 'feed entries truncated' for w in warnings),
                            feed_truncated='feed entries truncated' in warnings)
            return items, coverage
        except (ValueError, UnicodeError):
            # A malformed interface needs review, not repeated parsing of the
            # same cached body or automatic network retries after TTL expiry.
            # The body is untrusted and must not remain available to resume,
            # backup, or a later approval. Keep only the health receipt and
            # cache freshness deadline; discard validators so a reviewed retry
            # cannot accept a 304 for the quarantined representation.
            with self.con:
                self.con.execute(
                    'UPDATE fetch_cache SET body=NULL,etag=NULL,modified=NULL '
                    'WHERE url=? OR url IN '
                    '(SELECT url FROM channel_cache_urls WHERE fingerprint=?)',
                    (plan['endpoint'], plan['fingerprint']),
                )
            self._state(plan['endpoint'], 'stale', error_code='invalid_source_payload')
            coverage.update(state='failed_parse', error_code='invalid_source_payload')
            return [], coverage
        finally:
            self._details.pop(source, None)


def __getattr__(name):
    if name == 'CATALOG':
        reviewed, blocks, record_policies = bundled_registry()
        return {ident: {'url': plan['endpoint'], 'service': plan['service'], 'kind': plan['adapter_id'],
                        'record_id': plan['record_ids'][0]}
                for ident, plan in resolve_channels(reviewed, reviewed, blocks,
                                                     record_policies=record_policies).items()}
    raise AttributeError(name)
