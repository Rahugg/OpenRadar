"""Durable private rich delivery; fallback only after an explicit API rejection."""
import json

from radar.articles import article_is_partial, html_chunks, render_html


def enqueue(con, job, report, chat):
    """Called inside the report transaction, before the worker emits anything."""
    con.execute('INSERT INTO digest_delivery_outbox VALUES (?,?,?,?) ON CONFLICT(job) DO NOTHING',
                (job, report, None if chat is None else str(chat), 'unsent'))


def unsent(app, chat):
    rows = app.con.execute('''SELECT o.job,o.report,a.radar,a.article FROM digest_delivery_outbox o
                             JOIN digest_articles a ON a.report=o.report
                             WHERE o.chat=? AND o.status='unsent' ORDER BY o.report''', (str(chat),)).fetchall()
    return [{'kind':'digest','status':'completed','delivery_id':job,'report_id':report,'radar':radar,
             'partial':article_is_partial(data:=json.loads(article)),
             'collection_status':data.get('collection_status','not_run'),
             'editorial_status':data.get('editorial_status','not_run'),
             'delivery_status':'not_attempted','material_count':data.get('material_count'),
             'story_units':data.get('analysis',{}).get('story_units'),
             'source_parts':data.get('analysis',{}).get('source_parts'),
             'attempts_total':data.get('analysis',{}).get('attempts_total'),
             'attempt_limit':data.get('analysis',{}).get('attempt_limit')}
            for job, report, radar, article in rows]


def has_unsent(app, chat):
    return app.con.execute('SELECT 1 FROM digest_delivery_outbox WHERE chat=? AND status=? LIMIT 1',
                           (str(chat),'unsent')).fetchone() is not None


def handoff_state(app, job, report, chat):
    row = app.con.execute('SELECT status FROM digest_delivery_outbox WHERE job=? AND report=? AND chat=?',
                          (job,report,str(chat))).fetchone()
    return row[0] if row else None


def _persist_delivery_status(con, report, status):
    article_row=con.execute('SELECT article FROM digest_articles WHERE report=?',(report,)).fetchone()
    if not article_row:
        return
    article=json.loads(article_row[0])
    if article.get('delivery_status')==status:
        return
    article['delivery_status']=status
    from radar.articles import render_markdown
    article['markdown']=render_markdown(article)
    con.execute('UPDATE digest_articles SET article=? WHERE report=?',
                (json.dumps(article,ensure_ascii=False),report))
    con.execute('UPDATE reports SET markdown=? WHERE id=?',(article['markdown'],report))


def settle(app, job, chat, status):
    if status not in ('confirmed','unknown','failed','cancelled','pending'):
        raise ValueError('invalid digest delivery status')
    with app.con:
        app.con.execute('BEGIN IMMEDIATE')
        row=app.con.execute('SELECT report,status FROM digest_delivery_outbox WHERE job=? AND chat=?',
                            (job,str(chat))).fetchone()
        if row is None:
            return None
        report,old_status=row
        if old_status=='unsent':
            app.con.execute('UPDATE digest_delivery_outbox SET status=? WHERE job=? AND chat=? AND status=?',
                            (status,job,str(chat),'unsent'))
            outbox_status=status
        else:
            outbox_status=old_status
        delivery_status='unknown' if outbox_status=='pending' else outbox_status
        if delivery_status in ('confirmed','unknown','failed','cancelled'):
            _persist_delivery_status(app.con,report,delivery_status)
        return delivery_status


def send_article(app, report_id, token, chat_id, *, transport=None, reply_markup=None, delivery_id=None,
                 force_html=False, from_outbox=False):
    from radar.delivery import _tg_api, TelegramError
    row=app.con.execute('SELECT article FROM digest_articles WHERE report=?',(report_id,)).fetchone()
    if not row:
        raise ValueError('unknown digest article')
    article=json.loads(row[0]);chat_id=str(chat_id)
    ledger_chat=chat_id if delivery_id is None else chat_id+':'+str(delivery_id)

    def recorded_parts():
        return dict(app.con.execute('SELECT part,status FROM article_delivery WHERE report=? AND chat=?',
                                    (report_id,ledger_chat)))

    def stopped(parts):
        statuses=parts.values()
        if 'unknown' in statuses:
            return 'unknown'
        if 'pending' in statuses:
            return 'pending'
        if parts.get(-1)=='confirmed':
            return 'confirmed'
        return None

    def send(part,method,payload):
        with app.con:
            app.con.execute('BEGIN IMMEDIATE')
            if from_outbox and handoff_state(app,delivery_id,report_id,chat_id)!='unsent':
                return 'denied'
            parts=recorded_parts()
            blocked=stopped(parts)
            if blocked:
                return blocked
            if part==-1 and (parts.get(-1)=='unsupported' or any(index>=0 for index in parts)):
                return 'use_html'
            if parts.get(part)=='confirmed':
                return 'confirmed'
            app.con.execute('INSERT OR REPLACE INTO article_delivery VALUES (?,?,?,?,?,NULL)',
                            (report_id,ledger_chat,part,'pending',method))
        try:
            result=_tg_api(token,method,{'chat_id':chat_id,**payload},transport=transport)
            if not isinstance(result,dict) or type(result.get('message_id')) is not int:
                raise TelegramError()  # API result is ambiguous, never replay.
        except TelegramError as exc:
            # Only an explicit client rejection proves that nothing was sent.
            status='rejected' if exc.status in (400,401,403,404,429) else 'unknown'
            with app.con:
                app.con.execute('UPDATE article_delivery SET status=? WHERE report=? AND chat=? AND part=?',
                                (status,report_id,ledger_chat,part))
            raise
        with app.con:
            app.con.execute('UPDATE article_delivery SET status="confirmed",message_id=? WHERE report=? AND chat=? AND part=?',
                            (result['message_id'],report_id,ledger_chat,part))
        return 'confirmed'

    parts=recorded_parts()
    blocked=stopped(parts)
    if blocked:
        return blocked
    rich=render_html(article)
    fallback=force_html or parts.get(-1)=='unsupported' or any(index>=0 for index in parts) or len(rich.encode('utf-8'))>32768
    if not fallback:
        try:
            status=send(-1,'sendRichMessage',{'rich_message':{'html':rich},'reply_markup':reply_markup or {'inline_keyboard':[]}})
            if status!='use_html':
                return status
        except TelegramError as exc:
            if exc.status not in (400,404):
                raise
            with app.con:
                app.con.execute('UPDATE article_delivery SET status="unsupported" WHERE report=? AND chat=? AND part=-1',(report_id,ledger_chat))
    chunks=html_chunks(article)
    for index,chunk in enumerate(chunks):
        status=send(index,'sendMessage',{'text':chunk,'parse_mode':'HTML','disable_web_page_preview':True,
                    **({'reply_markup':reply_markup} if index==len(chunks)-1 and reply_markup else {})})
        if status!='confirmed':
            return status  # Do not send later fragments after uncertain delivery.
    return 'confirmed'
