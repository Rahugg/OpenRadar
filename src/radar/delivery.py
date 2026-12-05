"""One-shot Telegram Bot API delivery with durable ledger and strict sanitization."""

import json
import hashlib
import re
import time
from contextlib import nullcontext
import sqlite3
import ssl
import urllib.error
import urllib.request

from radar.credentials import sanitize_text

TELEGRAM_ORIGIN = 'https://api.telegram.org'
MAX_CHUNK_CHARS = 3500
MAX_TELEGRAM_TEXT_CHARS = 4096


def _bounded_telegram_text(value):
    return value[:MAX_TELEGRAM_TEXT_CHARS] if isinstance(value,str) else ''


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError('redirects are forbidden for Telegram delivery')


def _ssl_context():
    ctx = ssl.create_default_context()
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    return ctx


def chunk_message(text, limit=MAX_CHUNK_CHARS):
    """Split plain text into bounded Unicode chunks without breaking lines unnecessarily."""
    if not text:
        return ['']
    if len(text) <= limit:
        return [text]
    chunks = []
    current = []
    size = 0
    for line in text.splitlines(keepends=True):
        if len(line) > limit:
            if current:
                chunks.append(''.join(current).rstrip('\n'))
                current, size = [], 0
            for start in range(0, len(line), limit):
                chunks.append(line[start:start + limit])
            continue
        if size + len(line) > limit:
            chunks.append(''.join(current).rstrip('\n'))
            current, size = [line], len(line)
        else:
            current.append(line)
            size += len(line)
    if current:
        chunks.append(''.join(current).rstrip('\n'))
    return [c for c in chunks if c]


def init_delivery_schema(con):
    with con:
        con.execute(
            'CREATE TABLE IF NOT EXISTS deliveries ('
            'report_id INTEGER NOT NULL, '
            'chat_id TEXT NOT NULL, '
            'chunk_index INTEGER NOT NULL, '
            'status TEXT NOT NULL, '
            'message_id INTEGER, '
            'updated_at TEXT NOT NULL, '
            'error TEXT, '
            'PRIMARY KEY (report_id, chat_id, chunk_index))'
        )


def _default_transport(url, payload, *, timeout=10.0):
    opener = urllib.request.build_opener(
        urllib.request.HTTPSHandler(context=_ssl_context()),
        _NoRedirect(),
        urllib.request.ProxyHandler({}),
    )
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode('utf-8'),
        headers={'Content-Type': 'application/json'},
        method='POST',
    )
    with opener.open(req, timeout=timeout) as resp:
        body = resp.read(262145)
        if len(body) > 262144:
            raise ValueError("Telegram response too large")
        return resp.status, body


def deliver_telegram(
    con,
    *,
    report_id,
    chat_id,
    text,
    token,
    consent=False,
    now_iso='1970-01-01T00:00:00+00:00',
    transport=None,
):
    """Deliver a report in plain-text chunks with durable pending/confirmed/unknown states."""
    if not consent:
        raise ValueError('explicit Telegram send consent is required')
    if not chat_id or not str(chat_id).strip():
        raise ValueError('allowlisted Telegram chat_id is required')
    if not isinstance(token, str) or not re.fullmatch(r'[0-9]{5,}:[A-Za-z0-9_-]{10,}', token.strip()):
        raise ValueError('Telegram bot token is missing or invalid')

    init_delivery_schema(con)
    chat_key = str(chat_id).strip()
    chunks = chunk_message(text)
    sender = transport or _default_transport
    url = f'{TELEGRAM_ORIGIN}/bot{token.strip()}/sendMessage'
    results = []

    for idx, chunk in enumerate(chunks):
        existing = con.execute(
            'SELECT status, message_id FROM deliveries WHERE report_id=? AND chat_id=? AND chunk_index=?',
            (report_id, chat_key, idx),
        ).fetchone()
        if existing and existing[0] in ('confirmed', 'unknown', 'pending'):
            results.append({'chunk_index': idx, 'status': existing[0], 'message_id': existing[1], 'skipped': True})
            continue

        with con:
            con.execute(
                'INSERT INTO deliveries (report_id, chat_id, chunk_index, status, message_id, updated_at, error) '
                'VALUES (?,?,?,"pending",NULL,?,NULL) '
                'ON CONFLICT(report_id, chat_id, chunk_index) DO UPDATE SET status="pending", updated_at=excluded.updated_at, error=NULL',
                (report_id, chat_key, idx, now_iso),
            )

        payload = {
            'chat_id': chat_key,
            'text': chunk,
            'disable_web_page_preview': True,
        }
        try:
            status_code, raw_body = sender(url, payload)
            parsed = json.loads(raw_body.decode('utf-8'))
            if status_code == 200 and parsed.get('ok') is True and isinstance(parsed.get('result', {}).get('message_id'), int):
                msg_id = parsed['result']['message_id']
                with con:
                    con.execute(
                        'UPDATE deliveries SET status="confirmed", message_id=?, updated_at=? '
                        'WHERE report_id=? AND chat_id=? AND chunk_index=?',
                        (msg_id, now_iso, report_id, chat_key, idx),
                    )
                results.append({'chunk_index': idx, 'status': 'confirmed', 'message_id': msg_id})
            else:
                err = sanitize_text(f'HTTP {status_code}: invalid Telegram response', (token,))
                with con:
                    con.execute(
                        'UPDATE deliveries SET status="failed", error=?, updated_at=? '
                        'WHERE report_id=? AND chat_id=? AND chunk_index=?',
                        (err, now_iso, report_id, chat_key, idx),
                    )
                results.append({'chunk_index': idx, 'status': 'failed', 'error': err})
        except (TimeoutError, OSError) as exc:
            err = sanitize_text(f'ambiguous delivery outcome: {type(exc).__name__}', (token,))
            with con:
                con.execute(
                    'UPDATE deliveries SET status="unknown", error=?, updated_at=? '
                    'WHERE report_id=? AND chat_id=? AND chunk_index=?',
                    (err, now_iso, report_id, chat_key, idx),
                )
            results.append({'chunk_index': idx, 'status': 'unknown', 'error': err})
        except (urllib.error.URLError, ValueError, json.JSONDecodeError, sqlite3.Error) as exc:
            err = sanitize_text(f'delivery failed: {exc}', (token,))
            with con:
                con.execute(
                    'UPDATE deliveries SET status="failed", error=?, updated_at=? '
                    'WHERE report_id=? AND chat_id=? AND chunk_index=?',
                    (err, now_iso, report_id, chat_key, idx),
                )
            results.append({'chunk_index': idx, 'status': 'failed', 'error': err})

    return {'report_id': report_id, 'chat_id': chat_key, 'chunks': results}


class TelegramError(ValueError):
    def __init__(self, status=0, retry_after=0):
        self.status = status
        self.retry_after = retry_after
        super().__init__(f'Telegram API unavailable (status {status or "network"})')


def _tg_api(token, method, payload=None, *, timeout=25.0, transport=None):
    if not re.fullmatch(r'[0-9]{5,}:[A-Za-z0-9_-]{10,}', token):
        raise ValueError('Invalid Telegram token format')
    url = f'{TELEGRAM_ORIGIN}/bot{token}/{method}'
    sender = transport or _default_transport
    try:
        status, raw = sender(url, payload or {}, timeout=timeout)
    except urllib.error.HTTPError as exc:
        status, raw = exc.code, exc.read(262144)
    except (OSError, ValueError) as exc:
        raise TelegramError() from None
    try:
        parsed = json.loads(raw.decode('utf-8'))
        if not isinstance(parsed, dict):
            raise ValueError()
    except (ValueError, TypeError):
        raise TelegramError(status) from None
    if status != 200 or parsed.get('ok') is not True:
        code = parsed.get('error_code', status)
        delay = (parsed.get('parameters') or {}).get('retry_after', 0)
        raise TelegramError(code if type(code) is int else status,
                            delay if type(delay) is int and delay > 0 else 0)
    return parsed.get('result')


def _button(text, data):
    if len(data.encode()) > 64:
        raise ValueError('Telegram callback exceeds limit')
    return {'text': text, 'callback_data': data}


def _keyboard(*rows):
    return {'inline_keyboard': [list(row) for row in rows if row]}


def _main_keyboard(language='ru'):
    from radar.preferences import label
    t=lambda ru,en:label(language,ru,en)
    return _keyboard(
        [_button(t('За последний день','Last 24 hours'), 'digest:day')],
        [_button(t('За последнюю неделю','Last 7 days'), 'digest:week')],
        [_button(t('История','History'), 'history'), _button(t('Настройки','Settings'), 'settings')],
    )


def _send_chunks(token, chat_id, text, *, reply_markup=None, transport=None):
    # Plain text, not Telegram Markdown; external text never becomes UI markup.
    chunks = chunk_message(text, limit=1900)  # also safe for UTF-16 supplementary characters
    for idx, chunk in enumerate(chunks):
        payload = {'chat_id': str(chat_id), 'text': chunk, 'disable_web_page_preview': True}
        if reply_markup is not None and idx == len(chunks) - 1:
            payload['reply_markup'] = reply_markup
        _tg_api(token, 'sendMessage', payload, timeout=15.0, transport=transport)


def _brief(markdown):
    body, sep, raw = markdown.partition('\nCoverage (source-level results; partial access is not no news):')
    body = body.replace('# Radar briefing', '📰 Radar briefing').replace('## Evidence-grounded summary', 'Evidence-grounded summary')
    body = re.sub(r'\[([^\n]+?)\]\(<(https?://[^>\n]+)>\)', r'\1\n\2', body)
    if sep:
        try:
            ctx = json.loads(raw.strip().removeprefix('```json').removesuffix('```').strip())
            counts = ctx['endpoint_counts']
            body += ('\nCoverage: {scheduled} eligible, {parsed} parsed, {cached} cached, '
                     '{failed} failed, {deferred} deferred, {disabled} disabled.').format(**counts)
            configured = ctx.get('AI_configured_mode', ctx['AI_mode'])
            model = ctx.get('AI_model')
            ai_display = ('skipped (no eligible items)' if configured != 'none'
                          and ctx.get('AI_status') == 'skipped_no_items' else ctx['AI_mode'])
            body += f"\nCollection requests: {ctx['outbound_attempts']} · AI: {ai_display}"
            if counts['failed'] and not counts['parsed']:
                body = body.replace('No items. Coverage failures must be reviewed separately.',
                                    'No source data collected. Source errors are listed below.')
            elif counts['parsed']:
                body = body.replace('No items. Coverage failures must be reviewed separately.',
                                    'No new eligible items in this report window.')
            if configured != 'none':
                body += f"\nConfigured AI: {configured}" + (f" · {model}" if model else '')
                if ctx.get('AI_status') == 'skipped_no_items':
                    body += '\nAI skipped: no eligible items to summarize.'
                elif ctx.get('AI_status') == 'fallback':
                    body += '\nAI fallback: ' + str(ctx.get('AI_fallback_reason', 'inference unavailable'))[:200]
            for source in ctx['sources']:
                if source.get('scheduled') and source.get('state') not in ('fetched', 'cached', 'unchanged'):
                    body += f"\n{source['source']}: {source['state']}"
                    if source.get('error_code'):
                        body += f" ({source['error_code']})"
                    if source.get('next_eligible_fetch_at'):
                        body += f"\nNext eligible (UTC): {source['next_eligible_fetch_at']}"
            filtered = ctx.get('filtered', {})
            if counts['parsed'] and any(filtered.values()):
                body += '\nFiltered: ' + ', '.join(f'{key}={value}' for key, value in filtered.items() if value)
            if not ctx['sources'] or not counts['parsed']:
                body += '\nNo live coverage confirmed in this report.'
        except (ValueError, KeyError, TypeError):
            body += '\nCoverage details available in the saved report.'
    return body.strip()


def _radar_ref(ident):
    return hashlib.sha256(ident.encode()).hexdigest()[:20]


def _source_ref(ident, plan, radar_id='ai-engineering'):
    return hashlib.sha256((radar_id + ':' + ident + ':' + plan['fingerprint']).encode()).hexdigest()[:20]


def _collection_recovery(app, radar_id):
    """Explain when no approved endpoint can supply data, without dispatching."""
    from datetime import datetime
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
    from radar.scheduler import collection_readiness

    readiness = collection_readiness(app)
    if readiness['ready']: return None
    blocked = []
    zone = app.config(radar_id).get('timezone', 'auto')
    for state in readiness['blocked']:
        ident = state['source']
        reason = state['next_fetch_unavailable_reason']
        earliest = state['next_eligible_fetch_at']
        if earliest:
            when = datetime.fromisoformat(earliest)
            try:
                local = when.astimezone() if zone == 'auto' else when.astimezone(ZoneInfo(zone))
            except (ValueError, ZoneInfoNotFoundError):
                local = when
            wait_reason = state.get('next_fetch_wait_reason')
            blocked.append(f"{ident}: waiting until {local.strftime('%d %b %H:%M %Z')} ({zone if zone != 'auto' else 'local time'})"
                           + (f' · {wait_reason}.' if wait_reason else '.'))
            if state.get('error_code'): blocked.append(f"Previous error: {state['error_code']}.")
        else:
            blocked.append(f'{ident}: {reason or "source review required"}.')
    choices = sorted(((ident, plan) for ident, plan in app.plans.items()
                      if app.gate(ident) == 'disabled'
                      and not (radar_id == 'ai-engineering' and plan['adapter_id'] == 'releases')),
                     key=lambda entry: (entry[1]['priority'] != 'core', entry[0]))[:3]
    lines = (['Collection is waiting; no new report was created.'] if readiness['approved'] else
             ['No eligible sources approved for this radar.'])
    lines.extend(blocked[:8])
    ai = app.ai_settings(radar_id)
    if ai['mode'] != 'none':
        lines.append(f"Configured AI: {ai['mode']}" + (f" · {ai['model']}" if ai['model'] else '') + '. No new input to summarize.')
    if choices:
        lines.append('Review a source below and confirm its endpoint to start one background update. Reading news never starts a new collection.')
    if readiness['next_at']:
        lines.append('OpenRadar will resume automatically after this wait while it stays running. No restart or repeated clicks needed.')
    lines.append('Existing backoffs and request limits remain in force.')
    buttons = [[_button('Review '+ident, 'review:'+_source_ref(ident, plan, radar_id))] for ident, plan in choices]
    return '\n'.join(lines), _keyboard(*buttons, [_button('Sources', 'sources:0'), _button('Check again', 'run:ai-engineering')],
                                      [_button('Latest report', 'latest'), _button('History', 'history')],
                                      [_button('Try offline demo', 'run_fixtures:ai-engineering')])


def _saved_news(app, ident, action, menu):
    from datetime import datetime, timezone
    rows = app.con.execute('SELECT reports.id,created_at,markdown FROM reports JOIN report_runs '
        'ON reports.id=report_runs.report WHERE radar=? ORDER BY reports.id DESC LIMIT 100', (ident,)).fetchall()
    # Keep demos and empty diagnostic runs in History, not the news view.
    rows = [r for r in rows if 'SYNTHETIC FIXTURES — not current news.' not in r[2].splitlines()[:5]
            and any(line.startswith('- [') and '](<' in line for line in r[2].split('\nCoverage (',1)[0].splitlines())]
    if action in ('catch-up', 'weekly'):
        hours = 72 if action == 'catch-up' else 168
        rows = [r for r in rows if datetime.fromisoformat(r[1]).replace(tzinfo=timezone.utc).timestamp() >= app.now()-hours*3600]
        return (f'Saved reports from the past {hours} hours. No collection was started.' if rows else
                f'No saved news reports from the past {hours} hours. Background collection runs on launch and at midnight.'), _keyboard(
                *[[_button(f'#{r[0]} · {r[1][:16]}',f'show:{r[0]}')] for r in rows[:8]], [_button('Menu','menu')])
    if not rows:
        app.select_channels(ident)
        recovery = _collection_recovery(app, ident)
        if recovery:
            return 'No saved news report with items yet. Empty diagnostic runs are in History.\n\n' + recovery[0], recovery[1]
        return 'No saved news report with items yet. Empty diagnostic runs are in History; the next background update will check eligible sources.', menu
    app.select_channels(ident)
    recovery = _collection_recovery(app,ident)
    heading = ('Current collection status:\n'+recovery[0]+'\n\nLast report containing news:\n') if recovery else ''
    return heading + f'Report #{rows[0][0]}\n' + _brief(rows[0][2]), recovery[1] if recovery else menu


def _news_read_key(app, action, bot_id, chat_id):
    if action not in ('run:ai-engineering','latest','catch-up','weekly','digest:day','digest:week') and not action.startswith('custom:'):
        return None
    row=app.con.execute('SELECT radar FROM telegram_radars WHERE bot=? AND chat=?',(bot_id,chat_id)).fetchone()
    ref=_radar_ref(row[0] if row else 'ai-engineering')
    if action.startswith('custom:'): ref=action.split(':',1)[1]
    return (ref,action if action in ('catch-up','weekly','digest:day','digest:week') else 'latest')


def _handle_bot_action(app, action, *, chat_id, resolve_ai=None, ai_context=None, selected='ai-engineering', report_id=None, action_id=None):
    from radar.preferences import ui_language, report_language, set_language, label
    language=ui_language(app)
    t=lambda ru,en:label(language,ru,en)
    menu = _main_keyboard(language)
    if action == 'menu':
        return (app.config(selected)['name']+' Radar\n\n'+t('Твой персональный обзор мира AI и разработки.\n\nЗа какой период подготовить новости?',
                'Your personal view of AI and software engineering.\n\nChoose the digest period.'),menu)
    if action.startswith(('ui-language:','report-language:')):
        kind,value=action.split(':',1)
        set_language(app.con,'telegram' if kind=='ui-language' else selected,
                     'ui_language' if kind=='ui-language' else 'report_language',value)
        return _handle_bot_action(app,'settings',chat_id=chat_id,selected=selected)
    if action == 'settings':
        ai=app.ai_settings(selected)
        text=t('Настройки','Settings')+' · '+app.config(selected)['name']
        text+='\n'+t('Язык интерфейса: ','Interface language: ')+language
        text+='\n'+t('Язык отчётов: ','Report language: ')+report_language(app,selected)
        text+='\nAI: '+ai['mode']+((' · '+ai['model']) if ai['model'] else '')
        return text,_keyboard(
            [_button(t('Пресет','Preset'),'radars'),_button(t('Источники','Sources'),'sources:0')],
            [_button(t('Одобрить весь пресет','Approve preset sources'),'preset-review')],
            [_button(t('Авторы и покрытие','Authors and coverage'),'people:0')],
            [_button(t('AI и модель','AI and model'),'settings-ai')],
            [_button(t('Статья: Rich / HTML','Article: Rich / HTML'),'settings-format')],
            [_button(t('Интерфейс: русский','UI: Russian'),'ui-language:ru'),_button(t('Интерфейс: English','UI: English'),'ui-language:en')],
            [_button(t('Отчёты: русский','Reports: Russian'),'report-language:ru'),_button(t('Отчёты: English','Reports: English'),'report-language:en')],
            [_button(t('Состояние и диагностика','Status and diagnostics'),'doctor'),_button(t('Офлайн-демо','Offline demo'),'demo-digests')],
            [_button(t('Назад','Back'),'menu')])
    if action=='settings-format' or action.startswith('article-format:'):
        from radar.preferences import get, set_format
        if action.startswith('article-format:'):set_format(app.con,action.split(':',1)[1])
        current=get(app.con,'telegram','delivery_format','auto')
        return t('Формат статьи. Для старого Telegram-клиента выберите совместимый HTML.','Article format. Choose compatible HTML for an older Telegram client.')+'\n'+current,_keyboard(
            [_button('Rich HTML + fallback','article-format:auto')],[_button(t('Совместимый HTML','Compatible HTML'),'article-format:html')],[_button(t('Назад','Back'),'settings')])
    if action == 'settings-ai':
        ai=app.ai_settings(selected)
        return (t('AI и модель. Локальная модель работает через Ollama. Скачивание новой модели требует отдельного разрешения в ./run. Cloud/BYOK настраивается командой radar provider; платный провайдер автоматически не включается.',
                  'AI and model. Local inference uses Ollama. Downloading a new model requires consent in ./run. Configure cloud/BYOK with radar provider; paid providers are never activated automatically.')+
                '\n'+ai['mode']+' · '+str(ai['model']),_keyboard(
                    [_button(t('Без AI','No AI'),'ai-choice:none')],
                    [_button('Qwen3.5 · 4B','ai-choice:4b'),_button('Qwen3.5 · 9B','ai-choice:9b')],
                    [_button(t('Назад','Back'),'settings')]))
    if action.startswith('ai-choice:'):
        choice=action.split(':',1)[1]
        if choice not in ('none','4b','9b'):raise ValueError('unsupported model choice')
        prior=app.ai_settings(selected)
        app.configure_ai(selected,mode='none' if choice=='none' else 'local',
                         model=None if choice=='none' else 'qwen3.5:'+choice,activate=choice!='none',
                         max_requests_per_day=prior['max_requests_per_day'],
                         max_estimated_usd_per_day=prior['max_estimated_usd_per_day'],
                         estimated_usd_per_request=prior['estimated_usd_per_request'])
        return _handle_bot_action(app,'settings-ai',chat_id=chat_id,selected=selected)
    if action.startswith('digest:'):
        return t('Подготовка статьи требует запущенного OpenRadar: ./run. Используются сохранённые материалы, без повторного запуска сбора.',
                 'Start OpenRadar with ./run to prepare an article from saved materials, without restarting collection.'),menu
    if action=='demo-digests':
        from radar.digest_demo import save
        daily=save(app,selected,'primary',report_language(app,selected))
        weekly=save(app,selected,'weekly',report_language(app,selected))
        return t('Демонстрации оформления. Вымышленные материалы, не текущие новости.','Presentation demonstrations. Fictional materials, not current news.'),_keyboard(
            [_button(t('Пример за день','Daily example'),f"show:{daily['report_id']}")],
            [_button(t('Пример за неделю','Weekly example'),f"show:{weekly['report_id']}")],[_button(t('Назад','Back'),'settings')])
    if action == 'radars':
        rows = [[_button(cfg['name'][:50], 'radar:' + _radar_ref(cfg['id']))] for cfg in app.list_radars()[:30]]
        return t('Выберите пресет:','Select a radar:'), _keyboard(*rows, [_button(t('Назад','Back'), 'settings')])
    if action.startswith('radar:'):
        ref = action.split(':', 1)[1]
        cfg = next((c for c in app.list_radars() if _radar_ref(c['id']) == ref), None)
        if cfg is None: raise ValueError('unknown radar')
        return cfg['name']+' · '+t('пресет выбран.','radar selected.'),menu
    if action == 'doctor':
        app.select_channels(selected)
        ai = app.ai_settings(selected)
        coverage = app.preset_coverage(selected)
        from radar.scheduler import collection_readiness
        readiness = collection_readiness(app)
        registries = coverage['registries']
        total=sum(value['total'] for value in registries.values())
        status=t(f"Состояние OpenRadar\nРадар: {app.config(selected)['name']}\nБот работает · SQLite FTS5: {app.fts5_available()}\n"
                 f"Записей справочника в пресете: {total} — специалистов {registries['people']['total']}, источников {registries['sources']['total']}, "
                 f"проектов {registries['projects']['total']}, ресурсов поиска {registries['discovery']['total']}. Это записи, не статьи.\n"
                 f"Каналы сбора: {coverage['registered_collection_channels']} в рабочем наборе, {coverage['eligible_channels']} допущено, "
                 f"{coverage['approved_channels']} одобрено; кандидатов без канала {coverage.get('candidate_publication_channels',0)}.\n"
                 f"Сбор готов: {readiness['ready']}; ожидают проверки источники: {len(readiness['blocked'])}.\n"
                 f"AI: {ai['mode']}" + (f" · {ai['model']}" if ai['model'] else '') + '\n'
                 'Сбор использует публичные бесплатные каналы без входа и платных API. Облачный AI в режиме бота требует отдельного разрешения.',
                 f"OpenRadar status\nRadar: {app.config(selected)['name']}\nBot online · SQLite FTS5: {app.fts5_available()}\n"
                 f"Preset catalog: {total} records: people {registries['people']['total']}, sources {registries['sources']['total']}, "
                 f"projects {registries['projects']['total']}, discovery resources {registries['discovery']['total']}. Records, not articles.\n"
                 f"Collection channels: {coverage['registered_collection_channels']} in working set, {coverage['eligible_channels']} eligible, "
                 f"{coverage['approved_channels']} approved; candidates without a channel {coverage.get('candidate_publication_channels',0)}.\n"
                 f"Collection ready: {readiness['ready']}; waiting sources: {len(readiness['blocked'])}.\n"
                 f"AI: {ai['mode']}" + (f" · {ai['model']}" if ai['model'] else '') + '\n'
                 'Collection uses free public channels without login or paid APIs. Cloud AI in bot mode requires separate approval.')
        latest=app.con.execute('SELECT article FROM digest_articles WHERE radar=? ORDER BY report DESC LIMIT 1',(selected,)).fetchone()
        if latest:
            issue=json.loads(latest[0])
            status+=t(
                f"\nПоследний выпуск — сбор: {issue.get('collection_status','неизвестен')}; анализ: {issue.get('editorial_status','неизвестен')}; доставка: {issue.get('delivery_status','неизвестна')}; материалов: {issue.get('material_count',0)}.",
                f"\nLatest issue — collection: {issue.get('collection_status','unknown')}; editorial: {issue.get('editorial_status','unknown')}; delivery: {issue.get('delivery_status','unknown')}; materials: {issue.get('material_count',0)}.")
        from radar.counters import glossary
        return status+'\n\n'+glossary(language), menu
    if action == 'preset-review':
        review = app.preset_review(selected)
        counts = ', '.join(f'{kind}: {count}' for kind, count in review['registry_counts'].items())
        blocked = ', '.join(f'{reason}: {count}' for reason, count in sorted(review['blocked_channels'].items()))
        text = (
            f"Approve the currently eligible sources in {app.config(selected)['name']}?\n"
            f"Preset records: {counts}.\n"
            f"Registered channels: {review['channel_count']}; eligible now: {len(review['eligible_channels'])}.\n"
            f"Publication candidates not connected: {review.get('candidate_channel_count',0)}.\n"
            f"Not activated: {blocked or 'none'}.\n"
            'This approves only validated eligible channels in this preset. It does not verify endpoint availability, '
            'grant access to restricted platforms, or bypass credentials, rate limits, cache, cooldowns or exclusions. '
            'Discovery directories remain separate from collection.'
        )
        return text, _keyboard(
            [_button('Approve eligible preset sources', 'preset-confirm:'+review['fingerprint'])],
            [_button('Cancel', 'settings')],
        )
    if action.startswith('preset-confirm:'):
        fingerprint = action.split(':', 1)[1]
        try:
            count = app.approve_preset(selected, fingerprint)
        except ValueError:
            return 'Preset sources changed or are no longer eligible. Reopen preset approval review.', menu
        return (
            f'Approved {count} eligible preset channels. This approval is saved for this preset; '
            'newly discovered or changed channels require another explicit review. '
            'Excluded, unsupported, policy-unknown and credential-required sources remain inactive. '
            'Existing request limits and cooldowns remain in force.'
        ), menu
    if action.startswith('people:'):
        data = app.people_coverage(selected)
        page = min(max(0, int(action.split(':', 1)[1])), max(0, (data['total']-1)//8))
        lines = [t('Авторы','Authors')+f" · {app.config(selected)['name']} · {page+1}",
                 t('Доступны: ','Usable: ')+f"{data['eligible_people']}/{data['total']} · "+t('одобрены: ','approved: ')+f"{data['approved_people']}/{data['total']} · "+t('проверялись: ','observed: ')+f"{data['observed_people']}/{data['total']}",
                 t('GitHub — часть технической активности, не все публикации. Одобрение ещё не означает успешный сбор.','GitHub = partial technical activity, not all posts. Approved does not mean fetched.')]
        for person in data['people'][page*8:page*8+8]:
            status_label = t('проверялся','observed') if person['observed_channels'] else t('одобрен · ожидает сбора','approved · awaiting collection') if person['approved_channels'] else t('нужно подтверждение','review needed') if person['eligible_channels'] else t('нет доступного канала','gap · no usable channel')
            lines.append(person['name'] + ' · ' + status_label)
            for channel in person['channels']:
                status = channel['collection_state'] or channel['state']
                lines.append(f"  {channel['id']} · {status}")
                if channel['error_code']:
                    lines.append(t('  Ошибка: ','  Error: ') + channel['error_code'])
                if channel['last_successful_collection_at']:
                    lines.append(t('  Успешная проверка: ','  Last success: ') + channel['last_successful_collection_at'])
                if channel['next_eligible_fetch_at']:
                    lines.append(t('  Следующая проверка (UTC): ','  Next eligible (UTC): ') + channel['next_eligible_fetch_at'])
        nav = []
        if page:
            nav.append(_button(t('Назад','Previous'), f'people:{page-1}'))
        if (page+1)*8 < data['total']:
            nav.append(_button(t('Далее','Next'), f'people:{page+1}'))
        return '\n'.join(lines), _keyboard([_button(t('Просмотреть каналы авторов','Review author channels'), 'people-review')], nav, [_button(t('Настройки','Settings'), 'settings')])
    if action == 'people-review':
        review = app.people_review(selected)
        if not review['channels']:
            return 'No eligible reviewed author channels for this radar.', menu
        names = {p['id']: p['name'] for p in app.people_coverage(selected)['people']}
        lines = [t('Подтвердить каналы авторов?','Approve author channels?')+f" · {len(review['channels'])} · {app.config(selected)['name']}",
                 t('Оригинальные авторские публикации. Покрытие частичное; X и GitHub events не собираются для газеты.',review['scope']),
                 t('Без ключей и оплаты. Блоги и публичный Bluesky используют кэш, квоты провайдеров и cooldown. Для лент сначала проверяется robots.txt.','No credentials or payment. Author feeds and public Bluesky use cache, provider budgets and cooldowns. Feeds: robots check first.')]
        for plan in review['channels']:
            lines.extend([', '.join(names.get(i[7:], i) for i in plan['author_record_ids']), plan['endpoint']])
        lines.append(t('Подтверждение относится только к этому списку. Открытие списка не запускает сбор.','Confirm only after reviewing this exact list. No collection is started by opening this review.'))
        return '\n'.join(lines), _keyboard([_button(t('Подтвердить каналы авторов','Confirm author channels'), 'people-confirm:'+review['fingerprint'])], [_button(t('Отмена','Cancel'), 'people:0')])
    if action.startswith('people-confirm:'):
        try:
            count = app.approve_people(selected, action.split(':', 1)[1])
        except ValueError:
            return 'Author channels changed or belong to another radar. Reopen the author review.', menu
        return (f'Approved {count} new author channels. Background collection will check them in rotation. '
                'Existing limits, waits and cooldowns remain. See Authors for actual coverage.'), menu
    if action == 'latest':
        return _saved_news(app,selected,action,menu)
    if action == 'history' or action.startswith('show:'):
        rows = app.history(radar=selected)[:8]
        if action == 'history':
            status_lines=[]
            for row in rows:
                article=app.con.execute('SELECT article FROM digest_articles WHERE report=?',(row['id'],)).fetchone()
                data=json.loads(article[0]) if article else None
                row['demo']=bool(data and data.get('fixture'))
                if data:
                    delivery=data.get('delivery_status','not_attempted')
                    c=data.get('collection_status','not_run');e=data.get('editorial_status','not_run')
                    c_labels={'complete':t('проверен','complete'),'partial':t('частичный','partial'),'not_run':t('не запускался','not run')}
                    e_labels={'complete':t('проверен','complete'),'partial':t('неполный','partial'),'failed':t('ошибка','failed'),'not_run':t('не запускался','not run')}
                    d_labels={'confirmed':t('подтверждена','confirmed'),'unknown':t('не подтверждена','unknown'),
                              'failed':t('ошибка','failed'),'cancelled':t('отменена','cancelled'),
                              'not_attempted':t('не отправлялась','not attempted')}
                    status_line=t(f"#{row['id']}: сбор {c_labels.get(c,'неизвестен')}; анализ {e_labels.get(e,'неизвестен')}; доставка {d_labels.get(delivery,'неизвестна')}.",
                                  f"#{row['id']}: collection {c_labels.get(c,'unknown')}; editorial {e_labels.get(e,'unknown')}; delivery {d_labels.get(delivery,'unknown')}.")
                    status_lines.append(status_line)
            title=t('История отчётов (демо помечены отдельно):','Recent reports (demos are labeled):') if rows else t('Сохранённых отчётов пока нет.','No saved reports yet.')
            if status_lines:title+='\n'+'\n'.join(status_lines)
            return title, _keyboard(
                *[[_button(('DEMO · ' if r['demo'] else '')+f"#{r['id']} · {r['radar']} · {r['created_at'][:10]}", f"show:{r['id']}")] for r in rows], [_button(t('Назад','Back'), 'menu')])
        rid = report_id if report_id is not None else int(action.split(':', 1)[1])
        article=app.con.execute('SELECT article FROM digest_articles WHERE report=? AND radar=?',(rid,selected)).fetchone()
        if article:
            return json.loads(article[0])['markdown'],menu
        row = app.con.execute('SELECT markdown FROM reports JOIN report_runs ON reports.id=report_runs.report WHERE reports.id=? AND report_runs.radar=?', (rid, selected)).fetchone()
        return (f'Report #{rid}\n' + _brief(row[0]) if row else 'Report not found.'), menu
    if action.startswith('sources:'):
        app.select_channels(selected)
        from radar.channels import publication_channel
        items = sorted((i,p) for i,p in app.plans.items() if publication_channel(selected,p)); approved = app.approved()
        page = min(max(0, int(action.split(':', 1)[1])), max(0, (len(items)-1)//6))
        from radar.counters import glossary
        lines = [f"Radar: {app.config(selected)['name']}\nReviewed sources · page {page+1}\nON = approved, not necessarily checked.\n\n{glossary(language)}"]; buttons = []
        for ident, plan in items[page*6:page*6+6]:
            on = ident in approved
            lines.append(f"{'ON' if on else 'OFF'} · {ident} · {plan['access']}")
            if plan['access'] == 'public_allowed':
                buttons.append([_button(('Disable ' if on else 'Review ') + ident, ('off:' if on else 'review:') + _source_ref(ident, plan, selected))])
        nav = []
        if page: nav.append(_button('Previous', f'sources:{page-1}'))
        if (page+1)*6 < len(items): nav.append(_button('Next', f'sources:{page+1}'))
        nav.append(_button('Menu', 'menu'))
        buttons.append([_button('👥 Author coverage / group review', 'people:0')])
        return '\n'.join(lines), _keyboard(*buttons, nav)
    if action.startswith(('review:', 'confirm:', 'off:', 'approve:', 'disable:')):
        kind, ref = action.split(':', 1); app.select_channels(selected)
        # Old approval buttons may only open a review, never activate directly.
        if kind in ('approve', 'disable'):
            ident = ref if ref in app.plans and (kind == 'approve' or selected == 'ai-engineering') else None
            kind = 'review' if kind == 'approve' else 'off'
        else:
            ident = next((i for i,p in app.plans.items() if _source_ref(i,p,selected) == ref), None)
        if ident is None: return 'Source changed or unknown. Reopen Sources.', menu
        plan = app.plans[ident]
        from radar.channels import publication_channel
        if kind in ('review','confirm') and not publication_channel(selected,plan):
            return 'Source has no exact successful publication check. It is outside the daily source set.', menu
        if kind == 'review':
            if plan['access'] != 'public_allowed': return 'Source is not eligible for activation.', menu
            linked_scope=(t('\nТакже читать явно связанные статьи только в путях: ','\nAlso read explicitly linked articles only under: ')+', '.join(plan['article_paths'])) if plan.get('article_paths') else ''
            return (f"Approve this public source?\nRadar: {app.config(selected)['name']}\n{ident}\n{plan['endpoint']}{linked_scope}\nNo credentials or payment. Existing request limits and source rules still apply.",
                    _keyboard([_button('Confirm approval', 'confirm:'+_source_ref(ident,plan,selected))], [_button('Cancel', 'sources:0')]))
        if kind == 'confirm':
            if ident not in app.approved(): app.approve(ident)
            return f'Approved {ident}. One background update will start automatically; no restart needed.', menu
        app.disable(ident); return f'Disabled {ident}.', menu
    if action in ('run:ai-engineering', 'catch-up', 'weekly') or action.startswith('custom:'):
        ident = selected
        if action.startswith('custom:'):
            ref = action.split(':', 1)[1]
            cfg = next((c for c in app.list_radars() if _radar_ref(c['id']) == ref), None)
            if cfg is None: raise ValueError('unknown radar')
            ident = cfg['id']
        return _saved_news(app, ident, action, menu)
    if action == 'run_fixtures:ai-engineering':
        ident = selected
        app.select_channels(ident)
        # Existing application keeps persistent request budgets. Each bot run gets a fresh
        # collector session, even when a test injects a single Application instance.
        import uuid
        app.run_id = str(uuid.uuid4()); app.started = time.monotonic(); app.bytes = 0; app.stopped_services.clear(); app._details.clear()
        res = app.run(ident, fixtures=True, idempotency_key=action_id)
        return f"Report #{res['report_id']}\n" + _brief(res['report']), menu
    return 'Unknown action. Use the menu buttons.', menu


def run_telegram_bot(app, *, token, allowed_chat_id, allowed_user_id, transport=None,
                     max_polls=None, poll_timeout=20, action_lock=None, resolve_ai=None, ai_context=None,
                     sleep=time.sleep, clock=time.time, on_status=None, collection=None):
    """Private polling; background collection never blocks callback acknowledgements."""
    chat_allow, user_allow = str(allowed_chat_id).strip(), str(allowed_user_id).strip()
    if not re.fullmatch(r'-?[1-9][0-9]{0,19}', chat_allow) or not re.fullmatch(r'[1-9][0-9]{0,19}', user_allow):
        raise ValueError('valid explicit chat and user IDs required')
    if not 1 <= poll_timeout <= 50 or (max_polls is not None and max_polls < 1):
        raise ValueError('invalid polling bounds')
    bot_id = token.split(':',1)[0] if token else ''
    if not re.fullmatch(r'[0-9]{5,}:[A-Za-z0-9_-]{10,}', token or ''):
        raise ValueError('Telegram token missing or invalid')
    with app.con:
        app.con.execute('CREATE TABLE IF NOT EXISTS telegram_updates (bot TEXT, id INTEGER, seen REAL, PRIMARY KEY(bot,id))')
        # The inbox and cursor commit together so Telegram cannot acknowledge an
        # update that has not been retained for crash recovery.
        app.con.execute('CREATE TABLE IF NOT EXISTS telegram_poll_state (bot TEXT PRIMARY KEY, offset INTEGER NOT NULL)')
        app.con.execute('CREATE TABLE IF NOT EXISTS telegram_inbox ('
                        'bot TEXT NOT NULL, id INTEGER NOT NULL, payload TEXT, was_busy INTEGER NOT NULL, '
                        'state TEXT NOT NULL, updated REAL NOT NULL, PRIMARY KEY(bot,id))')
        app.con.execute('CREATE TABLE IF NOT EXISTS background_action_receipts '
                        '(action_id TEXT PRIMARY KEY, applied REAL NOT NULL)')
        app.con.execute('CREATE TABLE IF NOT EXISTS telegram_radars (bot TEXT, chat TEXT, radar TEXT NOT NULL REFERENCES radars(id), PRIMARY KEY(bot,chat))')
        cutoff=clock()-172800
        app.con.execute('INSERT OR IGNORE INTO telegram_updates SELECT bot,id,updated FROM telegram_inbox WHERE state IN (\'sending\',\'unknown\')')
        app.con.execute("UPDATE telegram_inbox SET state='unknown',payload=NULL,updated=? WHERE state='sending'",(clock(),))
        app.con.execute("DELETE FROM telegram_inbox WHERE state IN ('done','unknown') AND updated<?",(cutoff,))
    from radar.telegram_progress import ProgressPanel
    panel = ProgressPanel(collection,token,chat_allow,transport=transport,clock=clock) if collection else None
    with app.con:
        row = app.con.execute('SELECT offset FROM telegram_poll_state WHERE bot=?', (bot_id,)).fetchone()
        offset = row[0] if row else 0
    polls = processed = failures = 0
    last_busy_reply = float('-inf')
    last_news_reads = {}
    drain_busy_backlog = False

    def finish_update(uid, state='done'):
        action_id=f'telegram:{bot_id}:{uid}'
        with app.con:
            app.con.execute('INSERT OR IGNORE INTO telegram_updates VALUES (?,?,?)',(bot_id,uid,clock()))
            app.con.execute('UPDATE telegram_inbox SET state=?,payload=NULL,updated=? WHERE bot=? AND id=?',
                            (state,clock(),bot_id,uid))
            app.con.execute('DELETE FROM background_action_receipts WHERE action_id=?',(action_id,))

    def mark_sending(uid):
        with app.con:
            app.con.execute("UPDATE telegram_inbox SET state='sending',updated=? WHERE bot=? AND id=? AND state='pending'",
                            (clock(),bot_id,uid))

    while max_polls is None or polls < max_polls:
        cutoff=clock()-172800
        with app.con:
            pending_rows=app.con.execute("SELECT id,payload,was_busy FROM telegram_inbox WHERE bot=? AND state='pending' ORDER BY id LIMIT 20",
                                         (bot_id,)).fetchall()
        recovered_ids={row[0] for row in pending_rows}
        busy_poll=bool(collection and (collection.busy or drain_busy_backlog or panel.pending_delivery))
        if not pending_rows:
            if collection:
                # Recover accepted actions before starting a new scheduled batch.
                panel.refresh(hold_busy=drain_busy_backlog)
                if not drain_busy_backlog and not panel.pending_delivery and collection.tick():
                    drain_busy_backlog=True
                    last_news_reads.clear()
                panel.refresh(hold_busy=drain_busy_backlog)
                if on_status: on_status(panel.status_line())
            busy_poll=bool(collection and (collection.busy or drain_busy_backlog or panel.pending_delivery))
            polls+=1
            try:
                wait=(0 if drain_busy_backlog and not collection.busy else min(poll_timeout,2)) if busy_poll else poll_timeout
                if collection and hasattr(collection,'delivery_poll_wait'):
                    wait=collection.delivery_poll_wait(wait)
                received=_tg_api(token,'getUpdates',{'offset':offset,'timeout':wait,'limit':20,
                    'allowed_updates':['message','callback_query']},timeout=wait+10,transport=transport) or []
                if not isinstance(received,list): raise TelegramError()
                failures=0
                valid_ids=[u['update_id'] for u in received[:20]
                           if isinstance(u,dict) and type(u.get('update_id')) is int and u['update_id']>=offset]
                next_offset=max(valid_ids)+1 if valid_ids else offset
                with app.con:
                    app.con.execute('DELETE FROM telegram_updates WHERE seen<?',(cutoff,))
                    app.con.execute("DELETE FROM telegram_inbox WHERE state IN ('done','unknown') AND updated<?",(cutoff,))
                    for upd in received[:20]:
                        if not isinstance(upd,dict) or type(upd.get('update_id')) is not int or upd['update_id']<offset:
                            continue
                        uid=upd['update_id']
                        cb=upd.get('callback_query')
                        is_callback=isinstance(cb,dict)
                        msg=cb.get('message') if is_callback else upd.get('message')
                        if not isinstance(msg,dict): continue
                        sender=cb.get('from',{}) if is_callback else msg.get('from',{})
                        chat=msg.get('chat',{})
                        if not isinstance(sender,dict) or not isinstance(chat,dict): continue
                        if str(sender.get('id',''))!=user_allow or str(chat.get('id',''))!=chat_allow:
                            continue
                        if chat.get('type','private')!='private': continue
                        if is_callback:
                            saved={'update_id':uid,'callback_query':{'id':str(cb.get('id','')),
                                'data':str(cb.get('data',''))[:64],'from':{'id':sender.get('id')},
                                'message':{'chat':{'id':chat.get('id'),'type':chat.get('type','private')}}}}
                        else:
                            saved={'update_id':uid,'message':{'text':_bounded_telegram_text(msg.get('text','')),
                                'from':{'id':sender.get('id')},
                                'chat':{'id':chat.get('id'),'type':chat.get('type','private')}}}
                        if app.con.execute('SELECT 1 FROM telegram_updates WHERE bot=? AND id=?',(bot_id,uid)).fetchone():
                            continue
                        app.con.execute('INSERT OR IGNORE INTO telegram_inbox VALUES (?,?,?,?,?,?)',
                                        (bot_id,uid,json.dumps(saved,separators=(',',':')),
                                         int(busy_poll or bool(collection and collection.busy)),'pending',clock()))
                    if valid_ids:
                        app.con.execute('INSERT INTO telegram_poll_state(bot,offset) VALUES (?,?) '
                            'ON CONFLICT(bot) DO UPDATE SET offset=MAX(offset,excluded.offset)',(bot_id,next_offset))
                offset=next_offset
                with app.con:
                    pending_rows=app.con.execute("SELECT id,payload,was_busy FROM telegram_inbox WHERE bot=? AND state='pending' ORDER BY id LIMIT 20",
                                                 (bot_id,)).fetchall()
                recovered_ids=set()
                if panel: panel.refresh(hold_busy=drain_busy_backlog)
                if not received and (max_polls is None or polls<max_polls): sleep(1)
                if collection and wait==0 and not received and not collection.busy:
                    drain_busy_backlog=False
                if panel: panel.refresh(hold_busy=drain_busy_backlog)
                if on_status: on_status(panel.status_line() if panel else 'polling')
            except TelegramError as exc:
                if exc.status in (400,401,403,404,409): raise
                failures+=1
                delay=max(exc.retry_after,min(60,2**min(failures,6)))
                if on_status: on_status('waiting after Telegram API failure')
                if max_polls is None or polls<max_polls: sleep(delay)
                continue
        updates=[json.loads(row[1]) for row in pending_rows if row[1]]
        was_busy_by_id={row[0]:bool(row[2]) for row in pending_rows}
        for upd in updates[:20]:
            if not isinstance(upd, dict) or type(upd.get('update_id')) is not int: continue
            uid = upd['update_id']
            action_id=f'telegram:{bot_id}:{uid}'
            cb = upd.get('callback_query'); msg = cb.get('message') if isinstance(cb,dict) else upd.get('message')
            if not isinstance(msg,dict):
                finish_update(uid,'unknown');continue
            sender = cb.get('from',{}) if isinstance(cb,dict) else msg.get('from',{})
            chat = msg.get('chat',{})
            busy = was_busy_by_id.get(uid,False) or busy_poll or drain_busy_backlog or bool(collection and collection.busy)
            read_key = None
            if isinstance(cb,dict):
                action = str(cb.get('data','menu'))[:64]
                if not busy: read_key = _news_read_key(app,action,bot_id,chat_allow)
                duplicate = read_key is not None and 0<=clock()-last_news_reads.get(read_key,float('-inf'))<3
                acknowledgement = {'callback_query_id':cb.get('id','')}
                cancelled = action=='cancel-task' and collection is not None
                if cancelled:
                    collection.cancel(action_id=action_id)
                from radar.preferences import ui_language, label
                ui=ui_language(app)
                if busy:
                    notice = (label(ui,'Задача уже выполняется. Сообщу о готовности.','Collection is already running. We will notify you when ready.') if collection and collection.busy else
                              label(ui,'Завершаю задачу и убираю повторные нажатия. Подождите.','Finishing the background update; clearing queued button presses. Please wait.'))
                    acknowledgement.update(text=notice,show_alert=False)
                elif duplicate:
                    acknowledgement.update(text=label(ui,'Этот результат уже показан выше.','This saved result is already shown above.'),show_alert=False)
                elif action.startswith('digest:'):
                    from radar.preferences import ui_language, label
                    acknowledgement.update(text=label(ui_language(app),'Готовлю дайджест…','Preparing your digest…'),show_alert=False)
                try: _tg_api(token,'answerCallbackQuery',acknowledgement,timeout=10,transport=transport)
                except TelegramError as exc:
                    if exc.status == 429: sleep(max(1,exc.retry_after))
                    elif exc.status == 400 and uid not in recovered_ids:
                        # A newly received expired callback is stale. A callback
                        # already admitted to the durable inbox must still resume.
                        finish_update(uid,'unknown')
                        continue
                if busy or cancelled:
                    finish_update(uid)
                    continue  # Persistently consumed; never queue it for later.
                if duplicate:
                    finish_update(uid)
                    continue
            else:
                if busy:
                    if clock()-last_busy_reply >= 5:
                        last_busy_reply=clock()
                        from radar.preferences import ui_language,label
                        mark_sending(uid)
                        try:
                            _send_chunks(token,chat_allow,label(ui_language(app),'⏳ Задача уже выполняется. Сообщу о готовности.','⏳ Collection is already running. We will notify you when ready.'),transport=transport)
                            finish_update(uid)
                        except TelegramError:
                            finish_update(uid,'unknown')
                    else:
                        finish_update(uid)
                    continue
                command = str(msg.get('text','')).strip().split(maxsplit=1)
                action = {'/doctor':'doctor','/status':'doctor','/history':'history','/sources':'sources:0','/approve_all':'preset-review','/approve-all':'preset-review','/demo':'run_fixtures:ai-engineering','/run':'run:ai-engineering','/today':'digest:day','/latest':'latest','/weekly':'digest:week','/radars':'radars','/settings':'settings'}.get(command[0].split('@')[0] if command else '', 'menu')
                read_key = _news_read_key(app,action,bot_id,chat_allow)
                if read_key is not None and 0<=clock()-last_news_reads.get(read_key,float('-inf'))<3:
                    finish_update(uid)
                    continue
            try:
                history_report_id = None
                try:
                    # The worker acquires RunLock itself. Starting it while the
                    # polling thread holds the same lock races into Deferred.
                    with (action_lock() if action_lock and not action.startswith('digest:') else nullcontext()):
                        selected_row = app.con.execute('SELECT radar FROM telegram_radars JOIN radars ON radars.id=telegram_radars.radar WHERE bot=? AND chat=?', (bot_id, chat_allow)).fetchone()
                        selected = selected_row[0] if selected_row else 'ai-engineering'
                        if action.startswith('radar:'):
                            ref = action.split(':', 1)[1]
                            cfg = next((c for c in app.list_radars() if _radar_ref(c['id']) == ref), None)
                            if cfg is not None:
                                selected = cfg['id']
                                with app.con:
                                    app.con.execute('INSERT INTO telegram_radars VALUES (?,?,?) ON CONFLICT(bot,chat) DO UPDATE SET radar=excluded.radar', (bot_id, chat_allow, selected))
                        if action.startswith('show:'):
                            history_report_id = int(action.split(':',1)[1])
                            if history_report_id < 1: raise ValueError('invalid report id')
                        if action in ('digest:day','digest:week') and collection:
                            from radar.preferences import report_language
                            started=collection.request_digest(selected,'weekly' if action=='digest:week' else 'primary',
                                language=report_language(app,selected),request_id=action_id)
                            if started:
                                drain_busy_backlog=True
                                text,markup=None,None
                            else:
                                from radar.preferences import ui_language,label
                                text=label(ui_language(app),
                                    'Дайджест не запущен: другая задача уже выполняется или завершается. Нажмите период после её завершения.',
                                    'Digest did not start: another task is running or finalizing. Choose a period after it finishes.')
                                markup=_main_keyboard(ui_language(app))
                        else:
                            text, markup = _handle_bot_action(app,action,chat_id=chat_allow,resolve_ai=resolve_ai,
                                ai_context=ai_context,selected=selected,report_id=history_report_id,action_id=action_id)
                except (ValueError, KeyError, IndexError, OSError, sqlite3.Error) as exc:
                    text, markup = 'Action could not complete. Check local configuration or try again. No limits were bypassed.', _main_keyboard()
                except Exception as exc:
                    # Import lazily to avoid an application/delivery import cycle.
                    from radar.governor import Deferred
                    if not isinstance(exc, Deferred): raise
                    text, markup = 'Another Radar operation is running. Try again when it finishes.', _main_keyboard()
                if text is None:
                    if panel:panel.refresh(hold_busy=True)
                elif history_report_id is not None and app.con.execute('SELECT 1 FROM digest_articles WHERE report=? AND radar=?',(history_report_id,selected)).fetchone():
                    from radar.article_delivery import send_article
                    from radar.preferences import get
                    mark_sending(uid)
                    send_article(app,history_report_id,token,chat_allow,transport=transport,reply_markup=markup,
                                 delivery_id='history:'+str(uid),force_html=get(app.con,'telegram','delivery_format','auto')=='html')
                else:
                    mark_sending(uid)
                    _send_chunks(token,chat_allow,text,reply_markup=markup,transport=transport)
                finish_update(uid)
                if read_key is not None: last_news_reads[read_key]=clock()
                processed += 1
            except TelegramError as exc:
                finish_update(uid,'unknown')
                if exc.status in (401,403,404,409): raise
                if exc.status == 429: sleep(max(1,exc.retry_after))
                # Delivery outcome is uncertain; do not resend automatically.
                if on_status: on_status('Telegram response not confirmed; action not replayed')
    return {'polls':polls,'processed':processed,'offset':offset}
