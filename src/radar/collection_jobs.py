"""Durable fixed-window newspaper collection. No network or model tools here."""
import json

from radar.channels import publication_channel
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


def create(app, job, radar, period, language, *, chat=None):
    app.select_channels(radar)
    manifest = {i:p['fingerprint'] for i,p in app.plans.items()
                if i in app.approved() and app.gate(i) is None and publication_channel(radar,p)}
    with app.con:
        app.con.execute('INSERT INTO collection_jobs VALUES (?,?,?,?,?,?,?,?,?,?)',
                        (job,radar,period,language,app.now(),'collecting',json.dumps(manifest), '{}',None,None))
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
    app.select_channels(radar)
    # Approval edits never silently switch a pending job to a different endpoint.
    valid={i for i,fp in manifest.items() if i in app.plans and app.plans[i]['fingerprint']==fp and app.gate(i) is None}
    if valid != set(manifest):
        state(app,job,'incomplete');return None
    pending=[i for i in manifest if outcomes.get(i,{}).get('state') not in ('fetched','cached','unchanged')]
    app.run_id=job  # One durable request allowance; resumption never resets it.
    result=app.collect_for_digest(radar,period,on_progress=progress,sources=pending,window_end=end)
    for outcome in result['outcomes']:
        eligible_by_channel = outcome.get('eligible_identities_by_channel', {})
        for source in outcome['channels']:
            channel_outcome = dict(outcome)
            if source in eligible_by_channel:
                channel_outcome['eligible_identities'] = eligible_by_channel[source]
            outcomes[source] = channel_outcome
    with app.con:
        app.con.execute('UPDATE collection_jobs SET outcomes=? WHERE id=?',(json.dumps(outcomes),job))
    # A source restriction limits collection, not publication of available news.
    # Keep every outcome so the issue accurately reports missing coverage.
    rows=list({row['endpoint']:row for row in outcomes.values()}.values())
    parsed=[row for row in rows if row['state'] in ('fetched','cached','unchanged')]
    counts=endpoint_counts(rows)
    channel_counts=channel_outcome_counts(manifest,outcomes)
    result.update(approved_relevant_channels=len(manifest),
                  current_channels=channel_counts['fetched_with_relevant_material']+channel_counts['cache_reused_with_relevant_material']+channel_counts['no_relevant_publication'],
                  deferred_channels=channel_counts['deferred'],
                  unavailable_channels=channel_counts['failed'],
                  cooldown_channels=sum(row['state']=='cooldown' for row in rows),
                  updated_channels=channel_counts['fetched_with_relevant_material'],
                  no_new_publications=channel_counts['no_relevant_publication'],
                  eligible_materials=len({i for row in parsed for i in row.get('eligible_identities',[])}),
                  channel_outcome_counts=channel_counts,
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
