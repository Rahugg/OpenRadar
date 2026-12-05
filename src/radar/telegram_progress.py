"""One edited progress message, Telegram calls owned by the polling thread."""


def _digest_completion_text(outcome, language):
    from radar.counters import count_label
    ru=language=='ru'
    collection={'complete':'проверен' if ru else 'complete',
                'partial':'частичный' if ru else 'partial',
                'not_run':'не запускался' if ru else 'not run'}
    editorial={'complete':'проверен' if ru else 'complete',
               'partial':'неполный' if ru else 'partial',
               'failed':'ошибка' if ru else 'failed',
               'not_run':'не запускался' if ru else 'not run'}
    delivery={'confirmed':'подтверждена' if ru else 'confirmed',
              'unknown':'не подтверждена; повтора не будет' if ru else 'unknown; no resend',
              'failed':'не доставлена' if ru else 'failed',
              'cancelled':'отменена' if ru else 'cancelled',
              'not_attempted':'не отправлялась' if ru else 'not attempted'}
    c=collection.get(outcome.get('collection_status'),'неизвестен' if ru else 'unknown')
    e=editorial.get(outcome.get('editorial_status'),'неизвестен' if ru else 'unknown')
    d=delivery.get(outcome.get('delivery_status'),'неизвестна' if ru else 'unknown')
    text=(f'Выпуск сохранён. Сбор: {c}; редакционный анализ: {e}; доставка: {d}.' if ru else
          f'Issue saved. Collection: {c}; editorial analysis: {e}; delivery: {d}.')
    names=('materials','story_units','source_fragments','model_attempts')
    fields=('material_count','story_units','source_parts','attempts_total')
    values=[]
    for name,field in zip(names,fields,strict=True):
        value=outcome.get(field)
        if value is None:continue
        label=count_label(name,language)
        if name=='model_attempts' and outcome.get('attempt_limit') is not None:
            rendered=f'{label} {value}/{outcome["attempt_limit"]}'
        else:
            rendered=f'{label} {value}'
        values.append(rendered)
    if values:
        text+='\n'+('; '.join(values) if ru else '; '.join(values))
    return text


def _deadline(event,app):
    if event.get('next_at') is None:return None
    from datetime import datetime,timezone
    from zoneinfo import ZoneInfo
    try:
        stamp=datetime.fromtimestamp(event['next_at'],timezone.utc)
        zone=app.config(event.get('radar','ai-engineering'))['timezone'] if app is not None else 'auto'
        return (stamp.astimezone() if zone=='auto' else stamp.astimezone(ZoneInfo(zone))).strftime('%d.%m.%Y %H:%M %Z')
    except (ValueError,TypeError,OverflowError,KeyError):return None


def _waiting_text(event,app,language):
    ru=language=='ru'
    incomplete=event.get('stage')=='incomplete' or event.get('reason')=='incomplete'
    lines=[('⚠️ Дайджест не завершён: требуется проверка источников.' if ru else '⚠️ Digest incomplete: source review required.') if incomplete else
           ('⏳ Дайджест ожидает разрешённой проверки источников.' if ru else '⏳ Digest is waiting for a permitted source check.')]
    if event.get('reason_code')=='analysis_pause':
        lines=['🧠 Продолжаю локальный анализ небольшими проходами; готовые части сохранены.' if ru else '🧠 Continuing local analysis in bounded passes; completed parts are saved.']
    reasons={
        'cache_ttl':('интервал повторной проверки (кэш)','cache refresh interval'),
        'source_backoff':('пауза после ошибки источника','source failure backoff'),
        'service_cooldown':('пауза сервиса','service cooldown'),
        'installation_day_budget':('суточный бюджет приложения','installation daily budget'),
        'service_day_budget':('суточный бюджет сервиса','service daily budget'),
        'service_hour_budget':('часовой бюджет сервиса','service hourly budget'),
        'service_pacing':('интервал между запросами','request pacing'),
        'run_budget':('исчерпан бюджет задачи','job request budget exhausted'),
        'invalid_source_payload':('лента не прошла проверку формата; требуется пересмотр','feed failed format validation; review required'),
        'unexpected_content_type':('сервер вернул неподходящий тип содержимого','server returned an unsupported content type'),
        'stale':('адрес или формат требует пересмотра','endpoint or format requires review'),
        'restricted':('доступ ограничен; требуется пересмотр','access restricted; review required'),
    }
    for source in event.get('sources',[])[:6]:
        reason=reasons.get(source.get('reason'),('проверьте состояние источника','check source status'))[0 if ru else 1]
        code=source.get('error_code')
        if code in ('invalid_source_payload','unexpected_content_type','endpoint_not_found','endpoint_gone',
                    'robots_denial','robots_requires_review','robots_invalid','access_denied','authentication_required',
                    'legal_restriction','http_server_failure','request_timeout','dns_failure','tls_failure'):
            reason+=' ['+code+']'
        lines.append(str(source['source'])+': '+reason+'.')
    until=_deadline(event,app)
    if until:
        lines.append(('Продолжу автоматически после ' if ru else 'Will resume automatically after ')+until+('. Оставьте OpenRadar запущенным.' if ru else '. Keep OpenRadar running.'))
    elif incomplete:
        lines.append('Сохранённые выпуски доступны в истории. Новый выпуск — после проверки источников.' if ru else 'Saved editions remain in History. Review sources before starting another issue.')
    return '\n'.join(lines)


class ProgressPanel:
    def __init__(self, collection, token, chat_id, *, transport, clock):
        self.collection, self.token, self.chat_id = collection, token, chat_id
        self.transport, self.clock = transport, clock
        self.message_id = None
        self.attempted = False
        self.pending = None
        self.last_text = None
        self.next_edit = 0
        self.retry_until = 0
        self.delivered = set()
        self.delivery_states = {}
        self.analysis_estimate = None
        if hasattr(collection,'delivery_chat') and collection.delivery_chat is None:
            collection.delivery_chat = str(chat_id).strip()

    @property
    def pending_delivery(self):
        from radar.article_delivery import has_unsent
        app=getattr(self.collection,'app',None)
        return app is not None and has_unsent(app,self.chat_id)

    def _failure_detail(self, event, language='en'):
        codes={
            'model_invalid_json':('Модель вернула некорректный JSON.','Model returned invalid JSON.'),
            'model_no_validated_stories':('Не удалось проверить ни одного раздела. Материалы сохранены.','No story passed validation. Collected materials are saved.'),
            'model_no_eligible_materials':('За выбранный период нет подходящих материалов.','No eligible collected material in this period.'),
            'model_output_limit':('Ответ модели обрезан лимитом генерации.','Model output reached its generation limit.'),
            'model_context_limit':('Материал не поместился в контекст модели.','Editorial input exceeded model context.'),
            'model_grounding_rejected':('Ответ модели отклонён проверкой цитат или фактов.','Model output failed evidence validation.'),
            'model_language_rejected':('Модель не подготовила ответ на выбранном языке.','Model output failed language validation.'),
            'model_output_invalid':('Ответ модели не соответствует редакционному формату.','Model output failed editorial format validation.'),
            'local_inference_unavailable':('Локальная модель не ответила или соединение прервалось.','Local inference unavailable or interrupted.'),
            'local_model_verification_failed':('Не пройдена проверка локальной модели.','Local model verification failed.'),
            'edition_approval_changed':('После начала выпуска изменилось одобрение каналов.','Channel approval changed after the edition started.'),
            'edition_settings_changed':('После начала выпуска изменились настройки радара или модели.','Radar or model settings changed after the edition started.'),
            'edition_model_profile_mismatch':('Модель или профиль выпуска изменились.','The model or edition profile changed.'),
            'edition_deadline_save_unavailable':('Не удалось сохранить выпуск в отведённое время.','The issue could not be saved before the deadline.'),
            'digest_internal_error':('Внутренняя ошибка подготовки.','Internal digest preparation error.'),
        }
        code=event.get('error_code')
        if code not in codes:return ''
        phase=event.get('error_phase')
        suffix='; '+phase if phase in ('extraction','story','overview','preparation','editorial','saving') else ''
        return codes[code][0 if language=='ru' else 1]+' ['+code+suffix+']'

    def status_line(self):
        """Sanitized lifecycle status for the host console; never report text."""
        event = self.pending or {}
        stage = event.get('stage','starting')
        outcomes = event.get('outcomes',[])
        kind = event.get('kind') or next((o.get('kind') for o in outcomes if o.get('kind') == 'digest'), 'collection')
        subject = 'digest' if kind == 'digest' else 'collection'
        if stage=='failed' and subject=='digest' and self._failure_detail(event):
            return 'digest: failed; '+self._failure_detail(event)+'; Telegram is listening'
        if self.collection.busy:
            counts = f" {event.get('current',0)}/{event.get('total',0)}" if stage=='collecting' else ''
            return subject+': '+stage+counts
        if subject=='digest' and stage=='completed' and outcomes:
            outcome=next((item for item in outcomes if item.get('kind')=='digest'),None)
            if outcome:
                return ('digest: saved; collection='+str(outcome.get('collection_status','not_run'))+
                        '; editorial='+str(outcome.get('editorial_status','not_run'))+
                        '; delivery='+str(outcome.get('delivery_status','not_attempted'))+
                        '; Telegram is listening')
        if subject == 'digest' and (stage == 'blocked' or any(o.get('status') == 'blocked' for o in outcomes)):
            deadline=_deadline(event,getattr(self.collection,'app',None))
            sources=', '.join(str(row['source'])+': '+str(row.get('reason','waiting')) for row in event.get('sources',[]))
            return 'digest: waiting'+('; '+sources if sources else '')+('; resume '+deadline if deadline else '')+'; Telegram is listening'
        if any(o['status']=='blocked' or (o['status']=='unavailable' and o.get('next_at')) for o in outcomes) or stage=='blocked':
            from datetime import datetime,timezone
            times=[o['next_at'] for o in outcomes if o.get('next_at')]
            if event.get('next_at'): times.append(event['next_at'])
            suffix = datetime.fromtimestamp(min(times),timezone.utc).astimezone().strftime('%d %b %H:%M %Z') if times else 'source review required'
            return 'collection waiting; automatic resume: '+suffix+'; Telegram is listening'
        return subject+': '+(', '.join(sorted({o['status'] for o in outcomes})) if outcomes else stage)+'; Telegram is listening'

    def refresh(self, *, hold_busy=False):
        from radar.delivery import _tg_api, _main_keyboard, TelegramError
        from radar.article_delivery import handoff_state
        from radar.preferences import ui_language, label
        app=getattr(self.collection,'app',None)
        language=ui_language(app) if app is not None else 'en'
        t=lambda ru,en:label(language,ru,en)
        events = self.collection.drain()
        if app is not None:
            visible=[]
            for event in events:
                if event['stage']=='completed' and event.get('outcomes'):
                    outcomes=[outcome for outcome in event['outcomes'] if outcome.get('kind')!='digest' or
                              handoff_state(app,outcome.get('delivery_id'),outcome.get('report_id'),self.chat_id)]
                    if not outcomes:
                        continue
                    event={**event,'outcomes':outcomes}
                visible.append(event)
            events=visible
        if any(e['stage'] == 'starting' for e in events):
            self.message_id = self.last_text = None
            self.attempted = False
            self.next_edit = 0
        for update in events:
            if update['stage'] in ('starting','completed','failed','cancelled'):
                self.analysis_estimate=None
            elif update['stage']=='preflight':
                self.analysis_estimate=update['estimate']
        if events: self.pending = events[-1]
        if app is not None:
            from radar.article_delivery import unsent
            pending=unsent(app,self.chat_id)
            if pending:
                self.pending={'stage':'completed','kind':'digest','outcomes':pending}
        if self.pending is None: return
        event = self.pending
        stage = event['stage']
        terminal_digest=event.get('kind')=='digest' and stage in ('failed','cancelled','incomplete')
        done = terminal_digest or (not self.collection.busy and not hold_busy)
        text = {
            'starting': '⏳ [□□□□] Preparing background collection…',
            'checking': '⏳ Checking source approval and cached freshness…',
            'collecting': f"⏳ [■□□□] Checking sources: {event.get('current',0)}/{event.get('total',0)}",
            'filtering': '⏳ [■■□□] Filtering fresh items and removing duplicates…',
            'grouping': '⏳ [■■□□] Grouping related events…',
            'analyzing': '🧠 Analyzing the complete available evidence set…',
            'summarizing': '🧠 [■■■□] Preparing the source-grounded summary…',
            'saving': '💾 [■■■■] Saving the report…',
            'no_sources': 'ℹ️ No approved sources for this radar.',
            'blocked': '⏳ Collection deferred by existing limits, backoff or another operation.',
            'failed': '⚠️ Background collection could not complete. Check local configuration.',
            'cancelled': '⏹ Background collection stopped.',
        }.get(stage, '')
        if language=='ru':
            text={
                'starting':'⏳ Готовлю дайджест…' if event.get('kind')=='digest' else '⏳ Начинаю фоновый сбор…',
                'checking':'⏳ Проверяю одобрение и актуальность кеша…',
                'collecting':f"⏳ Проверяю источники: {event.get('current',0)}/{event.get('total',0)}",
                'filtering':'⏳ Анализирую найденные материалы…',
                'grouping':'⏳ Объединяю связанные события…',
                'analyzing':'🧠 Анализирую все доступные материалы…',
                'summarizing':'🧠 Готовлю дайджест по источникам…',
                'saving':'💾 Сохраняю статью…',
                'failed':'⚠️ Подготовка не завершилась. Сохранённые материалы доступны в истории.',
                'cancelled':'⏹ Задача остановлена.',
                'blocked':'⏳ Задача отложена: ожидание источников или другой операции.',
                'no_sources':'ℹ️ Источники не одобрены. Откройте Настройки → Авторы и покрытие.'
            }.get(stage,text)
        if stage=='blocked' and event.get('kind')=='digest' and event.get('reason_code')=='analysis_pause':
            text=t('🧠 Продолжаю локальный анализ небольшими проходами; готовые части сохранены.',
                   '🧠 Continuing local analysis in bounded passes; completed parts are saved.')
        if event.get('kind')=='digest' and stage=='failed' and self._failure_detail(event,language):
            text=('⚠️ Новый выпуск не создан. ' if language=='ru' else '⚠️ No new issue was created. ')+self._failure_detail(event,language)
        if event.get('kind')=='digest' and stage in ('blocked','incomplete') and event.get('reason_code')!='analysis_pause':
            text=_waiting_text(event,app,language)
        if event.get('kind')=='digest' and self.analysis_estimate and stage not in ('completed','cancelled','failed','incomplete'):
            from radar.editions import format_preflight
            estimate = format_preflight(self.analysis_estimate,language)
            text = text+'\n\n'+estimate if text else estimate
        if stage == 'completed':
            outcomes = event.get('outcomes', [])
            if event.get('kind')=='digest':
                outcome=next((item for item in outcomes if item.get('kind')=='digest'),None)
                text=_digest_completion_text(outcome,language) if outcome else t(
                    'Задача завершена. Сохранённые выпуски доступны в истории.',
                    'Task finished. Saved issues are available in History.')
                count=0
            else:
                count = sum(o['status'] == 'completed' for o in outcomes)
                if count:
                    text = f'✅ [■■■■] Ready: {count} report(s) saved. Open Get latest news.'
                elif any(o['status'] == 'failed' for o in outcomes):
                    text = '⚠️ Collection could not complete. Saved reports remain available.'
                elif any(o['status'] == 'blocked' for o in outcomes):
                    text = '⏳ Collection has not started; sources are waiting.'
                elif any(o['status']=='unavailable' for o in outcomes):
                    text = '⚠️ No usable source data collected. No news summary was generated.'
                elif any(o['status']=='quiet' for o in outcomes):
                    text = 'ℹ️ Scan finished. No new relevant items; the last report containing news remains available.'
                elif any(o['status'] == 'no_sources' for o in outcomes):
                    text = 'ℹ️ No approved sources. Open Sources to review them; collection runs on launch and at midnight.'
                else:
                    text = 'ℹ️ No new collection completed. Saved reports remain available.'
            if not done and event.get('kind')!='digest':
                text = '⏳ [■■■■] Collection finished. Clearing queued button presses…'
            elif event.get('kind')!='digest' and not count:
                details=[o for o in outcomes if o.get('recovery')]
                if details: text+='\n\n'+details[0]['recovery']
            if language=='ru' and done and event.get('kind')!='digest':
                if count:text='✅ Материалы сохранены. Выберите период в меню.'
                elif any(o['status']=='blocked' for o in outcomes):text='⏳ Источники ожидают разрешённого времени проверки. Подробности — в настройках.'
                elif any(o['status']=='no_sources' for o in outcomes):text='ℹ️ Источники ещё не одобрены. Настройки → Авторы и покрытие → Просмотреть каналы.'
                elif any(o['status']=='quiet' for o in outcomes):text='ℹ️ Проверка завершена. Новых подходящих материалов нет; сохранённые доступны по выбранному периоду.'
                else:text='⚠️ Недостаточно данных. Состояние источников доступно в настройках.'
        if not done:
            text += t('\nПодождите — сообщу о готовности. Повторные нажатия не запускают новую задачу.', '\nPlease wait. We will notify you when ready. Buttons cannot start or queue another task.')
        # Ready recipient-bound reports do not wait for an unrelated worker or
        # UI backlog. This polling thread still owns every Telegram send.
        if stage=='completed' and app is not None and self.clock()>=self.retry_until:
            from radar.article_delivery import send_article, settle
            for outcome in event.get('outcomes',[]):
                delivery_key=(outcome.get('report_id'),outcome.get('delivery_id'))
                if outcome.get('kind')!='digest':continue
                if delivery_key in self.delivered:
                    outcome['delivery_status']=self.delivery_states.get(delivery_key,'unknown')
                    text=_digest_completion_text(outcome,language)
                    continue
                if handoff_state(app,outcome.get('delivery_id'),outcome.get('report_id'),self.chat_id)!='unsent':
                    continue
                try:
                    from radar.preferences import get
                    status=send_article(app,outcome['report_id'],self.token,self.chat_id,transport=self.transport,
                                        reply_markup=_main_keyboard(language) if done else {'inline_keyboard':[]},delivery_id=outcome.get('delivery_id'),
                                        force_html=get(app.con,'telegram','delivery_format','auto')=='html',from_outbox=True)
                    if status=='denied':
                        continue
                    self.delivered.add(delivery_key)
                    final_delivery=settle(app,outcome.get('delivery_id'),self.chat_id,status) or 'unknown'
                    outcome['delivery_status']=final_delivery
                    self.delivery_states[delivery_key]=final_delivery
                    text=_digest_completion_text(outcome,language)
                except TelegramError as exc:
                    self.retry_until=self.clock()+max(5,exc.retry_after)
                    if exc.status!=429:
                        self.delivered.add(delivery_key)
                        terminal_status='failed' if exc.status in (400,401,403,404) else 'unknown'
                        self.delivery_states[delivery_key]=terminal_status
                        outcome['delivery_status']=settle(app,outcome.get('delivery_id'),self.chat_id,terminal_status) or terminal_status
                        text=_digest_completion_text(outcome,language)
                    return
        if text == self.last_text or self.clock() < self.retry_until or (not done and self.clock() < self.next_edit): return
        recovery_menu = next((o.get('reply_markup') for o in event.get('outcomes',[]) if o.get('reply_markup')),None)
        waiting = stage=='blocked' and event.get('kind')=='digest' and event.get('next_at') is not None
        menu = _main_keyboard(language) if language=='ru' else recovery_menu or _main_keyboard(language)
        payload = {'chat_id': self.chat_id, 'text': text, 'disable_web_page_preview': True,
                   'reply_markup': menu if done and not waiting else {'inline_keyboard': [[{'text':t('Остановить','Stop'),'callback_data':'cancel-task'}]]}}
        try:
            if self.message_id is not None:
                payload['message_id'] = self.message_id
                _tg_api(self.token, 'editMessageText', payload, timeout=10, transport=self.transport)
            elif not self.attempted:
                self.attempted = True  # Never replay an ambiguous initial send.
                result = _tg_api(self.token, 'sendMessage', payload, timeout=10, transport=self.transport)
                if isinstance(result, dict) and type(result.get('message_id')) is int:
                    self.message_id = result['message_id']
            self.last_text = text
            self.next_edit = self.clock() + 5
        except TelegramError as exc:
            self.retry_until = self.clock() + max(5, exc.retry_after)
            if exc.status == 429 and self.message_id is None:
                # Explicit rejection proves the message was not sent. Retry
                # after Retry-After; ambiguous network sends stay non-replayable.
                self.attempted = False
            if exc.status in (400,401,403,404):
                # Deleted/inaccessible message or invalid token: no edit loop.
                self.last_text = text
