"""Fresh completed-check receipts; never retain prohibited raw response bodies."""
import json
from datetime import datetime

from radar.channels import OK


def initialize(con):
    with con:
        con.execute('CREATE TABLE IF NOT EXISTS source_checks ('
                    'radar TEXT, source TEXT, fingerprint TEXT NOT NULL, checked_at REAL NOT NULL, '
                    'valid_until REAL NOT NULL, outcome TEXT NOT NULL, PRIMARY KEY(radar,source))')


def _fresh_check(app, source):
    plan=app.plans[source]
    if app.gate(source) is not None:
        return None
    cache=app.con.execute('SELECT body,fresh_until FROM fetch_cache WHERE url=?',(plan['endpoint'],)).fetchone()
    # Ordinary reusable raw bodies still go through their normal parser.
    if not cache or cache[0] is not None or cache[1]<=app.now():
        return None
    binding=app.con.execute('SELECT 1 FROM channel_cache_urls WHERE fingerprint=? AND url=?',
                            (plan['fingerprint'],plan['endpoint'])).fetchone()
    health=app.con.execute('SELECT state,checked_at FROM source_health WHERE url=?',(plan['endpoint'],)).fetchone()
    rotation=app.con.execute('SELECT last_success FROM rotation WHERE endpoint=?',(plan['endpoint'],)).fetchone()
    block=app.con.execute('SELECT 1 FROM service_blocks WHERE service=?',(plan['service'],)).fetchone()
    if (not binding or not health or health[0] not in OK or not rotation or rotation[0] is None
            or not health[1]<=rotation[0]<=app.now() or block):
        return None
    until=cache[1]
    if plan['adapter_id']=='hn':
        # Conservative bound across known HN detail caches; never extend a
        # completed scan beyond a constituent cached detail's freshness.
        detail=app.con.execute("SELECT min(fresh_until) FROM fetch_cache WHERE url LIKE 'https://hacker-news.firebaseio.com/v0/item/%' AND fresh_until>?",
                               (rotation[0],)).fetchone()[0]
        if detail is not None:until=min(until,detail)
        failure=app.con.execute("SELECT 1 FROM source_health WHERE url LIKE 'https://hacker-news.firebaseio.com/v0/item/%' AND checked_at>? AND state NOT IN ('fetched','cached','unchanged') LIMIT 1",
                                (rotation[0],)).fetchone()
        if failure:return None
    return (rotation[0],until) if until>app.now() else None


def record(app, outcomes, *, transactional=True):
    from contextlib import nullcontext
    with app.con if transactional else nullcontext():
        for row in outcomes:
            if row.get('state') not in OK or not row.get('attempts'):
                continue
            for source in row.get('channels',[]):
                fresh=_fresh_check(app,source)
                if fresh is None:continue
                app.con.execute('INSERT OR REPLACE INTO source_checks VALUES (?,?,?,?,?,?)',
                    (app.scope,source,app.plans[source]['fingerprint'],*fresh,json.dumps(row)))


def reusable(app, source):
    fresh=_fresh_check(app,source)
    if fresh is None:return None
    checked,until=fresh;plan=app.plans[source]
    has_receipts=app.con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='source_checks'").fetchone()
    receipt=(app.con.execute('SELECT checked_at,valid_until,outcome FROM source_checks WHERE radar=? AND source=? AND fingerprint=?',
                           (app.scope,source,plan['fingerprint'])).fetchone() if has_receipts else None)
    outcome=None
    if receipt and receipt[0]>=checked and receipt[1]>app.now():
        outcome=json.loads(receipt[2]);until=min(until,receipt[1])
    if outcome is None:
        # Safe upgrade path: a committed historical report proves normalized
        # observations were committed after the complete successful check.
        rows=app.con.execute('SELECT r.created_at,rr.coverage FROM report_runs rr JOIN reports r ON r.id=rr.report '
                            'WHERE rr.radar=? ORDER BY rr.report DESC LIMIT 20',(app.scope,))
        for created,raw in rows:
            try:
                stamp=datetime.fromisoformat(created).timestamp()
                if not checked<=stamp<=app.now():continue
                previous=json.loads(raw)
                if not isinstance(previous,list):continue
                outcome=next((r for r in previous if source in r.get('channels',[]) and r.get('endpoint')==plan['endpoint']
                              and r.get('state') in OK and r.get('parsed') and all(s in OK for s in r.get('detail_states',[]))),None)
                if outcome is not None:break
            except (ValueError,TypeError):continue
    if outcome is None:return None
    return {**outcome,'source':source,'channels':[source],'state':'cached','attempts':0,
            'scheduled':True,'parsed':True,'cache_kind':'normalized_observations',
            'checked_at':checked,'valid_until':until}
