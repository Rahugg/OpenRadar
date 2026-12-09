"""Private daily/weekly articles over bounded, radar-scoped saved observations."""
import hashlib
import json
import math
import re
import time
import uuid
from collections import defaultdict
from dataclasses import asdict, replace
from datetime import datetime, timezone
from html import escape
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from radar.channels import editorial_channel, publication_channel, EDITORIAL_POLICY_VERSION, policy_state
from radar.core import Item, excerpt, ranked_items, markdown
from radar.inference import summarize_with_evidence
from radar.preferences import label
from radar.editorial import relevance_terms, relevant_publication, substantive_tool_update, category_priority, category, CATEGORIES, VERSION
from radar.editorial import CATEGORY_LABELS, LEGACY_CATEGORY_MAP, category_label

_BOT_AUTHOR = re.compile(r'(?:\bbot\b|\[bot\]$|dependabot|github-actions)', re.IGNORECASE)
_VERSION_ONLY = re.compile(
    r'^\s*(?:release\s+)?v?\d+\.\d+(?:\.\d+)?(?:[-+][0-9a-z.-]+)?'
    r'(?:\s+release)?\s*$',
    re.IGNORECASE,
)


def initialize(con):
    with con:
        con.execute('CREATE TABLE IF NOT EXISTS digest_articles (report INTEGER PRIMARY KEY REFERENCES reports(id), radar TEXT NOT NULL, period TEXT NOT NULL, language TEXT NOT NULL, cache_key TEXT NOT NULL UNIQUE, article TEXT NOT NULL)')
        con.execute('CREATE TABLE IF NOT EXISTS digest_article_jobs (job TEXT PRIMARY KEY, report INTEGER NOT NULL REFERENCES digest_articles(report))')
        con.execute('CREATE TABLE IF NOT EXISTS digest_delivery_outbox (job TEXT PRIMARY KEY, report INTEGER NOT NULL REFERENCES digest_articles(report), chat TEXT, status TEXT NOT NULL)')
        con.execute('CREATE TABLE IF NOT EXISTS article_delivery (report INTEGER, chat TEXT, part INTEGER, status TEXT NOT NULL, method TEXT NOT NULL, message_id INTEGER, PRIMARY KEY(report,chat,part))')
        # Old reports used one `preliminary` flag for collection and editorial gaps.
        # Backfill conservatively; preserve the old fields for API compatibility.
        rows = con.execute('SELECT report,article FROM digest_articles').fetchall()
        for report, raw in rows:
            article = json.loads(raw)
            if all(key in article for key in ('collection_status','editorial_status','delivery_status')):
                continue
            coverage = article.get('coverage') or {}
            analysis = article.get('analysis') or {}
            if coverage.get('freshness_checked') is False or coverage.get('current_channels') is None:
                collection_status = 'not_run'
            else:
                current = coverage.get('current_channels')
                requested = coverage.get('approved_relevant_channels')
                collection_gaps = bool(coverage.get('failed') or coverage.get('deferred') or
                                       coverage.get('unavailable_channels') or coverage.get('deferred_channels'))
                collection_evidence_complete = (type(current) is int and type(requested) is int and
                                                current >= requested and not collection_gaps and
                                                not article.get('input_truncated'))
                # `preliminary` mixed collection and editorial gaps. Only call
                # collection complete when saved counts prove it independently.
                if collection_evidence_complete:
                    collection_status = 'complete'
                elif coverage.get('preliminary') or current is None or requested is None:
                    collection_status = 'partial'
                else:
                    collection_status = 'partial'
            if analysis.get('complete_corpus_processed') is True and not analysis.get('omissions'):
                editorial_status = 'complete'
            elif coverage.get('editorial_incomplete') or analysis.get('omissions'):
                editorial_status = 'partial'
            elif article.get('mode') == 'extractive' or not analysis.get('analysis_job_id'):
                editorial_status = 'not_run'
            else:
                editorial_status = 'partial'
            outbox = con.execute('SELECT status FROM digest_delivery_outbox WHERE report=? ORDER BY rowid DESC LIMIT 1',
                                 (report,)).fetchone()
            delivery_status = _delivery_status(outbox[0] if outbox else 'unsent')
            article.update(collection_status=collection_status, editorial_status=editorial_status,
                           delivery_status=delivery_status)
            con.execute('UPDATE digest_articles SET article=? WHERE report=?',
                        (json.dumps(article,ensure_ascii=False),report))


def _collection_status(collection):
    if collection is None:
        return 'not_run'
    rows = collection.get('outcomes') or []
    if (collection.get('linked_publications',{}).get('pending') or
            collection.get('linked_publications',{}).get('truncated') or
            any(row.get('feed_truncated') or row.get('invalid_entries') for row in rows)):
        return 'partial'
    outcomes = collection.get('channel_outcome_counts') or {}
    requested = outcomes.get('requested')
    if type(requested) is int:
        checked = sum(outcomes.get(key,0) for key in (
            'fetched_with_relevant_material','cache_reused_with_relevant_material',
            'no_relevant_publication'))
        return 'complete' if checked == requested else 'partial'
    good_states = {'fetched','cached','unchanged'}
    if rows:
        good = all(row.get('state') in good_states and not row.get('invalid_entries') for row in rows)
        requested = collection.get('approved_relevant_channels')
        all_returned = requested is None or len(rows) == requested
        return 'complete' if good and all_returned and not collection.get('deferred_channels') and not collection.get('unavailable_channels') else 'partial'
    approved = collection.get('approved_relevant_channels',0)
    return 'complete' if approved == 0 and not collection.get('deferred_channels') and not collection.get('unavailable_channels') else 'partial'


def _editorial_status(hierarchy):
    if hierarchy is None:
        return 'not_run'
    omissions = hierarchy.get('omissions') or []
    if hierarchy.get('complete') and not omissions:
        return 'complete'
    if hierarchy.get('sections') or omissions:
        return 'partial'
    return 'failed'


def _delivery_status(status):
    return {'confirmed':'confirmed','unknown':'unknown','pending':'unknown',
            'failed':'failed','rejected':'failed','cancelled':'not_attempted',
            'unsent':'not_attempted'}.get(status,'not_attempted')


def article_is_partial(article):
    if 'collection_status' in article or 'editorial_status' in article:
        coverage=article.get('coverage') or {}
        return (article.get('collection_status') in ('partial','not_run') or
                article.get('editorial_status') in ('partial','failed') or
                bool(coverage.get('preliminary') or coverage.get('editorial_incomplete')))
    coverage=article.get('coverage') or {}
    return bool(coverage.get('preliminary') or coverage.get('editorial_incomplete'))


def _saved_items(app, radar, hours, *, window_end=None):
    app.select_channels(radar)
    selected = [ident for ident in app.approved() if app.gate(ident) is None and publication_channel(radar,app.plans[ident])]
    if not selected:
        return [], False
    stop = app.now() if window_end is None else window_end
    start = datetime.fromtimestamp(stop-hours*3600, timezone.utc).isoformat()
    end = datetime.fromtimestamp(stop, timezone.utc).isoformat()
    marks = ','.join('?' for _ in selected)
    records = app.con.execute('SELECT DISTINCT i.url,i.version,o.source,o.title,o.author,o.published_at,o.submitted_at,o.description,o.external_id '
        'FROM observations o JOIN items i ON i.identity=o.identity JOIN observation_channels c '
        'ON c.identity=o.identity AND c.source=o.source AND c.external_id=o.external_id '
        f'WHERE c.channel IN ({marks}) AND COALESCE(o.published_at,o.submitted_at)>=? '
        'AND COALESCE(o.published_at,o.submitted_at)<=? ORDER BY COALESCE(o.published_at,o.submitted_at) DESC LIMIT 2001',
        (*selected,start,end)).fetchall()
    items = [Item(row[2],row[0],row[3],row[5],row[6],row[4],row[1],row[7],row[8]) for row in records[:2000]]
    selected_set=set(selected)
    items=[replace(item,channel_provenance=tuple((channel,record,bool(author)) for channel,record,author in
        app.con.execute('SELECT channel,record_id,author_channel FROM observation_channels WHERE identity=? AND source=? AND external_id=? ORDER BY channel,record_id',
                        (item.identity,item.source,item.external_id)) if channel in selected_set)) for item in items]
    return items, len(records)>2000


def _group_key(item, weekly):
    parts = urlsplit(item.url)
    path = parts.path.strip('/').split('/')
    if weekly and parts.hostname == 'github.com' and len(path)>=2:
        return 'https://github.com/'+'/'.join(path[:2]).lower()
    return item.url


def _topic_tokens(title):
    stop = {'about', 'after', 'agent', 'agents', 'coding', 'development',
            'engineering', 'from', 'into', 'model', 'models', 'software',
            'that', 'their', 'this', 'tool', 'tools', 'using', 'with'}
    return {word for word in re.findall(r'[a-z0-9]{4,}', title.lower()) if word not in stop}


def _related_group(groups, item):
    tokens = _topic_tokens(item.title)
    if len(tokens) < 2:
        return None
    for key, group in groups.items():
        existing = _topic_tokens(group[0].title)
        overlap = tokens & existing
        if len(overlap) >= 2 and len(overlap) / len(tokens | existing) >= 0.5:
            return key
    return None


def _editorial_noise(item, release_records):
    if item.source in release_records:
        return 'release_feed'
    if _BOT_AUTHOR.search(item.author):
        return 'automated_author'
    title = ' '.join(item.title.split())
    if _VERSION_ONLY.fullmatch(title):
        return 'version_only'
    description = item.description.strip()
    promotion = re.search(r'\b(?:funding round|raises funding|series [a-f] funding|is joining|we are hiring|strategic partnership)\b',
                          title+' '+description,re.I)
    technical = re.search(r'\b(?:experiment\w*|benchmark\w*|measur\w*|implementation|algorithm\w*|protocol\w*|vulnerabil\w*|cryptograph\w*|prompt injection)\b',
                          description,re.I)
    if promotion and not technical:
        return 'nontechnical_promotion'
    # Purpose, not transport: personal feeds can carry routine release notices.
    lead = description.lower()
    version_title = re.fullmatch(r'[\w .+/-]{1,70} v?\d+\.\d+(?:\.\d+)?(?:[ab]\d+|[-+][\w.-]+)?[.!]?', title, re.IGNORECASE)
    substantive = substantive_tool_update(item)
    if not substantive and re.match(r'^(?:release|changelog|release notes)\s*:',lead):
        return 'routine_release'
    if not substantive and version_title and (re.search(r'\b(?:release|released|alpha|beta|is out|now available|changelog)\b',lead[:350])):
        return 'routine_release'
    if not description:
        return 'no_source_text'
    if title.startswith('[GitHub activity]') and (
        'pushed code' in title or 'published release' in title
        or description.startswith('GitHub activity metadata only.')
    ):
        return 'activity_only'
    parts = urlsplit(item.url)
    path = parts.path.strip('/').split('/')
    if parts.hostname == 'github.com' and len(path) >= 4 and path[2] == 'releases' and path[3] == 'tag':
        return 'routine_release'
    if title.lower().startswith('changelog') and len(item.description.strip()) < 160:
        return 'routine_changelog'
    return None


def _select_inputs(app, radar, period, window_end, config, on_progress):
    hours = 168 if period == 'weekly' else 24
    if on_progress: on_progress('filtering')
    items, truncated = _saved_items(app,radar,hours,window_end=window_end)
    relevant = []
    exclusions = []

    def exclude(item, reason):
        exclusions.append({'identity':item.identity,'url':item.url,'title':item.title,
                           'source':item.source,'external_id':item.external_id,'status':'excluded',
                           'reason':reason})

    release_records = {
        record
        for plan in app.plans.values()
        if radar == 'ai-engineering' and plan['adapter_id'] == 'releases'
        for record in plan['record_ids']
    }
    editorial_noise = 0
    terms=relevance_terms(radar,config)
    for item in items:
        reason=_editorial_noise(item,release_records) if radar == 'ai-engineering' else None
        if reason:
            editorial_noise += 1
            exclude(item, reason)
            continue
        text = (item.title+' '+item.description).lower()
        if any(term.lower() in text for term in config['exclude']):
            exclude(item, 'radar_excluded_term')
            continue
        if not relevant_publication(radar, config, item):
            exclude(item, 'out_of_scope')
            continue
        relevant.append(item)
    if on_progress: on_progress('analyzing')
    if on_progress: on_progress('grouping')
    groups = defaultdict(list)
    ordered = ranked_items(relevant,terms,limit=2000)
    if radar == 'ai-engineering':
        ordered.sort(key=lambda item: category_priority(category([item])))
    for item in ordered:
        key = _group_key(item,period=='weekly')
        if key == item.url:
            key = _related_group(groups,item) or key
        # Repeated observations of the same URL/version are one work.
        if item.identity not in {i.identity for i in groups[key]}:
            groups[key].append(item)
    chosen = list(groups.values())
    selected = [i for group in chosen for i in group]
    retained = {(i.identity,i.source,i.external_id) for i in selected}
    for item in relevant:
        if (item.identity,item.source,item.external_id) not in retained:
            exclude(item,'duplicate_observation')
    diagnostics = {'truncated':truncated,'editorial_noise':editorial_noise,'exclusions':exclusions,
                   'outside_selection':max(0,len({i.identity for i in relevant})-len(selected))}
    return selected, chosen, diagnostics



def _coverage_counts(app, radar, collection, *, eligible_materials=None):
    plans, states = app.channel_snapshot(radar)
    preset = app.preset_coverage(radar)
    preset_records = {kind: row['total'] for kind, row in preset['registries'].items()}
    publication_ids = {p['id'] for p in plans if publication_channel(radar, p)}
    candidate_count = sum(editorial_channel(radar, p) and not publication_channel(radar, p) for p in plans)
    states = {ident: state for ident, state in states.items() if ident in publication_ids}
    deferred = {
        ident for ident, state in states.items()
        if state['state'] in ('deferred_budget','deferred_ttl','cooldown') or state.get('next_fetch_wait_reason')
    }
    from radar.scheduler import collection_readiness
    deferred.update(
        row['source'] for row in collection_readiness(app)['blocked']
        if row['source'] in publication_ids and (row.get('next_fetch_wait_reason') or row.get('next_eligible_fetch_at'))
    )
    counts = {'registered':len(states), 'publication_candidates':candidate_count,
              'preset_records':preset_records,'preset_record_total':sum(preset_records.values()),
              'approved':len(set(app.approved()) & publication_ids),'not_approved':sum(s['approval_state']!='approved' for s in states.values()),
              'failed':sum(s['state'] in ('failed','failed_parse','restricted','stale','rate_limited') or bool(s['error_code']) for s in states.values()),
              'deferred':len(deferred),
              'cached':sum(s['state']=='cached' for s in states.values()),
              'collection_request_attempts_for_job':(collection or {}).get('collection_request_attempts_for_job',
                  (collection or {}).get('request_count',0))}
    if collection is None:
        counts.update(eligible_materials=eligible_materials, current_channels=None,
                      updated_channels=None, no_new_publications=None,
                      cooldown_channels=None, editorially_excluded_channels=None,
                      freshness_checked=False)
    if collection:
        counts.update({key: collection[key] for key in (
            'approved_relevant_channels','current_channels','updated_channels',
            'no_new_publications','eligible_materials','unavailable_channels','cooldown_channels',
            'deferred_channels','editorially_excluded_channels','channel_outcome_counts',
            'coverage_snapshot','due_plan_count','not_due_plan_count','blocked_plan_count',
            'excluded_plan_count','awaiting_approval_plan_count','no_free_channel_count',
            'collection_status',
        )})
        counts['deferred'] = collection['deferred_channels']
        counts['failed'] = collection['unavailable_channels']
        if collection.get('channel_outcome_counts'):
            counts['cached'] = collection['channel_outcome_counts']['cache_reused_with_relevant_material']
    excluded_ids={row[0] for row in app.con.execute('SELECT source FROM channel_exclusions WHERE radar=?',(radar,))}
    eligible_publications={ident:p for ident,p in app.plans.items() if publication_channel(radar,p) and not policy_state(p) and ident not in excluded_ids}
    approved_ids=set(app.approved())
    counts['awaiting_publication_approval']=sum(ident not in approved_ids for ident in eligible_publications)
    active_endpoints={p['endpoint'] for ident,p in eligible_publications.items() if ident in approved_ids}
    if not (collection and collection.get('coverage_snapshot')):
        counts['approved_relevant_channels']=max(counts.get('approved_relevant_channels',0),len(active_endpoints))
    return counts


def _unavailable_channel_note(collection, language):
    if not collection:
        return ''
    names=[]
    for row in collection.get('outcomes',[]):
        if row.get('state') in ('fetched','cached','unchanged'):
            continue
        for name in row.get('channels') or [row.get('source','unknown')]:
            names.append(str(name)+' ['+str(row.get('error_code') or row.get('state'))+']')
    if not names:
        return ''
    shown=', '.join(names[:8])
    if len(names)>8:
        shown+=label(language,f' и ещё {len(names)-8}',f' and {len(names)-8} more')
    return label(language,' Недоступны в этой проверке (смотрите код ошибки; временный сбой сам по себе не удаляет источник): '+shown+'.',
                 ' Unavailable in this check (review the error code; a temporary failure alone does not remove a source): '+shown+'.')


def begin_analysis(app, job_id, radar, period, *, language, collection=None, window_end=None,
                   deadline=None, on_progress=None, editorial_overrides=None):
    """Resolve a frozen local edition before selecting new input or opening Ollama."""
    from radar import editions
    from radar.newspaper import EditorialFailure

    frozen = editions.lookup(app.con, job_id)
    settings = app.ai_settings(radar)
    local = radar == 'ai-engineering' and settings['mode'] == 'local' and settings['activated']
    if frozen:
        if (radar, period, language) != (frozen['radar'], frozen['period'], frozen['language']):
            raise EditorialFailure('edition_request_mismatch', 'preparation')
        if window_end is not None and window_end != frozen['window_end']:
            raise EditorialFailure('edition_request_mismatch', 'preparation')
        context = frozen.get('context') or {}
        if not local or context.get('config') != app.config(radar) or context.get('model') != settings['model']:
            raise EditorialFailure('edition_settings_changed', 'preparation')
        if frozen['profile'] != editions.PROFILE:
            raise EditorialFailure('edition_model_profile_mismatch', 'preparation')
        units, _ = editions._plan(frozen['items'], frozen.get('event_candidates'))
        story_ids = {unit.story_id for unit in units}
        stored_overrides = editions.validate_editorial_overrides(
            context.get('editorial_overrides', {}), story_ids)
        if (editorial_overrides is not None and
                editions.validate_editorial_overrides(editorial_overrides, story_ids) != stored_overrides):
            raise EditorialFailure('editorial_override_changed', 'preparation')
        app.select_channels(radar)
        for channel, fingerprint in (frozen['approvals'] or {}).items():
            if (channel not in app.plans or app.plans[channel]['fingerprint'] != fingerprint or
                    app.gate(channel) is not None):
                raise EditorialFailure('edition_approval_changed', 'preparation')
        return frozen
    if not local:
        if editions.validate_editorial_overrides(editorial_overrides, set()):
            raise EditorialFailure('editorial_override_requires_local_analysis', 'preparation')
        return None
    config = app.config(radar)
    window_end = app.now() if window_end is None else window_end
    selected, _, selection = _select_inputs(app,radar,period,window_end,config,on_progress)
    approvals = {channel:app.plans[channel]['fingerprint'] for channel in app.approved()
                 if app.gate(channel) is None and publication_channel(radar,app.plans[channel])}
    context = {'config':config,'model':settings['model'],'selection':selection,
               'counts':_coverage_counts(app,radar,collection,eligible_materials=len(selected))}
    return editions.freeze(app.con,job_id,radar=radar,period=period,language=language,items=selected,
                           collection=collection,window_end=window_end,approvals=approvals,context=context,
                           deadline=deadline,now=app.now,editorial_overrides=editorial_overrides)


def _edition_key(job, frozen, hierarchy):
    identity=[frozen['radar'],frozen['period'],frozen['language'],job,frozen['window_end'],
              hierarchy['corpus_hash'],hierarchy['profile'],hierarchy['model']]
    return hashlib.sha256(json.dumps(identity,sort_keys=True).encode()).hexdigest()


def _local_excerpt_sections(items, units, language):
    """Build stable source-linked excerpts without model synthesis."""
    grouped = {}
    for unit in units:
        story = grouped.setdefault(unit.story_id, {
            'title': items[unit.fragments[0][0]].title[:200], 'paragraphs': [], 'sources': {},
            'story_id': unit.story_id, 'story_part_indices': [], 'source_relations': [],
            'category': None, 'claims': [], 'editorial_category': None,
            'independence': 'not_established',
        })
        if unit.part_index not in story['story_part_indices']:
            story['story_part_indices'].append(unit.part_index)
        relation_by_url = {row['url']: row for row in unit.source_relations}
        for index, _, _ in unit.fragments:
            item = items[index]
            text = excerpt(item.description)
            if text:
                paragraph = label(language, 'Выдержка из источника без AI-анализа: ',
                                  'Source excerpt without AI analysis: ') + text
                if paragraph not in story['paragraphs']:
                    story['paragraphs'].append(paragraph)
            relation = relation_by_url.get(item.url, {})
            if relation and relation not in story['source_relations']:
                story['source_relations'].append(relation)
            story['sources'].setdefault(item.url, {
                'url': item.url,
                'label': (item.author or urlsplit(item.url).hostname or item.url)[:120],
                'date': item.published_at or item.submitted_at,
                'material_id': relation.get('material_id'),
                'relation': relation.get('relation', 'unknown'),
                'common_origin': bool(relation.get('common_origin')),
                'references': relation.get('references', []),
            })
    sections = []
    for story in grouped.values():
        story['sources'] = list(story['sources'].values())
        story['story_part_indices'].sort()
        story['story_part_count'] = len(story['story_part_indices'])
        story['common_origin'] = any(source['common_origin'] for source in story['sources'])
        if story['common_origin']:
            story['independence'] = 'shared_text_not_independent_confirmation'
        if story['paragraphs']:
            sections.append(story)
    return sections


def _saved_job(app, job_id):
    if job_id is None:
        return None
    row = app.con.execute("SELECT a.report,a.article FROM digest_article_jobs j "
                          "JOIN digest_articles a ON a.report=j.report WHERE j.job=?", (job_id,)).fetchone()
    if row:
        return {'report_id':row[0],'article':json.loads(row[1]),'cached':True}
    return None


def prepare(app, radar, period='primary', *, language='ru', on_progress=None,
            collection=None, window_end=None, editorial_overrides=None, **options):
    from radar import editions
    from radar.inference import _call_provider, verify_local_ollama_model
    from radar.newspaper import EditorialFailure

    if period not in ('primary','weekly') or language not in ('ru','en'):
        raise ValueError('unsupported digest period or language')
    hours = 168 if period == 'weekly' else 24
    explicit_job = options.pop('analysis_job_id',None)
    analysis_job_id = explicit_job or str(uuid.uuid4())
    deadline = options.pop('analysis_deadline',None)
    budget = options.pop('analysis_budget',editions.PASS_CALLS)
    max_attempts = options.pop('analysis_max_attempts',editions.TOTAL_CALLS)
    finish_reason = options.pop('analysis_finish_reason',None)
    cancelled = options.pop('analysis_cancelled',None)
    on_preflight = options.pop('analysis_on_preflight',None)
    expected_model = options.pop('analysis_expected_model',None)
    delivery_job = options.pop('delivery_job_id',None)
    delivery_chat = options.pop('delivery_chat',None)
    saved_job = _saved_job(app, explicit_job)
    if saved_job:
        article = saved_job['article']
        if (radar,period,language) != (article['radar'],article['period'],article['language']):
            raise EditorialFailure('edition_request_mismatch','preparation')
        if editorial_overrides is not None:
            sections = article.get('sections', [])
            story_ids = {section.get('story_id') for section in sections if section.get('story_id')}
            requested = editions.validate_editorial_overrides(editorial_overrides, story_ids)
            applied = {section['story_id']: section['editorial_override'] for section in sections
                       if section.get('story_id') and section.get('editorial_override')}
            if requested != applied:
                raise EditorialFailure('editorial_override_changed', 'preparation')
        if article['analysis'].get('analysis_job_id') is None:
            if expected_model is not None:
                stored_model = article['analysis'].get('model')
                stored_digest = article['analysis'].get('model_digest')
                if not stored_model or not stored_digest or f'{stored_model}@{stored_digest}' != expected_model:
                    raise EditorialFailure('edition_model_profile_mismatch','preparation')
            return saved_job
    frozen = begin_analysis(app,analysis_job_id,radar,period,language=language,collection=collection,
                            window_end=window_end,deadline=deadline,on_progress=on_progress,
                            editorial_overrides=editorial_overrides)
    if frozen:
        editorial_overrides = (frozen.get('context') or {}).get('editorial_overrides', {})
    elif editorial_overrides is None:
        editorial_overrides = {}
    durable_local = frozen is not None
    if saved_job:
        analysis=saved_job['article']['analysis']
        stored_model=analysis['model']+'@'+analysis['model_digest']
        if (frozen is None or (stored_model,analysis['profile'],analysis['corpus_hash']) !=
                (frozen['model'],frozen['profile'],frozen['corpus_hash']) or
                (expected_model and stored_model != expected_model)):
            raise EditorialFailure('edition_model_profile_mismatch','preparation')
        return saved_job
    config = app.config(radar)
    settings = app.ai_settings(radar)
    if frozen:
        selected, collection, window_end = frozen['items'], frozen['collection'], frozen['window_end']
        config = frozen['context']['config']
        selection = frozen['context']['selection']
        counts = frozen['context']['counts']
        if not selected:
            raise EditorialFailure('model_no_eligible_materials', 'preparation')
    else:
        selected, chosen, selection = _select_inputs(app,radar,period,window_end,config,on_progress)
        counts = _coverage_counts(app,radar,collection,eligible_materials=len(selected))
    if on_progress: on_progress('summarizing')
    claims, modes, diagnostics = {}, [], []
    hierarchy = None
    model_digest = None
    local_excerpt_fallback = False
    excerpt_sections = []
    if frozen:
        remaining = frozen['deadline'] - app.now() - editions.FINALIZATION_SECONDS
        if frozen['finished_at'] is not None:
            finish_reason = finish_reason or 'finished'
        elif remaining <= 0:
            finish_reason = 'deadline'
        elif max_attempts == 0:
            finish_reason = finish_reason or 'attempt_limit'
        endpoint = options.get('ollama_endpoint','http://127.0.0.1:11435')
        model_identity = frozen['model']
        if not finish_reason:
            try:
                verified_model = verify_local_ollama_model(
                    endpoint,settings['model'],owned_no_cloud=options.get('owned_no_cloud',False),
                    allow_docker_host=options.get('allow_docker_host',False),transport=options.get('transport'),
                    timeout_seconds=min(remaining,10.0),cancelled=cancelled)
                model_identity = settings['model']+'@'+verified_model['digest']
            except (ValueError,OSError):
                if model_identity is None:
                    finish_reason = 'local_model_verification_failed'
                else:
                    finish_reason = 'deadline' if app.now()>=frozen['deadline']-editions.FINALIZATION_SECONDS else 'local_model_verification_failed'
        if expected_model and model_identity and model_identity != expected_model:
            raise EditorialFailure('edition_model_profile_mismatch','preparation')
        if on_preflight and not finish_reason:
            on_preflight(editions.preflight(app.con,analysis_job_id,model=model_identity,now=app.now,
                                            max_attempts=max_attempts))

        def generate(prompt,schema,timeout):
            metrics={}
            try:
                raw = _call_provider('local',settings['model'],prompt,ollama_endpoint=endpoint,transport=options.get('transport'),
                                     output_schema=schema,timeout_seconds=timeout,metrics_callback=metrics.update,cancelled=cancelled)
            except (ValueError,OSError) as exc:
                exc.edition_metrics = metrics
                raise
            return {'raw':raw,'metrics':metrics}

        try:
            hierarchy = editions.analyze(app.con,analysis_job_id,model=model_identity,language=language,period=period,
                                         run=generate,now=app.now,progress=on_progress,budget=budget,
                                         max_attempts=max_attempts,finish_reason=finish_reason,cancelled=cancelled,
                                         editorial_overrides=editorial_overrides)
        except editions.AnalysisPending as exc:
            exc.job_id = analysis_job_id
            raise
        if not hierarchy['sections']:
            if selected and hierarchy.get('omissions'):
                units, _ = editions._plan(frozen['items'], frozen.get('event_candidates'))
                excerpt_sections = _local_excerpt_sections(frozen['items'], units, language)
                local_excerpt_fallback = bool(excerpt_sections)
            if not local_excerpt_fallback:
                raise EditorialFailure('model_no_validated_stories','story')
        if hierarchy['model']:
            model_digest = hierarchy['model'].rsplit('@',1)[-1]
        modes = ['extractive' if local_excerpt_fallback else 'local']
        diagnostics = [{'profile':hierarchy['profile'],'processed_parts':hierarchy['processed_parts'],
                        'input_materials':len(selected),'model_calls_this_pass':hierarchy['model_calls_this_pass'],
                        'source_fragment_fallbacks':hierarchy['source_fragment_fallbacks'],
                        'validation':('not_run' if not hierarchy['attempts_total'] else 'failed')
                                     if local_excerpt_fallback else 'validated',
                        'fallback_reason':(hierarchy.get('terminal_reason') or
                                           next((row['reason'] for row in hierarchy['omissions']), 'local_model_unavailable'))
                                          if local_excerpt_fallback else None}]
        key = _edition_key(analysis_job_id,frozen,hierarchy)
    else:
        report_template = app.con.execute('SELECT bundle FROM radars WHERE id=?',(radar,)).fetchone()
        if report_template is None: raise ValueError('unknown radar')
        report_instructions = json.loads(report_template[0])['report_template']
        review = [(ident,p['fingerprint']) for ident,p in sorted(app.plans.items()) if ident in app.approved()]
        key_data = [EDITORIAL_POLICY_VERSION,VERSION,explicit_job,window_end,collection,report_instructions,
                    radar,period,language,int(app.now()//300),config,settings,review,[asdict(i) for i in selected]]
        key = hashlib.sha256(json.dumps(key_data,sort_keys=True).encode()).hexdigest()
    cached = app.con.execute('SELECT report,article FROM digest_articles WHERE cache_key=?',(key,)).fetchone()
    if cached:
        return {'report_id':cached[0], 'article':json.loads(cached[1]), 'cached':True}
    for offset in range(0,0 if hierarchy else len(selected),7):
        if on_progress: on_progress('summarizing')
        batch = selected[offset:offset+7]
        # Bounded evidence batches cover the selected corpus; existing provider
        # daily reservations remain atomic and failures are reported per batch.
        began = time.monotonic()
        summary = summarize_with_evidence(app.con,radar,batch,language=language,period=period,max_attempts=1,
                    day_utc=datetime.fromtimestamp(app.now(),timezone.utc).strftime('%Y-%m-%d'),
                    report_instructions=report_instructions,**options)
        diagnostics.append({'input_materials':len(batch),'mode':summary['mode'],
                            'duration_seconds':round(time.monotonic()-began,3),
                            'validation':'fallback' if summary.get('fallback_used') else 'validated' if summary['mode']!='none' else 'not_run',
                            'fallback_reason':'provider_or_validation_failure' if summary.get('fallback_used') else None})
        modes.append('extractive' if summary['mode']=='none' or summary.get('fallback_used') else summary['mode'])
        if summary['mode']!='none' and not summary.get('fallback_used'):
            for claim in summary['claims']:
                for url in claim.get('source_urls', [claim['url']]):
                    prefix = label(language,'Мнение автора: ','Author opinion: ') if claim.get('kind')=='opinion' else label(language,'Не подтверждено: ','Unverified: ') if claim.get('kind')=='unverified' else ''
                    claims.setdefault(url,[]).append(prefix+claim['text'])
    sections = excerpt_sections if local_excerpt_fallback else hierarchy['sections'] if hierarchy else []
    for group in ([] if hierarchy else chosen):
        paragraphs = []
        for item in group:
            text = ' '.join(claims.get(item.url,[])) or excerpt(item.description) or label(language,
                'Доступны только заголовок и метаданные. Подробности — в оригинальной публикации.',
                'Only the title and metadata are available. See the original publication for details.')
            if text not in paragraphs: paragraphs.append(text)
        links = {item.url: {'url':item.url,'label':(item.author or urlsplit(item.url).hostname)[:120],'date':item.published_at or item.submitted_at} for item in group}
        heading=group[0].title[:200]
        if language=='ru':
            candidates=[text for item in group for text in claims.get(item.url,[]) if re.search('[А-Яа-яЁё]',text)]
            if candidates:
                sentence=re.split(r'(?<=[.!?])\s+',candidates[0],maxsplit=1)[0]
                heading=sentence if len(sentence)<=200 else label(language,'Публикация: ','Publication: ')+(group[0].author or urlsplit(group[0].url).hostname)[:160]
        sections.append({'title':heading,'original_title':group[0].title[:200],'paragraphs':paragraphs,'sources':list(links.values()),
                         'related_materials':len(group),'category':category(group) if radar=='ai-engineering' else None})
    article = _build_article(
        radar,period,language,window_end,selected,sections,claims,modes,diagnostics,
        hierarchy,config,selection,counts,collection,None if local_excerpt_fallback else settings['model'],
        model_digest,None if local_excerpt_fallback else analysis_job_id,app.now())
    if on_progress: on_progress('saving')
    return _save_article(app.con,article,key,
                         job=analysis_job_id if durable_local or explicit_job else None,
                         delivery_job=delivery_job,delivery_chat=delivery_chat,
                         save_check=(lambda: _normal_deadline_check(app,analysis_job_id,frozen))
                                    if frozen and delivery_job==analysis_job_id else None)


def _build_article(radar, period, language, window_end, selected, sections, claims, modes, diagnostics,
                   hierarchy, config, selection, counts, collection, model_name, model_digest, analysis_job_id, stamp):
    hours = 168 if period == 'weekly' else 24
    truncated = selection['truncated']
    editorial_noise = selection['editorial_noise']
    if sections and all(section.get('ranking_key') for section in sections):
        sections.sort(key=lambda section: section['ranking_key'])
    elif radar=='ai-engineering' and all(section.get('category') in CATEGORIES for section in sections):
        category_scores={key:max((section.get('significance',0) for section in sections if section['category']==key),default=0) for key in CATEGORIES}
        sections.sort(key=lambda section:(-category_scores[section['category']],list(CATEGORIES).index(section['category']),-section.get('significance',0)))
    editorial_incomplete=bool(hierarchy and (not hierarchy.get('complete',False) or hierarchy.get('omissions')))
    coverage_incomplete = editorial_incomplete or bool(counts['awaiting_publication_approval']) or truncated or (radar=='ai-engineering' and (not hierarchy or not sections)) or collection is None or bool(
        collection['deferred_channels'] or collection['unavailable_channels'] or
        collection.get('linked_publications',{}).get('pending') or collection.get('linked_publications',{}).get('truncated') or
        any(row['state'] not in ('fetched','cached','unchanged') for row in collection.get('linked_publications',{}).get('outcomes',[])) or any(row.get('invalid_entries') for row in collection.get('outcomes',[]))
        or collection['current_channels'] < counts['approved_relevant_channels']
        or collection.get('collection_status') in ('partial','not_run')
    )
    preset_records=counts.get('preset_records',{})
    preset_summary=label(language,
        f"Записей справочника в пресете: {counts.get('preset_record_total',0)} (карточек специалистов: {preset_records.get('people',0)}, источников: {preset_records.get('sources',0)}, проектов: {preset_records.get('projects',0)}, ресурсов поиска: {preset_records.get('discovery',0)}); это не число статей. Рабочих каналов сбора: {counts.get('registered',0)}. Материалов в выпуске за {hours} ч: {len(selected)}.",
        f"Preset catalog records: {counts.get('preset_record_total',0)} (people: {preset_records.get('people',0)}, sources: {preset_records.get('sources',0)}, projects: {preset_records.get('projects',0)}, discovery resources: {preset_records.get('discovery',0)}); this is not an article count. Working collection channels: {counts.get('registered',0)}. Materials in this {hours} h issue: {len(selected)}.")
    coverage_note = preset_summary+' '+label(language,
        f"{'Предварительный выпуск. ' if coverage_incomplete else ''}Отобрано {len(selected)} материалов из {len({channel for i in selected for channel,_,_ in i.channel_provenance})} каналов. Бот-авторы, версии без содержания и материалы только с заголовком исключены: {editorial_noise}.",
        f"{'Preliminary issue. ' if coverage_incomplete else ''}Selected {len(selected)} materials from {len({channel for i in selected for channel,_,_ in i.channel_provenance})} channels. Bot authors, context-free versions and title-only items excluded: {editorial_noise}.")
    if counts['awaiting_publication_approval']:
        coverage_note+=label(language,f" Доступных каналов публикаций без подтверждения: {counts['awaiting_publication_approval']}; они не собирались.",f" Eligible publication channels awaiting approval: {counts['awaiting_publication_approval']}; not collected.")
    coverage_note+=_unavailable_channel_note(collection,language)
    if collection and any(row.get('feed_truncated') for row in collection.get('outcomes',[])):
        coverage_note+=label(language,' Большие ленты ограничены первыми 100 записями; полная история публикаций не проверялась.',
                             ' Large feeds are limited to their first 100 entries; complete publication history was not checked.')
    if collection is None:
        coverage_note += label(language,
            ' Использованы сохранённые материалы фиксированной выборки; актуальность источников в этом запуске не проверялась. Состояния ошибок и отсрочек взяты из сохранённых данных.',
            ' Uses the fixed saved selection; source freshness was not checked in this run. Error and deferral states come from saved data.')
    if not sections:
        coverage_note = label(language,'Недостаточно содержательных собранных данных для выпуска. Это не означает, что новостей не было. ','Not enough substantive collected material for an issue. This does not mean there was no news. ')+coverage_note
    if truncated:
        coverage_incomplete=True
        coverage_note += label(language,' Выборка ограничена последними 2000 записями.',' Input is bounded to the latest 2000 observations.')
    if radar == 'ai-engineering' and not all(section.get('ranking_key') for section in sections):
        sections.sort(key=lambda section: category_priority(section.get('category')))
    intro=[]
    for section in sections[:3]:
        if section['paragraphs'] and sum(len(p)+1 for p in intro)+len(section['paragraphs'][0])<=1500:
            intro.append(section['paragraphs'][0])
    source_labels={'original_research':('Первоначальное исследование','Original research'),'official_statement':('Официальное заявление','Official statement'),'government_advisory':('Рекомендации ведомства','Government advisory'),'independent_evaluation':('Независимая оценка','Independent evaluation'),'community_discussion':('Обсуждение','Discussion'),'unconfirmed':('Не подтверждено','Unconfirmed'),'author_opinion':('Мнение автора','Author opinion'),'attributed_publication':('Вторичная публикация','Secondary reporting'),'statement_unclassified':('Источник не классифицирован','Unclassified source')}
    for section in sections:
        for source in section['sources']:
            if source.get('kind') in source_labels:
                source['label']=source_labels[source['kind']][0 if language=='ru' else 1]+' · '+source['label']
    collection_status = _collection_status(collection)
    editorial_status = _editorial_status(hierarchy)
    if editorial_status in ('partial','failed'):
        issue_title=label(language,'Неполный выпуск','Incomplete issue')
    elif collection_status == 'partial' or coverage_incomplete:
        issue_title=label(language,'Предварительный выпуск','Preliminary issue')
    else:
        issue_title=label(language,'еженедельный выпуск' if hours==168 else 'ежедневный выпуск',
                          'weekly issue' if hours==168 else 'daily issue')
    article = {'radar':radar,'language':language,'period':period,'hours':hours,
               'collection_status':collection_status,'editorial_status':editorial_status,
               'delivery_status':'not_attempted',
               'title':config['name']+' — '+issue_title,
               'generated_at':datetime.fromtimestamp(stamp,timezone.utc).isoformat(),
               'mode':'extractive' if not modes or all(m=='extractive' for m in modes) else 'mixed' if 'extractive' in modes else modes[0],
               'material_count':len(selected),'sections':sections,
               'introduction':hierarchy['introduction'] if hierarchy else ' '.join(intro),
               'analysis':{'model':model_name,'input_materials':len(selected),
                           'materials_with_validated_claims':len({url for section in hierarchy['sections'] for source in section['sources'] for url in [source['url']]}) if hierarchy else len({i.identity for i in selected if i.url in claims}),
                           'profile':hierarchy['profile'] if hierarchy else 'legacy_bounded_summary',
                           'complete_corpus_processed':bool(hierarchy and hierarchy.get('complete')),
                           'omissions':hierarchy.get('omissions',[]) if hierarchy else [],
                           'omitted_parts':hierarchy.get('omitted_parts',0) if hierarchy else 0,
                           'attempts_total':hierarchy.get('attempts_total') if hierarchy else None,
                           'processed_source_fragments':hierarchy.get('processed_parts') if hierarchy else None,
                           'story_cache_hits':hierarchy.get('story_cache_hits',0) if hierarchy else 0,
                           'overview_scope':hierarchy.get('overview_scope') if hierarchy else None,
                           'overview_total_checked':hierarchy.get('overview_total_checked') if hierarchy else None,
                           'overview_included':hierarchy.get('overview_included') if hierarchy else None,
                           'overview_source_urls':hierarchy.get('overview_source_urls',[]) if hierarchy else [],
                           'corpus_hash':hierarchy['corpus_hash'] if hierarchy else None,
                           'model_digest':model_digest,
                           'analysis_job_id':analysis_job_id if hierarchy else None,
                           'terminal_reason':hierarchy.get('terminal_reason') if hierarchy else None,
                           'attempt_diagnostics':hierarchy.get('attempt_diagnostics',[]) if hierarchy else [],
                           'selection_exclusions':selection['exclusions'],
                           'batches':diagnostics},'coverage':{**counts,'preliminary':coverage_incomplete,'editorial_incomplete':editorial_incomplete},'coverage_note':coverage_note,
               'omitted_material_count':selection['outside_selection'],
               'outside_selection_material_count':selection['outside_selection'],
               'analysis_omitted_material_count':len({row['identity'] for row in (hierarchy or {}).get('omissions',[]) if row.get('identity')}),
               'input_truncated':truncated}
    zone=config['timezone']
    current=datetime.fromtimestamp(stamp,timezone.utc)
    article['as_of']=(current.astimezone() if zone=='auto' else current.astimezone(ZoneInfo(zone))).strftime('%d.%m.%Y %H:%M %Z')
    article['start_at']=datetime.fromtimestamp((stamp if window_end is None else window_end)-hours*3600,timezone.utc).isoformat()
    article['end_at']=datetime.fromtimestamp(stamp if window_end is None else window_end,timezone.utc).isoformat()
    article['markdown'] = render_markdown(article)
    return article


def _save_article(con, article, key, *, job=None, delivery_job=None, delivery_chat=None,
                  deadline_check=None, save_check=None):
    radar,period,language = (article[k] for k in ('radar','period','language'))
    with con:
        con.execute('BEGIN IMMEDIATE')
        if deadline_check and not deadline_check():
            return None
        existing = con.execute('SELECT report,article FROM digest_articles WHERE cache_key=?',(key,)).fetchone()
        if existing:
            report_id=existing[0]
            result={'report_id':report_id,'article':json.loads(existing[1]),'cached':True}
        else:
            if save_check:
                save_check()
            previous=con.execute('SELECT coverage FROM report_runs WHERE radar=? ORDER BY report DESC LIMIT 1',(radar,)).fetchone()
            cursor=con.execute('INSERT INTO reports(created_at,markdown) VALUES (?,?)',(article['generated_at'],article['markdown']))
            report_id=cursor.lastrowid
            con.execute('INSERT INTO report_runs VALUES (?,?,?)',(report_id,radar,previous[0] if previous else json.dumps([])))
            con.execute('INSERT INTO digest_articles VALUES (?,?,?,?,?,?)',(report_id,radar,period,language,key,json.dumps(article,ensure_ascii=False)))
            if job is not None:
                con.execute('INSERT INTO digest_article_jobs VALUES (?,?)',(job,report_id))
            if delivery_job:
                from radar.article_delivery import enqueue
                enqueue(con,delivery_job,report_id,delivery_chat)
            result={'report_id':report_id,'article':article,'cached':False}
        if deadline_check:
            con.execute("UPDATE collection_jobs SET state='completed',next_at=NULL,report=? WHERE id=?",(report_id,job))
        return result


def _deadline_permissions(con, job, frozen):
    from radar import collection_jobs
    from radar.newspaper import EditorialFailure

    row=con.execute('SELECT state,radar,period,language,window_end FROM collection_jobs WHERE id=?',(job,)).fetchone()
    if not row or row[0] not in collection_jobs.ACTIVE:
        return False
    if tuple(frozen[key] for key in ('radar','period','language','window_end')) != tuple(row[1:]):
        raise EditorialFailure('edition_request_mismatch','preparation')
    radar=frozen['radar']
    config=con.execute('SELECT config FROM radars WHERE id=?',(radar,)).fetchone()
    settings=con.execute('SELECT mode,model,activated FROM radar_ai_settings WHERE radar=?',(radar,)).fetchone()
    context=frozen['context']
    if (not config or json.loads(config[0]) != context['config'] or
            settings != ('local',context['model'],1)):
        raise EditorialFailure('edition_settings_changed','preparation')
    plans={channel:(fingerprint,json.loads(plan)) for channel,fingerprint,plan in con.execute(
        'SELECT a.source,a.fingerprint,r.plan FROM channel_approvals a '
        'JOIN resolved_channel_registry r ON a.radar=r.radar AND a.source=r.source AND a.fingerprint=r.fingerprint '
        'WHERE a.radar=? AND NOT EXISTS (SELECT 1 FROM channel_exclusions x WHERE x.radar=a.radar AND x.source=a.source)',
        (radar,))}
    for channel,fingerprint in (frozen['approvals'] or {}).items():
        current=plans.get(channel)
        if not current or current[0]!=fingerprint or policy_state(current[1]) or not publication_channel(radar,current[1]):
            raise EditorialFailure('edition_approval_changed','preparation')
    return True


def _normal_deadline_check(app, job, frozen):
    from radar.inference import InferenceCancelled
    from radar.newspaper import EditorialFailure
    if not app.con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='collection_jobs'").fetchone():
        return
    if not app.con.execute('SELECT 1 FROM collection_jobs WHERE id=?',(job,)).fetchone():
        return
    if app.now()>=frozen['deadline']:
        raise EditorialFailure('edition_deadline_save_unavailable','saving')
    if not _deadline_permissions(app.con,job,frozen):
        raise InferenceCancelled()


def finalize_due(con, job, *, now):
    """Save only checked results at the cutoff using an independent SQLite writer."""
    from radar import editions
    from radar.newspaper import EditorialFailure

    frozen=editions.lookup(con,job)
    if not frozen or not frozen['deadline']-editions.FINALIZATION_SECONDS<=now()<frozen['deadline']:
        return None
    if frozen['profile']!=editions.PROFILE:
        raise EditorialFailure('edition_model_profile_mismatch','preparation')
    if not _deadline_permissions(con,job,frozen):
        return None
    radar,period,language,window_end=(frozen[key] for key in ('radar','period','language','window_end'))
    hierarchy=editions.analyze(con,job,model=None,period=period,language=language,run=None,now=now,
                               finish_reason='deadline')
    if not hierarchy['sections']:
        raise EditorialFailure('model_no_validated_stories','story')
    model_identity=hierarchy['model']
    context=frozen['context']
    diagnostics=[{'profile':hierarchy['profile'],'processed_parts':hierarchy['processed_parts'],
                  'input_materials':len(frozen['items']),'model_calls_this_pass':0,
                  'source_fragment_fallbacks':0,'validation':'validated'}]
    article=_build_article(radar,period,language,window_end,frozen['items'],hierarchy['sections'],
                           {},['local'],diagnostics,hierarchy,context['config'],context['selection'],
                           context['counts'],frozen['collection'],context['model'],model_identity.rsplit('@',1)[-1],
                           job,now())
    key=_edition_key(job,frozen,hierarchy)
    chat=con.execute('SELECT chat FROM collection_job_chats WHERE job=?',(job,)).fetchone()
    def can_commit():
        if now()>=frozen['deadline']:
            raise EditorialFailure('edition_deadline_save_unavailable','saving')
        return _deadline_permissions(con,job,frozen)
    return _save_article(con,article,key,job=job,delivery_job=job,delivery_chat=chat[0] if chat else None,
                         deadline_check=can_commit)


def _blocks(article):
    lang=article['language']
    blocks=[('heading',article['title']),('paragraph',label(lang,'Последние 7 дней' if article['hours']==168 else 'Последние 24 часа','Last 7 days' if article['hours']==168 else 'Last 24 hours')+' · '+article.get('as_of',article['generated_at']))]
    if article.get('end_at'):
        blocks[1]=('paragraph',label(lang,'Конец отчётного периода: ','Reporting window end: ')+article['end_at']+' · '+label(lang,'Сформировано: ','Generated: ')+article['generated_at'])
    if article.get('fixture'):blocks.append(('paragraph',label(lang,'ДЕМОНСТРАЦИЯ · вымышленные offline fixtures, не текущие новости.','DEMONSTRATION · synthetic offline fixtures, not current news.')))
    if not article.get('fixture'):
        if article['mode']=='extractive' and not article.get('sections'):
            status=label(lang,'AI-анализ не запускался: нет подходящих материалов за этот период.','AI analysis was not run: no eligible materials for this period.')
        else:
            status=label(lang,'Режим: выдержки на языке оригинала; AI-анализ недоступен.' if article['mode']=='extractive' else 'Часть материалов — выдержки без AI. Сверяйте выводы с оригиналами.' if article['mode']=='mixed' else 'AI-обзор по сохранённым материалам. Сверяйте выводы с оригиналами.',
                         'Mode: excerpts in the original language; AI analysis unavailable.' if article['mode']=='extractive' else 'Mixed AI and extractive material. Check interpretations against originals.' if article['mode']=='mixed' else 'AI review of saved materials. Check interpretations against originals.')
        blocks.append(('paragraph',status))
    if article['sections']:
        blocks.append(('subheading',label(lang,'Главное в ИИ и инженерии','Weekly highlights' if article['hours']==168 else 'Daily highlights')))
        if article.get('introduction'):
            blocks.append(('paragraph',article['introduction']))
        analysis=article.get('analysis',{})
        if analysis.get('overview_scope')=='selected_highlights':
            blocks.append(('paragraph',label(lang,f"В обзоре выделено {analysis['overview_included']} из {analysis['overview_total_checked']} проверенных разделов; остальные — ниже.",f"Overview highlights {analysis['overview_included']} of {analysis['overview_total_checked']} checked sections; the others follow.")))
    last_category = None
    prefixes={'opinion':label(lang,'Мнение автора. ','Author opinion. '),
              'unverified':label(lang,'Не подтверждено. ','Unverified. ')}
    for n, section in enumerate(article['sections'],1):
        topic=section.get('editorial_category')
        if topic in CATEGORY_LABELS and topic != last_category:
            blocks.append(('subheading',category_label(topic, lang)))
            last_category=topic
        elif topic is None and section.get('category') in CATEGORIES and section.get('category') != last_category:
            blocks.append(('subheading',CATEGORIES[section['category']][0 if lang=='ru' else 1]))
            last_category=section['category']
        tags = [category_label(tag, lang) for tag in section.get('secondary_tags', []) if tag in CATEGORY_LABELS]
        if tags:
            blocks.append(('paragraph',label(lang,'Темы: ','Topics: ')+', '.join(tags)))
        override = section.get('editorial_override')
        if override:
            blocks.append(('paragraph',label(lang,'Редакторский приоритет: ','Editorial priority: ')+override['explanation']))
        claims=section.get('claims',[])
        title_prefix=prefixes.get(claims[0]['kind'],'') if claims else ''
        blocks.append(('subheading',str(n)+'. '+title_prefix+section['title']))
        for index, paragraph in enumerate(section['paragraphs']):
            body=paragraph[len(section['title']):].strip() if paragraph.startswith(section['title']) else paragraph
            prefix=prefixes.get(claims[index]['kind'],'') if index<len(claims) else ''
            if index < len(claims) and claims[index].get('claim_status') not in (None, 'observed'):
                status=claims[index]['claim_status']
                status_labels={'source_claim':label(lang,'Заявление источника. ','Source claim. '),
                               'experimental_result':label(lang,'Результат эксперимента. ','Experimental result. '),
                               'prediction':label(lang,'Прогноз. ','Prediction. '),
                               'interpretation':label(lang,'Интерпретация. ','Interpretation. '),
                               'unconfirmed':label(lang,'Не подтверждено. ','Unconfirmed. '),
                               'unknown':label(lang,'Статус не установлен. ','Status unknown. ')}
                prefix = status_labels.get(status, prefix)
            if body:blocks.append(('paragraph',prefix+body))
        if section.get('independence')=='shared_text_not_independent_confirmation':
            blocks.append(('paragraph',label(lang,'Повторные публикации заявления не считаются независимыми подтверждениями.','Republished statements are not independent confirmations.')))
        blocks.append(('sources',section['sources']))
    omissions=article.get('analysis',{}).get('omissions',[])
    if omissions:
        blocks.append(('subheading',label(lang,'Пропущенные материалы','Omitted materials')))
        for row in omissions:
            reason=row.get('reason','analysis_unavailable')
            reasons={'deadline':'истёк срок обработки','attempt_limit':'исчерпан лимит попыток',
                     'model_grounding_rejected':'не пройдена проверка доказательств','model_output_limit':'ответ модели обрезан',
                     'model_language_rejected':'ответ не на русском языке','model_output_invalid':'неверный формат ответа',
                     'model_invalid_json':'модель вернула некорректный JSON','model_context_limit':'фрагмент не поместился в контекст модели',
                     'local_inference_unavailable':'локальная модель не ответила в срок или соединение прервалось',
                     'interrupted':'предыдущий запуск анализа прервался','no_source_text':'текст источника недоступен',
                     'no_substantive_fragment':'фрагмент не содержит текста','local_model_verification_failed':'не пройдена проверка локальной модели'}
            explanation=reasons.get(reason,'не удалось завершить анализ') if lang=='ru' else reason.replace('_',' ')
            title=row.get('title') or row.get('url') or label(lang,'Обзор','Overview')
            partial=label(lang,'Частично обработано. ','Partially processed. ') if row.get('partial') else ''
            ranges=row.get('ranges',[])
            span=label(lang,f' Пропущено фрагментов: {len(ranges)}.',f' Omitted fragments: {len(ranges)}.') if ranges else ''
            blocks.append(('paragraph',partial+title+' — '+explanation+'.'+span))
            if row.get('url'):
                link=urlsplit(row['url'])
                blocks.append(('sources',[{'url':row['url'],'label':link.netloc+link.path,'date':None}]))
    if article.get('experiments'):
        blocks.append(('subheading',label(lang,'Что стоит попробовать','Worth trying')))
        blocks.extend(('paragraph',p) for p in article['experiments'])
    blocks.append(('subheading',label(lang,'О покрытии','Coverage')))
    if article.get('fixture'):
        blocks.append(('paragraph',article['coverage_note']))
    else:
        if article.get('editorial_status') == 'complete' and article.get('collection_status') == 'partial':
            status_label = label(lang,'Редакционный анализ завершён для доступных материалов; охват источников частичный. ',
                                 'Editorial analysis is complete for available material; source coverage is partial. ')
        elif article.get('editorial_status') in ('partial','failed'):
            status_label = label(lang,'Неполный выпуск. ','Incomplete issue. ')
        elif article.get('collection_status') == 'partial' or article['coverage'].get('preliminary'):
            status_label = label(lang,'Предварительный выпуск. ','Preliminary issue. ')
        else:
            status_label = ''
        blocks.append(('paragraph',status_label+label(lang,
            f"Материалов в этом выпуске: {article['material_count']}. Каналов без подтверждения: {article['coverage'].get('awaiting_publication_approval',0)}. Причины неполного охвата — ниже.",
            f"Materials in this issue: {article['material_count']}. Channels awaiting approval: {article['coverage'].get('awaiting_publication_approval',0)}. Coverage gaps follow.")))
    if not article.get('fixture'):
        counts=article['coverage']
        shown = lambda key: counts.get(key) if counts.get(key) is not None else label(lang,'не проверено','not checked')
        due_count=counts.get('due_plan_count',counts.get('channel_outcome_counts',{}).get('requested',counts.get('approved_relevant_channels',0)))
        not_due=counts.get('not_due_plan_count')
        details=label(lang,
            f"Планы каналов в этом задании: {due_count} к проверке"+(f", {not_due} не подошли по интервалу обновления" if not_due is not None else '')+f". Получено по сети с подходящими материалами: {shown('updated_channels')}; проверено с кешем с подходящими материалами: {shown('cached')}; без подходящих публикаций: {shown('no_new_publications')}; ошибки: {counts['failed']}; отложено: {counts['deferred']}; не проверено: {counts.get('channel_outcome_counts',{}).get('not_checked',0)}. Попыток сетевого запроса, зарезервированных для задания (включая возобновления): {counts['collection_request_attempts_for_job']}.",
            f"Channel plans in this job: {due_count}"+(f"; {not_due} not due under their refresh interval" if not_due is not None else '')+f". Fetched with relevant in-window material: {shown('updated_channels')}; cache reused with relevant in-window material: {shown('cached')}; no relevant publication: {shown('no_new_publications')}; failed: {counts['failed']}; deferred: {counts['deferred']}; not checked: {counts.get('channel_outcome_counts',{}).get('not_checked',0)}. Reserved network request attempts for this job across resumes: {counts['collection_request_attempts_for_job']}.")
        analysis=article.get('analysis',{})
        if counts.get('publication_candidates'):
            details += label(lang, f" Кандидатов публикаций не подключено: {counts['publication_candidates']}.", f" Publication candidates not connected: {counts['publication_candidates']}.")
        details+=' '+article['coverage_note']+' '+label(lang,'Редакционный анализ: ','Editorial analysis: ')+str(analysis.get('profile','unknown'))
        analysis_count=lambda key: analysis.get(key) if analysis.get(key) is not None else label(lang,'не применялось','not used')
        details+=' '+label(lang,
            f"Материалов: {article['material_count']}; проверено единиц анализа: {analysis_count('overview_total_checked')}; фрагментов источников: {analysis_count('processed_source_fragments')}; попыток модели за задание: {analysis_count('attempts_total')}.",
            f"Materials: {article['material_count']}; analysis units checked: {analysis_count('overview_total_checked')}; source fragments processed: {analysis_count('processed_source_fragments')}; model attempts for this job: {analysis_count('attempts_total')}.")
        blocks.append(('details',details))
    if article.get('omitted_material_count'):
        blocks.append(('paragraph',label(lang,f"За пределами основной подборки: {article['omitted_material_count']} материалов. Они сохранены локально.",f"Outside the main selection: {article['omitted_material_count']} materials, retained locally.")))
    words=sum(len(str(v).split()) for _,v in blocks)
    blocks.insert(2,('paragraph',label(lang,f'{max(1,math.ceil(words/180))} мин чтения',f'{max(1,math.ceil(words/180))} min read')))
    return blocks


def render_markdown(article):
    lines=[]
    for kind,value in _blocks(article):
        if kind=='sources':
            source_label=label(article['language'],'Оригинал: ','Original: ')
            lines.append(' · '.join('['+source_label+markdown(s['label'])+'](<'+s['url']+'>)' for s in value))
        else:lines.append(('# ' if kind=='heading' else '## ' if kind=='subheading' else '')+markdown(value))
    return '\n\n'.join(lines)+'\n'


def _html_block(kind,value,rich):
    if kind=='sources':
        return ' · '.join('<a href="'+escape(s['url'],quote=True)+'">'+escape(s['label'])+'</a>' for s in value)
    text=escape(value)
    if kind=='details':
        return '<details><summary>Coverage / Покрытие</summary><p>'+text+'</p></details>' if rich else '<blockquote expandable>'+text+'</blockquote>'
    if kind in ('heading','subheading'):
        tag=('h1' if kind=='heading' else 'h2') if rich else 'b'
        return '<'+tag+'>'+text+'</'+tag+'>'
    return '<p>'+text+'</p>' if rich else text


def render_html(article):
    return '\n'.join(_html_block(k,v,True) for k,v in _blocks(article))


def html_chunks(article):
    """Escape before composing; never cut through a tag, URL or entity."""
    chunks=[];current=''
    for kind,value in _blocks(article):
        pieces=[_html_block(kind,value,False)]
        # Bound unusually long untrusted paragraphs before HTML escaping.
        if kind!='sources' and len(pieces[0].encode('utf-16-le'))//2>3500:
            # An escaped scalar is at most six characters (e.g. &#x27;).
            # 500 scalars plus heading tags always fit the UTF-16 ceiling.
            pieces=[_html_block(kind,value[i:i+500],False) for i in range(0,len(value),500)]
        if kind=='sources':
            pieces=[_html_block('sources',[s],False) for s in value]
        for piece in pieces:
            if len(piece.encode('utf-16-le'))//2>3900:
                # A source URL can be huge; preserve it in Markdown history
                # rather than emitting invalid or truncated clickable HTML.
                piece=escape('Original link available in saved Markdown.')
            candidate=current+'\n\n'+piece if current else piece
            if len(candidate.encode('utf-16-le'))//2>3900:
                chunks.append(current);current=piece
            else:current=candidate
    if current:chunks.append(current)
    return chunks
