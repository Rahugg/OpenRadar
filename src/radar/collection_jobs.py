"""Durable fixed-window newspaper collection. No network or model tools here."""
import hashlib
import json

from radar.channels import editorial_channel, policy_state, publication_channel
from radar.scheduler import endpoint_counts
from radar.telegram_counts import channel_outcome_counts

ACTIVE = ('collecting','waiting_for_allowed_requests','ready_for_analysis','analyzing','generating')


def initialize(con):
    with con:
        con.execute('CREATE TABLE IF NOT EXISTS collection_jobs ('
                    'id TEXT PRIMARY KEY, radar TEXT NOT NULL, period TEXT NOT NULL, language TEXT NOT NULL, '
                    'window_end REAL NOT NULL, state TEXT NOT NULL, manifest TEXT NOT NULL, outcomes TEXT NOT NULL, '
                    'next_at REAL, report INTEGER)')
        con.execute('CREATE TABLE IF NOT EXISTS collection_job_chats (job TEXT PRIMARY KEY REFERENCES collection_jobs(id), chat TEXT NOT NULL)')
        con.execute('CREATE TABLE IF NOT EXISTS collection_job_snapshots ('
                    'job TEXT PRIMARY KEY REFERENCES collection_jobs(id), snapshot TEXT NOT NULL)')
        # This table is append-only: outcomes stores the latest primary state,
        # while history explains every collection pass across restarts.
        con.execute('CREATE TABLE IF NOT EXISTS collection_job_attempts ('
                    'id INTEGER PRIMARY KEY AUTOINCREMENT, job TEXT NOT NULL REFERENCES collection_jobs(id), '
                    'source TEXT NOT NULL, happened_at REAL NOT NULL, state TEXT NOT NULL, '
                    'error_code TEXT, reason TEXT, next_due REAL, cache_age_seconds REAL, tier TEXT NOT NULL, '
                    'outcome TEXT NOT NULL)')


def create(app, job, radar, period, language, *, chat=None):
    app.select_channels(radar)
    now = app.now()
    approved = set(app.approved())
    excluded = {row[0] for row in app.con.execute(
        'SELECT source FROM channel_exclusions WHERE radar=?', (radar,))}
    snapshot = []
    manifest = {}
    for ident, plan in sorted(app.plans.items()):
        cache = app.con.execute('SELECT body,fresh_until FROM fetch_cache WHERE url=?',
                                (plan['endpoint'],)).fetchone()
        health = app.con.execute('SELECT state,checked_at,error_code FROM source_health WHERE url=?',
                                 (plan['endpoint'],)).fetchone()
        rotation = app.con.execute('SELECT last_success FROM rotation WHERE endpoint=?',
                                   (plan['endpoint'],)).fetchone()
        last_success = rotation[0] if rotation else None
        interval = int(plan.get('minimum_poll_seconds') or 0)
        tier = 'core' if plan.get('priority') == 'core' else str(plan.get('priority') or 'secondary')
        rotation_interval = (max(interval, 7 * 86400) if plan.get('rotation_group') == 'directory'
                             else max(interval, 2 * 86400) if tier == 'secondary'
                             else interval)
        next_due = (last_success + rotation_interval) if last_success is not None else now
        health_backoff = app.con.execute('SELECT state,checked_at FROM source_health WHERE url=?',
                                         (plan['endpoint'],)).fetchone()
        cooldown = app.con.execute('SELECT until FROM cooldowns WHERE service=?',
                                   (plan.get('service'),)).fetchone()
        next_eligible = max(next_due,
            (health_backoff[1] + interval if health_backoff and health_backoff[0] == 'failed' else 0),
            (cooldown[0] if cooldown else 0))
        cache_fresh_until = cache[1] if cache else None
        cache_fresh = cache_fresh_until is not None and cache_fresh_until > now
        gate = app.gate(ident)
        eligible = publication_channel(radar, plan)
        if ident in excluded:
            decision, reason = 'excluded', 'manual_exclusion'
        elif not editorial_channel(radar, plan):
            decision, reason = 'excluded', 'editorially_excluded'
        elif policy_state(plan) == 'auth_required':
            decision, reason = 'no_free_channel', 'auth_required'
        elif policy_state(plan):
            decision, reason = 'blocked', str(policy_state(plan))
        elif health and health[0] in ('restricted', 'stale'):
            decision, reason = 'blocked', health[0]
        elif not plan.get('publication_qualified', True):
            decision, reason = 'excluded', 'unqualified'
        elif app.gate(ident) == 'auth_required':
            decision, reason = 'no_free_channel', 'auth_required'
        elif ident not in approved:
            decision, reason = 'not_approved', 'awaiting_approval'
        elif gate:
            decision, reason = 'blocked', str(gate)
        elif now >= next_due:
            decision, reason = 'due', None
            manifest[ident] = plan['fingerprint']
        else:
            decision, reason = 'not_due', 'minimum_poll_interval'
        snapshot.append({
            'source': ident, 'fingerprint': plan['fingerprint'], 'endpoint': plan['endpoint'],
            'service': plan.get('service'), 'tier': tier, 'rotation_group': plan.get('rotation_group'),
            'minimum_poll_seconds': interval, 'rotation_interval_seconds': rotation_interval,
            'rotation_policy': 'directory_weekly' if plan.get('rotation_group') == 'directory' else
                              'secondary_alternate_day' if tier == 'secondary' else 'configured_minimum_poll',
            'eligible': eligible, 'decision': decision, 'reason': reason,
            'last_success_at': last_success, 'next_due_at': next_due,
            'next_eligible_at': next_eligible,
            'cooldown_until': cooldown[0] if cooldown else None,
            'cache_fresh_until': cache_fresh_until, 'cache_fresh': cache_fresh,
            'cache_fingerprint': hashlib.sha256(cache[0]).hexdigest() if cache and cache[0] is not None else None,
            'cache_checked_at': health[1] if health else None,
            'cache_age_seconds': max(0, now - health[1]) if health and cache_fresh else None,
            'health_state': health[0] if health else None,
            'health_error_code': health[2] if health else None,
        })
    window_hours = 168 if period == 'weekly' else 24
    preset_version = hashlib.sha256(json.dumps(
        [(row['source'], row['fingerprint']) for row in snapshot], separators=(',', ':')
    ).encode()).hexdigest()
    # Retain plans removed since the last snapshot as explicit catalog gaps.
    previous = app.con.execute(
        'SELECT s.snapshot FROM collection_job_snapshots s JOIN collection_jobs j ON j.id=s.job '
        'WHERE j.radar=? ORDER BY json_extract(s.snapshot, "$.created_at") DESC LIMIT 1',
        (radar,)).fetchone()
    current_sources = {row['source'] for row in snapshot}
    if previous:
        for removed in json.loads(previous[0]).get('plans', []):
            if removed['source'] not in current_sources:
                snapshot.append({**removed, 'eligible': False, 'decision': 'excluded',
                                 'reason': 'removed_from_active_preset'})
    decision_counts = {decision: sum(row['decision'] == decision for row in snapshot)
                       for decision in ('due', 'excluded', 'blocked', 'not_due',
                                        'no_free_channel', 'not_approved')}
    frozen = {'schema_version': 1, 'radar': radar, 'preset_version': preset_version,
              'period': period, 'window_start': now - window_hours * 3600,
              'window_end': now, 'created_at': now, 'plans': snapshot,
              'expected_sources': sorted(manifest), 'decision_counts': decision_counts}
    with app.con:
        app.con.execute('INSERT INTO collection_jobs VALUES (?,?,?,?,?,?,?,?,?,?)',
                        (job,radar,period,language,now,'collecting',json.dumps(manifest), '{}',None,None))
        app.con.execute('INSERT INTO collection_job_snapshots VALUES (?,?)',
                        (job, json.dumps(frozen, sort_keys=True)))
        if chat is not None:
            app.con.execute('INSERT INTO collection_job_chats VALUES (?,?)',(job,str(chat)))


def delivery_chat(app, job):
    row=app.con.execute('SELECT chat FROM collection_job_chats WHERE job=?',(job,)).fetchone()
    return row[0] if row else None


def state(app, job, value, *, next_at=None, report=None):
    with app.con:
        args=','.join('?' for _ in ACTIVE)
        return app.con.execute(f'UPDATE collection_jobs SET state=?,next_at=?,report=COALESCE(?,report) WHERE id=? AND state IN ({args})',
                               (value,next_at,report,job,*ACTIVE)).rowcount


def advance(app, job, *, progress=None):
    row=app.con.execute('SELECT radar,period,window_end,manifest,outcomes FROM collection_jobs WHERE id=?',(job,)).fetchone()
    radar,period,end,raw_manifest,raw_outcomes=row
    manifest,outcomes=json.loads(raw_manifest),json.loads(raw_outcomes)
    snapshot_row=app.con.execute('SELECT snapshot FROM collection_job_snapshots WHERE job=?',(job,)).fetchone()
    snapshot=json.loads(snapshot_row[0]) if snapshot_row else None
    plan_snapshot={entry['source']:entry for entry in (snapshot or {}).get('plans',[])}
    app.select_channels(radar)
    # Approval edits never silently switch a pending job to a different endpoint.
    valid={i for i,fp in manifest.items() if i in app.plans and app.plans[i]['fingerprint']==fp and app.gate(i) is None}
    if valid != set(manifest):
        state(app,job,'incomplete');return None
    pending=[i for i in manifest if outcomes.get(i,{}).get('state') not in ('fetched','cached','unchanged')]
    # Fresh non-due caches may still supply saved observations for the window.
    # Include them only when the collector can satisfy them without a request;
    # they remain outside the frozen due denominator and attempt ledger.
    cached_not_due=[entry['source'] for entry in (snapshot or {}).get('plans',[])
                    if entry.get('decision')=='not_due' and entry.get('cache_fresh')]
    if hasattr(app, 'begin_run'):
        app.begin_run(job)  # Request and active-time allowances share durable job identity.
    else:
        app.run_id=job  # Lightweight test doubles retain the request-ledger contract.
    scheduled_sources=list(dict.fromkeys([*pending,*cached_not_due]))
    # A replay of an already satisfied job must not re-enter the collector.
    # This keeps terminal evidence immutable and avoids side effects from an
    # otherwise empty collection pass.
    try:
        if scheduled_sources:
            result=app.collect_for_digest(radar,period,on_progress=progress,
                                          sources=scheduled_sources,window_end=end)
        else:
            result={'outcomes': []}
            if radar == 'ai-engineering':
                from radar.publications import pending_summary
                window_start=(snapshot or {}).get('window_start',
                    end - (168 if period == 'weekly' else 24) * 3600)
                result['linked_publications']=pending_summary(app,start=window_start,end=end)
    finally:
        if hasattr(app, 'persist_active_time'):
            app.persist_active_time(job)
    # A source belongs to one endpoint plan in a frozen job. If the collector
    # reports it more than once in a pass, do not let the last row silently
    # overwrite the primary outcome or inflate the append-only attempt ledger.
    source_outcomes = {}
    duplicate_sources = set()
    for outcome in result['outcomes']:
        eligible_by_channel = outcome.get('eligible_identities_by_channel', {})
        for source in outcome['channels']:
            if source not in manifest:
                continue
            channel_outcome = dict(outcome)
            if source in eligible_by_channel:
                channel_outcome['eligible_identities'] = eligible_by_channel[source]
            member=plan_snapshot.get(source,{})
            channel_outcome.update(source=source, tier=member.get('tier'),
                                   expected=True, next_due_at=member.get('next_due_at'))
            if source in source_outcomes:
                duplicate_sources.add(source)
            else:
                source_outcomes[source] = channel_outcome
    for source in duplicate_sources:
        member = plan_snapshot.get(source, {})
        source_outcomes[source] = {
            'source': source, 'endpoint': member.get('endpoint'), 'channels': [source],
            'state': 'failed', 'attempts': 0, 'scheduled': False, 'parsed': False,
            'expected': True, 'error_code': 'duplicate_source_outcome',
            'deferral_reason': 'collector_returned_multiple_outcomes',
            'tier': member.get('tier'), 'next_due_at': member.get('next_due_at'),
        }
    attempt_rows = []
    for source, channel_outcome in source_outcomes.items():
        outcomes[source] = channel_outcome
        member=plan_snapshot.get(source,{})
        next_due=channel_outcome.get('next_at') or channel_outcome.get('retry_at') or member.get('next_due_at')
        attempt_rows.append((job, source, app.now(), channel_outcome.get('state','not_checked'),
                             channel_outcome.get('error_code'),
                             channel_outcome.get('deferral_reason') or channel_outcome.get('reason'),
                             next_due, member.get('cache_age_seconds'), member.get('tier','unknown'),
                             json.dumps(channel_outcome, sort_keys=True)))
    # Any due plan absent from this pass remains explicitly unchecked.
    for source in pending:
        if source not in outcomes:
            member=plan_snapshot.get(source,{})
            status={'source':source,'endpoint':member.get('endpoint'),'channels':[source],
                    'state':'not_checked','attempts':0,'scheduled':False,'parsed':False,'expected':True,
                    'error_code':None,'deferral_reason':'collector_returned_no_outcome',
                    'tier':member.get('tier'),'next_due_at':member.get('next_due_at')}
            outcomes[source]=status
            attempt_rows.append((job,source,app.now(),status['state'],None,status['deferral_reason'],
                                 status['next_due_at'],member.get('cache_age_seconds'),
                                 member.get('tier','unknown'),json.dumps(status,sort_keys=True)))
    # The latest outcomes and their append-only history are one durable fact.
    # A crash or constraint failure must not commit only half of the ledger.
    with app.con:
        app.con.executemany('INSERT INTO collection_job_attempts '
            '(job,source,happened_at,state,error_code,reason,next_due,cache_age_seconds,tier,outcome) '
            'VALUES (?,?,?,?,?,?,?,?,?,?)', attempt_rows)
        app.con.execute('UPDATE collection_jobs SET outcomes=? WHERE id=?',(json.dumps(outcomes),job))
    # A source restriction limits collection, not publication of available news.
    # Keep every outcome so the issue accurately reports missing coverage.
    rows=list({row.get('endpoint') or app.plans.get(source,{}).get('endpoint'):row
               for source,row in outcomes.items()
               if row.get('endpoint') or app.plans.get(source,{}).get('endpoint')}.values())
    parsed=[row for row in rows if row['state'] in ('fetched','cached','unchanged')]
    counts=endpoint_counts(rows)
    channel_counts=channel_outcome_counts(manifest,outcomes)
    status='complete' if not manifest else ('complete' if channel_counts['not_checked']==0 and
        channel_counts['failed']==0 and channel_counts['deferred']==0 else 'partial')
    if snapshot is None:
        snapshot={'schema_version':0,'radar':radar,'period':period,'window_end':end,
                  'expected_sources':sorted(manifest),'plans':[
                      {'source':source,'fingerprint':fp,'tier':'unknown','decision':'due'}
                      for source,fp in sorted(manifest.items())]}
    def primary_outcome(source):
        raw = outcomes.get(source, {'state':'not_checked'})
        state_value = raw.get('state')
        if state_value == 'fetched':
            state_value = 'checked_quiet' if not raw.get('eligible_identities') else 'fetched'
        elif state_value == 'cached':
            state_value = 'cache_satisfied'
        elif state_value == 'unchanged':
            state_value = 'cache_satisfied'
        elif state_value in ('deferred_budget',):
            state_value = 'deferred_budget'
        elif state_value in ('cooldown', 'deferred_ttl'):
            state_value = 'deferred_cooldown'
        elif state_value in ('failed', 'failed_parse', 'rate_limited', 'restricted', 'stale'):
            state_value = 'unavailable'
        else:
            state_value = 'pending'
        return {**raw, 'state':state_value, 'fingerprint':manifest[source],
                'window_start':snapshot.get('window_start'), 'window_end':end,
                'recorded_at':app.now()}
    snapshot.update(status=status, outcomes={source:primary_outcome(source) for source in manifest})
    decisions = snapshot.get('decision_counts') or {
        decision: sum(entry.get('decision') == decision for entry in snapshot.get('plans', []))
        for decision in ('due', 'excluded', 'blocked', 'not_due', 'no_free_channel', 'not_approved')}
    result.update(approved_relevant_channels=len(manifest),
                  current_channels=channel_counts['fetched_with_relevant_material']+channel_counts['cache_reused_with_relevant_material']+channel_counts['no_relevant_publication'],
                  deferred_channels=channel_counts['deferred'],
                  unavailable_channels=channel_counts['failed'],
                  cooldown_channels=sum(row['state']=='cooldown' for row in rows),
                  updated_channels=channel_counts['fetched_with_relevant_material'],
                  no_new_publications=channel_counts['no_relevant_publication'],
                  eligible_materials=len({i for row in parsed for i in row.get('eligible_identities',[])}),
                  channel_outcome_counts=channel_counts,
                  coverage_snapshot=snapshot,
                  due_plan_count=decisions['due'], not_due_plan_count=decisions['not_due'],
                  blocked_plan_count=decisions['blocked'],
                  excluded_plan_count=decisions['excluded'],
                  awaiting_approval_plan_count=decisions['not_approved'],
                  no_free_channel_count=decisions['no_free_channel'],
                  collection_status=status,
                  collection_request_attempts_for_job=app.con.execute('SELECT count(*) FROM attempts WHERE run=?',(job,)).fetchone()[0],
                  request_count=app.con.execute('SELECT count(*) FROM attempts WHERE run=?',(job,)).fetchone()[0],
                  outcomes=rows)
    state(app,job,'ready_for_analysis')
    return result


def wake_reusable_checks(app):
    """Wake legacy source waits; the next pass publishes available coverage.

    Does not alter source health, cache, request reservations or model pauses.
    """
    with app.con:
        app.con.execute("UPDATE collection_jobs SET next_at=? WHERE state='waiting_for_allowed_requests' AND next_at>?",
                        (app.now(),app.now()))


def describe(app,job):
    row=app.con.execute('SELECT state,next_at,outcomes FROM collection_jobs WHERE id=?',(job,)).fetchone()
    outcomes=json.loads(row[2])
    return {'reason':row[0],'next_at':row[1], 'sources':[
        {'source':source,'state':status.get('state'),'error_code':status.get('error_code'),
         'reason':status.get('deferral_reason') or status.get('error_code') or status.get('state')}
        for source,status in outcomes.items() if status.get('state') not in ('fetched','cached','unchanged')]}
