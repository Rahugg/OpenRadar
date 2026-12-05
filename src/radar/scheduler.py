"""Serial scheduling by least-served round, then core priority within each round."""
from collections import defaultdict
from dataclasses import replace
from datetime import datetime, timezone

from radar.channels import OK,hn_ids,publication_channel


def iso(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat() if value is not None else None


def collect_selected(reader, sources, *, on_progress=None, exclude_adapters=()):
    groups = defaultdict(list)
    for source in dict.fromkeys(sources):
        if source not in reader.plans:
            raise ValueError('unknown source')
        plan = reader.plans[source]
        groups[(plan['endpoint'], reader.gate(source))].append(plan)
    rotation = {url: (visits, last) for url, visits, last in reader.con.execute('SELECT endpoint,visits,last_visit FROM rotation')}

    def order(entry):
        (url, gate), plans = entry
        visits, last = rotation.get(url, (0, 0))
        return (gate is not None, visits, all(p['priority'] != 'core' for p in plans), last, url)

    # Interleave services within least-served rounds. A service with many
    # channels cannot consume the entire run before another gets its first turn.
    rounds = defaultdict(int)
    ranked = []
    for entry in sorted(groups.items(), key=order):
        service = entry[1][0]['service']
        key = order(entry)
        ranked.append(((key[0], rounds[service], *key[1:]),entry))
        rounds[service] += 1
    coverage, items = [], []
    for index, (_, ((endpoint, gate), plans)) in enumerate(sorted(ranked,key=lambda row:row[0])):
        if on_progress:
            on_progress('collecting', current=index, total=len(groups))
        primary = max(plans, key=lambda p: p['minimum_poll_seconds'])
        source = primary['id']
        before = reader.attempts
        if gate is None and primary['adapter_id'] in exclude_adapters:
            found, status = [], {'source': source, 'state': 'editorially_excluded'}
        else:
            found, status = reader.collect(source)
        attempted = reader.attempts - before
        state = status['state']
        parsed = state in OK
        if attempted:
            now = reader.now()
            with reader.con:
                reader.con.execute('INSERT INTO rotation VALUES (?,1,?,?) ON CONFLICT(endpoint) DO UPDATE SET visits=visits+1,last_visit=excluded.last_visit,last_success=COALESCE(excluded.last_success,last_success)',
                                   (endpoint, now, now if parsed and state != 'cached' else None))
        status.update(endpoint=endpoint, channels=[p['id'] for p in plans],
                      record_ids=sorted({i for p in plans for i in p['record_ids']}),
                      author_record_ids=sorted({i for p in plans for i in p['author_record_ids']}),
                      priority='core' if any(p['priority'] == 'core' for p in plans) else primary['priority'],
                      rotation_groups=sorted({p['rotation_group'] for p in plans}),
                      attempts=attempted,
                      scheduled=gate is None and state != 'editorially_excluded',
                      parsed=parsed)
        coverage.append(status)
        provenance = tuple((p['id'], record, record in p['author_record_ids']) for p in plans for record in p['record_ids'])
        items.extend(replace(item, channel_provenance=provenance) for item in found)
    if on_progress:
        on_progress('collecting', current=len(groups), total=len(groups))
    return items, coverage


def endpoint_counts(coverage):
    def count(predicate):
        return len({r['endpoint'] for r in coverage if 'endpoint' in r and predicate(r)})
    failures = {'failed', 'failed_parse', 'rate_limited', 'restricted', 'stale'}
    return {'selected': count(lambda r: True), 'scheduled': count(lambda r: r['scheduled']),
            'attempted': count(lambda r: r['attempts'] > 0), 'parsed': count(lambda r: r['parsed']),
            'cached': count(lambda r: r['state'] == 'cached'),
            'failed': count(lambda r: r['scheduled'] and r['state'] in failures),
            'deferred': count(lambda r: r['state'] in {'deferred_budget', 'deferred_ttl', 'cooldown'}),
            'editorially_excluded': count(lambda r: r['state'] == 'editorially_excluded'),
            'disabled': count(lambda r: not r['scheduled'] and r['state'] != 'editorially_excluded')}


def snapshot(reader, last_coverage):
    last = {ident: row for row in last_coverage for ident in row.get('channels', [])}
    approved = set(reader.approved())
    states = {}
    now = reader.now()
    # This is a read-only readiness estimate, not a reservation. The governor
    # still checks every actual attempt atomically, including intervening use.
    for ident, plan in reader.plans.items():
        url = plan['endpoint']
        row = last.get(ident, {})
        if row.get('endpoint') != url:
            row = {}
        state = row.get('state') or reader.gate(ident) or 'configured'
        cache = reader.con.execute('SELECT fresh_until FROM fetch_cache WHERE url=?', (url,)).fetchone()
        rotation = reader.con.execute('SELECT last_success FROM rotation WHERE endpoint=?', (url,)).fetchone()
        cooldown = reader.con.execute('SELECT until FROM cooldowns WHERE service=?', (plan['service'],)).fetchone()
        health = reader.con.execute('SELECT state,checked_at,error_code FROM source_health WHERE url=?', (url,)).fetchone()
        blocked = reader.con.execute('SELECT state FROM service_blocks WHERE service=?', (plan['service'],)).fetchone()
        reason = reader.gate(ident) or (blocked[0] if blocked else None)
        if health and health[0] in ('restricted', 'stale'):
            reason = health[0]
        if state == 'restricted':
            reason = state
        service = plan['service']
        wait_reason, wait_until = reader.reservation_wait(None,service)
        budget_until = wait_until or 0
        earliest = max(now, budget_until, cache[0] if cache else 0, cooldown[0] if cooldown else 0,
                       health[1] + plan['minimum_poll_seconds'] if health and health[0] == 'failed' else 0)
        # Rolling budgets can move between reports. Do not advertise an unverified exact slot.
        if not reason and state == 'deferred_budget' and budget_until <= now:
            reason = 'Budget or pacing reservation required on a later run.'
        states[ident] = {'state': state, 'collection_state': state if row.get('scheduled') else None, 'approval_state': 'approved' if ident in approved else 'not_approved',
                         'error_code': health[2] if health else None,
                         'last_successful_collection_at': iso(rotation[0]) if rotation else None,
                         'next_eligible_fetch_at': None if reason else iso(earliest),
                         'request_not_before':iso(max(now,budget_until,cooldown[0] if cooldown else 0)),
                         'next_fetch_wait_reason': (wait_reason if budget_until > now else
                            'source backoff' if health and health[0]=='failed' and health[1]+plan['minimum_poll_seconds']>now else
                            'service cooldown' if cooldown and cooldown[0]>now else None),
                         'next_fetch_unavailable_reason': reason}
    return list(reader.plans.values()), states


def _hn_dependency_wait(reader, ident, plan, state, body):
    """A cached HN list is useful only when its bounded item requests can run."""
    try:
        ids=hn_ids(body,ident)
    except ValueError:
        return {**state,'next_eligible_fetch_at':None,
                'next_fetch_unavailable_reason':'Cached HN list is invalid; source review required.'}
    waits=[]
    request_at=datetime.fromisoformat(state['request_not_before']).timestamp()
    for item_id in ids:
        url=f'https://hacker-news.firebaseio.com/v0/item/{item_id}.json'
        health=reader.con.execute('SELECT state,checked_at,error_code FROM source_health WHERE url=?',(url,)).fetchone()
        cache=reader.con.execute('SELECT body,fresh_until FROM fetch_cache WHERE url=?',(url,)).fetchone()
        if health and health[0] in ('restricted','stale'):
            return {**state,'error_code':health[2],'next_eligible_fetch_at':None,'next_fetch_unavailable_reason':health[0]}
        if cache and cache[0] is not None and cache[1]>reader.now():
            continue
        earliest=max(reader.now(),request_at,cache[1] if cache else 0,
            health[1]+plan['minimum_poll_seconds'] if health and health[0]=='failed' else 0)
        if earliest>reader.now():
            waits.append({**state,'error_code':health[2] if health else None,
                'next_eligible_fetch_at':iso(earliest),
                'next_fetch_wait_reason':state['next_fetch_wait_reason'] if request_at>reader.now() else 'HN item backoff'})
    return max(waits,key=lambda row:row['next_eligible_fetch_at']) if waits else None


def collection_readiness(reader):
    """Read-only scheduling facts. Never reserve, approve or dispatch here."""
    _, states = snapshot(reader, [])
    approved = [i for i in reader.approved() if publication_channel(reader.scope,reader.plans[i])]
    ready, blocked, times, retries = False, [], [], []
    for ident in approved:
        state, plan = states[ident], reader.plans[ident]
        reason = state['next_fetch_unavailable_reason']
        cache = reader.con.execute('SELECT body,fresh_until FROM fetch_cache WHERE url=?', (plan['endpoint'],)).fetchone()
        if not reason and cache and cache[0] is not None and cache[1]>reader.now():
            dependency = _hn_dependency_wait(reader,ident,plan,state,cache[0]) if plan['adapter_id']=='hn' else None
            if dependency is None:
                ready = True
                continue
            state = dependency
            reason = state['next_fetch_unavailable_reason']
        earliest = state['next_eligible_fetch_at']
        stamp = datetime.fromisoformat(earliest).timestamp() if earliest else None
        if not reason and stamp is not None and stamp<=reader.now():
            ready = True
            continue
        blocked.append({'source':ident, **state})
        if not reason and stamp is not None:
            times.append(stamp)
            if state['next_fetch_wait_reason']:
                retries.append(stamp)
    return {'ready':ready, 'approved':len(approved), 'blocked':blocked,
            'next_at':min(times,default=None), 'retry_at':min(retries,default=None)}
