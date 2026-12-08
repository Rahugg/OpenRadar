"""Read-only per-person coverage and exact-set, explicit channel approval."""
import hashlib
import json

from radar.channels import policy_state, registry_fingerprints, editorial_channel, publication_channel


def review(app, radar, *, authors_only=True):
    app.select_channels(radar)
    channels = [p for _, p in sorted(app.plans.items()) if (p['author_record_ids'] or not authors_only) and not policy_state(p) and publication_channel(radar,p) and not p.get('article_paths')]
    payload = [radar, [(p['id'], p['fingerprint']) for p in channels]]
    if not authors_only:
        payload.insert(0,'free_sources')
    fingerprint = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:32]
    return {'radar': radar, 'fingerprint': fingerprint, 'channels': channels,
            'scope': ('Original author feeds only; no direct X timelines. GitHub activity is excluded from the AI Engineering newspaper. Coverage is partial. Existing shared budgets and cooldowns apply.' if authors_only else
                      'Reviewed public publication channels without credentials or payment. AI Engineering excludes GitHub activity and releases. Pending/restricted channels excluded. Existing budgets, health and cooldowns remain unchanged.')}


def approve(app, radar, fingerprint, *, authors_only=True, skip_ids=()):
    current = review(app, radar, authors_only=authors_only)
    if not current['channels'] or fingerprint != current['fingerprint']:
        raise ValueError('author channels changed; reopen review before confirming')
    count = 0
    with app.con:
        for plan in current['channels']:
            if plan['id'] in skip_ids:
                continue
            excluded = app.con.execute(
                'SELECT 1 FROM channel_exclusions WHERE radar=? AND source=?',
                (radar, plan['id']),
            ).fetchone()
            if excluded:
                continue
            # Group approval never resets service blocks, source health, cache,
            # cooldowns or budgets, even when an endpoint needs manual recovery.
            count += app.con.execute('INSERT OR IGNORE INTO channel_approvals VALUES (?,?,?,?)',
                                     (radar, plan['id'], plan['fingerprint'], plan['endpoint'])).rowcount
            app.con.execute('DELETE FROM preset_channel_grants WHERE radar=? AND source=?',
                            (radar, plan['id']))
    return count


def preset_review(app, radar):
    app.select_channels(radar)
    saved = app.con.execute('SELECT bundle FROM radars WHERE id=?', (radar,)).fetchone()
    if not saved:
        raise ValueError('unknown radar')
    bundle = json.loads(saved[0])
    records = registry_fingerprints(bundle)
    publications = [p for p in app.plans.values() if editorial_channel(radar, p)]
    eligible = [plan for plan in publications if publication_channel(radar, plan) and not plan.get('article_paths')]
    blocked = {}
    for plan in publications:
        reason = policy_state(plan) or ('qualification_required' if not publication_channel(radar, plan) else
                   'article_scope_requires_individual_review' if plan.get('article_paths') else None)
        if reason:
            blocked[reason] = blocked.get(reason, 0) + 1
    fingerprint = hashlib.sha256(json.dumps(
        [radar, records, sorted((plan['id'], plan['fingerprint']) for plan in app.plans.values())],
        sort_keys=True,
    ).encode()).hexdigest()[:32]
    return {
        'radar': radar,
        'fingerprint': fingerprint,
        'records': records,
        'registry_counts': {kind: len(bundle[kind]['entries'])
                            for kind in ('people', 'sources', 'projects', 'discovery')},
        'channel_count': sum(publication_channel(radar, p) for p in publications),
        'candidate_channel_count': sum(not publication_channel(radar, p) for p in publications),
        'eligible_channels': eligible,
        'blocked_channels': blocked,
    }


def coverage(app, radar):
    plans, states = app.channel_snapshot(radar)
    saved = app.con.execute('SELECT bundle FROM radars WHERE id=?', (radar,)).fetchone()
    bundle = json.loads(saved[0])
    people = []
    for person in bundle['people']['entries']:
        key = 'people:' + person['id']
        related = [p for p in plans if key in p['author_record_ids']]
        eligible = [p for p in related if not policy_state(p) and publication_channel(radar, p)]
        approved = [p for p in eligible if states[p['id']]['approval_state'] == 'approved']
        # An observed endpoint is separate from available, approved or cached.
        observed = [p for p in approved if states[p['id']]['last_successful_collection_at']]
        reason = ('No reviewed usable author channel. Profile/project references do not supply publications.' if not eligible
                  else 'Review and confirm author channels to enable collection.' if not approved
                  else 'Publications partially covered; see channel status and dates below.')
        people.append({'id': person['id'], 'name': person['name'], 'eligible_channels': [p['id'] for p in eligible],
                       'activity_only_channels': [p['id'] for p in related if p['adapter_id'] == 'github_activity'],
                       'approved_channels': [p['id'] for p in approved], 'observed_channels': [p['id'] for p in observed],
                       'reason': reason, 'channels': [{
                           'id': p['id'], 'endpoint': p['endpoint'], 'scope': ('Public GitHub technical activity; not all authored posts'
                           if p['adapter_id'] == 'github_activity' else 'Reviewed author feed'), **states[p['id']]} for p in related]})
    return {'radar': radar, 'total': len(people), 'eligible_people': sum(bool(p['eligible_channels']) for p in people),
            'approved_people': sum(bool(p['approved_channels']) for p in people),
            'observed_people': sum(bool(p['observed_channels']) for p in people), 'people': people}


def preset_coverage(app, radar):
    app.select_channels(radar)
    saved = app.con.execute('SELECT bundle FROM radars WHERE id=?', (radar,)).fetchone()
    if not saved:
        raise ValueError('unknown radar')
    bundle = json.loads(saved[0])
    states = app.channel_snapshot(radar)[1]
    publications = {ident: p for ident, p in app.plans.items() if editorial_channel(radar, p)}
    registries = {}
    for kind in ('people', 'sources', 'projects', 'discovery'):
        entries = bundle[kind]['entries']
        if kind == 'discovery':
            resolved = len(entries)
            unresolved = 0
        else:
            resolved = sum(any(
                kind + ':' + entry['id'] in plan['record_ids']
                for plan in app.plans.values()
            ) for entry in entries)
            unresolved = len(entries) - resolved
        registries[kind] = {
            'total': len(entries),
            'resolved': resolved,
            'discovery_only': sum(entry.get('kind') in ('directory', 'github_profile', 'search')
                                  for entry in entries),
            'invalid_or_unresolved': unresolved,
        }
    return {
        'radar': radar,
        'registries': registries,
        'registered_collection_channels': sum(publication_channel(radar, p) for p in publications.values()),
        'candidate_publication_channels': sum(not publication_channel(radar, p) for p in publications.values()),
        'validated_channels': sum(publication_channel(radar, plan) for plan in publications.values()),
        'policy_eligible_channels': sum(not policy_state(plan) for plan in publications.values()),
        'approved_channels': sum(states[source]['approval_state'] == 'approved'
                                 and publication_channel(radar, publications[source]) for source in publications),
        'eligible_channels': sum(publication_channel(radar, plan) for plan in publications.values()),
        'unsupported_or_disabled_channels': sum(not publication_channel(radar, plan)
                                                for plan in publications.values()),
    }


def approve_preset(app, radar, fingerprint=None):
    current = preset_review(app, radar)
    if fingerprint is not None and fingerprint != current['fingerprint']:
        raise ValueError('preset sources changed; reopen preset approval review')
    count = 0
    with app.con:
        app.con.execute(
            'INSERT OR REPLACE INTO preset_scope_approvals VALUES (?,?,?)',
            (radar, json.dumps(current['records'], sort_keys=True), app.now()),
        )
        excluded = {row[0] for row in app.con.execute(
            'SELECT source FROM channel_exclusions WHERE radar=?', (radar,)
        )}
        for plan in current['eligible_channels']:
            if plan['id'] in excluded:
                continue
            inserted = app.con.execute(
                'INSERT OR IGNORE INTO channel_approvals VALUES (?,?,?,?)',
                (radar, plan['id'], plan['fingerprint'], plan['endpoint']),
            ).rowcount
            count += inserted
            if inserted:
                app.con.execute('INSERT OR IGNORE INTO preset_channel_grants VALUES (?,?)',
                                (radar, plan['id']))
    return count
