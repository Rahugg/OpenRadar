"""Application-owned startup/midnight collection; Telegram remains on its thread."""
import queue
import sqlite3
import threading
import time
import uuid
from contextlib import closing, nullcontext
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from radar.governor import Deferred, RunLock
from radar.scheduler import collection_readiness
from radar import collection_jobs, editions
from radar.articles import _saved_job, article_is_partial, begin_analysis, finalize_due
from radar.inference import InferenceCancelled
from radar.newspaper import AnalysisPending, EditorialFailure, failure_code, ANALYSIS_PAUSE_SECONDS


class CollectionCancelled(Exception):
    pass


def local_day(now, zone):
    stamp = datetime.fromtimestamp(now, timezone.utc)
    return (stamp.astimezone() if zone == 'auto' else stamp.astimezone(ZoneInfo(zone))).date().isoformat()


class BackgroundCollection:
    def __init__(self, app, *, ai_context=None, clock=time.time, delivery_chat=None):
        self.app, self.ai_context, self.clock = app, ai_context, clock
        self.thread = None
        self.delivery_chat = None if delivery_chat is None else str(delivery_chat).strip()
        self._events = queue.Queue(maxsize=64)
        self._stop = threading.Event()
        self._cancel_current = threading.Event()
        self._active_digest_job = None
        self._worker_lock = threading.RLock()
        self._resume_timers = {}
        self._deadline_workers = {}
        self._state_uri = app.store.path.resolve().as_uri()+'?mode=ro'
        self._startup = True
        self._dates = {}
        self._finished_at = None
        self._batch_radars = set()
        self._session = str(uuid.uuid4())
        self._lock_retry = None
        # Capture only public reader settings, never its SQLite connection.
        from radar.app import Application
        self._open = lambda: Application(app.data, app.root, transport=app.transport,
            now=app.now, sleep=app.sleep, jitter=app.jitter, run_limit=app.run_limit,
            day_limit=app.day_limit, service_limit=app.service_limit)
        with app.con:
            app.con.execute('CREATE TABLE IF NOT EXISTS background_runs ('
                'job TEXT, radar TEXT, trigger TEXT NOT NULL, status TEXT NOT NULL, '
                'started REAL NOT NULL, finished REAL, report_id INTEGER, '
                'PRIMARY KEY(job,radar))')
            app.con.execute('CREATE TABLE IF NOT EXISTS background_waits (radar TEXT PRIMARY KEY, until REAL NOT NULL)')
            app.con.execute('CREATE TABLE IF NOT EXISTS digest_failures (job TEXT PRIMARY KEY, code TEXT NOT NULL, phase TEXT NOT NULL, happened_at REAL NOT NULL)')
        collection_jobs.initialize(app.con)
        collection_jobs.wake_reusable_checks(app)
        self._approvals = {}
        if app.con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='edition_corpora'").fetchone():
            for job, _, _, _, due, deadline in self._frozen_wakes(app.con):
                self._arm_resume(job,due,deadline)

    @property
    def busy(self):
        return self.thread is not None and self.thread.is_alive()

    def _emit(self, stage, **values):
        event = {'stage': stage, **values}
        try:
            self._events.put_nowait(event)
        except queue.Full:
            try: self._events.get_nowait()
            except queue.Empty: pass
            self._events.put_nowait(event)

    def drain(self):
        events = []
        while True:
            try: events.append(self._events.get_nowait())
            except queue.Empty: return events

    def request_digest(self, ident, period, *, language='ru', request_id=None):
        with self._worker_lock:
            return self._request_digest(ident,period,language,request_id=request_id)

    def _request_digest(self, ident, period, language, *, request_id=None):
        if period not in ('primary','weekly') or language not in ('ru','en'):
            raise ValueError('invalid digest request')
        self.app.config(ident)
        if request_id is not None:
            if not isinstance(request_id,str) or not request_id or len(request_id)>200:
                raise ValueError('invalid digest request ID')
            existing=self.app.con.execute('''SELECT j.radar,j.period,j.language,j.state,c.chat
                                             FROM collection_jobs j LEFT JOIN collection_job_chats c ON c.job=j.id
                                             WHERE j.id=?''',(request_id,)).fetchone()
            if existing:
                radar,stored_period,stored_language,state,chat=existing
                expected_chat=str(self.delivery_chat) if self.delivery_chat is not None else None
                if ((radar,stored_period,stored_language)!=(ident,period,language) or chat!=expected_chat):
                    raise ValueError('digest request ID is already bound to another request')
                return state in collection_jobs.ACTIVE
        if self.busy or self._deadline_workers or self._stop.is_set():
            return False
        existing=self.app.con.execute("SELECT id FROM collection_jobs WHERE radar=? AND period=? AND state IN ('collecting','waiting_for_allowed_requests','ready_for_analysis','analyzing','generating')",(ident,period)).fetchone()
        if existing:
            self._emit('blocked',kind='digest',radar=ident,**collection_jobs.describe(self.app,existing[0]))
            return False
        job=request_id or str(uuid.uuid4())
        collection_jobs.create(self.app,job,ident,period,language,chat=self.delivery_chat)
        self._emit('starting',kind='digest',radar=ident,period=period)
        self._launch_digest(job,ident,period,language)
        return True

    def _launch_digest(self, job, ident, period, language):
        registered=self._resume_timers.pop(job,None)
        if registered is not None:
            registered[1].cancel()
        self._cancel_current.clear()
        self._active_digest_job = job
        self.thread=threading.Thread(target=self._run_digest,args=(ident,period,language,job),name='radar-digest')
        self.thread.start()

    @staticmethod
    def _frozen_wakes(con, job=None):
        return con.execute('''SELECT j.id,j.radar,j.period,j.language,
                                     MIN(COALESCE(j.next_at,0),e.deadline-?),e.deadline
                              FROM collection_jobs j JOIN edition_corpora e ON e.job=j.id
                              WHERE j.state IN ('ready_for_analysis','analyzing','generating')
                              AND (? IS NULL OR j.id=?) ORDER BY j.window_end''',
                           (editions.FINALIZATION_SECONDS,job,job)).fetchall()

    def delivery_poll_wait(self, maximum):
        """Leave the finalization reserve available to the single sender lane."""
        if not self.app.con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='edition_corpora'").fetchone():
            return maximum
        rows=self._frozen_wakes(self.app.con)
        if not rows:
            return maximum
        cutoff=min(row[5]-editions.FINALIZATION_SECONDS for row in rows)
        # At/past cutoff, observe independent finalizer completion frequently.
        return min(maximum,max(0,int(cutoff-self.clock())) if cutoff>self.clock() else 1)

    def _arm_resume(self, job, due, deadline):
        """Wake frozen editorial work independently of Telegram I/O."""
        with self._worker_lock:
            if self._stop.is_set():
                return
            old=self._resume_timers.pop(job,None)
            if old is not None:
                old[1].cancel()
            generation=object()
            timer=threading.Timer(max(0.05,due-self.clock()),self._resume_digest,args=(job,generation))
            timer.daemon=True
            self._resume_timers[job]=(generation,timer,due,deadline)
            timer.start()

    def _resume_digest(self, job, generation):
        with self._worker_lock:
            entry=self._resume_timers.get(job)
            if self._stop.is_set() or not entry or entry[0] is not generation:
                return
            self._resume_timers.pop(job)
            try:
                with closing(sqlite3.connect(self._state_uri,uri=True,timeout=1)) as con:
                    rows=self._frozen_wakes(con,job)
            except sqlite3.OperationalError:
                stamp=self.clock()
                if stamp+0.05<entry[3]:
                    self._arm_resume(job,min(stamp+0.25,entry[3]-0.01),entry[3])
                else:
                    self._emit('failed',kind='digest',error_code='edition_deadline_save_unavailable',error_phase='saving')
                return
            if not rows:
                return  # The job was completed or cancelled before the wake.
            _,ident,period,language,due,deadline=rows[0]
            stamp=self.clock()
            cutoff=deadline-editions.FINALIZATION_SECONDS
            if stamp>=cutoff:
                self._launch_finalizer(job,ident,deadline)
                return
            due=max(due,entry[2])
            if due>stamp or self.busy:
                due=min(cutoff,max(due,stamp+0.5))
                self._arm_resume(job,due,deadline)
                return
            self._launch_digest(job,ident,period,language)

    def _launch_finalizer(self, job, ident, deadline):
        if job in self._deadline_workers:
            return False
        thread=threading.Thread(target=self._finalize_at_deadline,args=(job,ident,deadline),name='radar-finalize')
        self._deadline_workers[job]=thread
        thread.start()
        return True

    def _finalize_at_deadline(self, job, ident, deadline):
        """The network/model installation lock is unnecessary for this SQLite-only path."""
        retry_at=None
        try:
            timeout=min(1,max(0,deadline-self.clock()))
            with closing(sqlite3.connect(self._state_uri.replace('?mode=ro','?mode=rw'),uri=True,timeout=timeout)) as con:
                con.execute('PRAGMA foreign_keys=ON')
                try:
                    if self._stop.is_set():
                        return
                    if self.clock()>=deadline:
                        raise EditorialFailure('edition_deadline_save_unavailable','saving')
                    result=finalize_due(con,job,now=self.clock)
                    if result:
                        self._digest_completed(ident,job,result)
                except EditorialFailure as exc:
                    with con:
                        args=','.join('?' for _ in collection_jobs.ACTIVE)
                        changed=con.execute(f"UPDATE collection_jobs SET state='incomplete',next_at=NULL WHERE id=? AND state IN ({args})",
                                            (job,*collection_jobs.ACTIVE)).rowcount
                        if changed:
                            con.execute('INSERT OR REPLACE INTO digest_failures VALUES (?,?,?,?)',(job,exc.code,exc.phase,self.clock()))
                    if changed:
                        self._emit('failed',kind='digest',error_code=exc.code,error_phase=exc.phase)
        except (sqlite3.OperationalError,AnalysisPending):
            stamp=self.clock()
            if stamp+0.05<deadline:
                retry_at=min(stamp+0.25,deadline-0.01)
            else:
                self._emit('failed',kind='digest',error_code='edition_deadline_save_unavailable',error_phase='saving')
        finally:
            with self._worker_lock:
                self._deadline_workers.pop(job,None)
                if retry_at is not None:
                    self._arm_resume(job,retry_at,deadline)

    def _digest_completed(self, ident, job, result):
        article=result.get('article',{})
        partial=article_is_partial(article)
        self._emit('completed',kind='digest',outcomes=[{'radar':ident,'kind':'digest','status':'completed',
                   'report_id':result['report_id'],'delivery_id':job,'partial':partial,
                   'collection_status':article.get('collection_status','not_run'),
                   'editorial_status':article.get('editorial_status','not_run'),
                   'delivery_status':article.get('delivery_status','not_attempted'),
                   'material_count':article.get('material_count'),
                   'story_units':article.get('analysis',{}).get('story_units'),
                   'source_parts':article.get('analysis',{}).get('source_parts'),
                   'attempts_total':article.get('analysis',{}).get('attempts_total'),
                   'attempt_limit':article.get('analysis',{}).get('attempt_limit')}])

    def _run_digest(self, ident, period, language, delivery_id):
        def cancelled():
            return self._stop.is_set() or self._cancel_current.is_set()

        def cancel_job():
            self._cancel_jobs(delivery_id)
            self._emit('cancelled',kind='digest')

        def stopped():
            if self._cancel_current.is_set():
                cancel_job()
            else:
                with self._open() as reader:
                    if editions.lookup(reader.con,delivery_id) is not None:
                        collection_jobs.state(reader,delivery_id,'analyzing',next_at=self.clock())

        try:
            with RunLock(self.app.data/'run.lock'), self._open() as reader:
                def progress(stage,**values):
                    if cancelled(): raise CollectionCancelled()
                    if stage=='saving':
                        if frozen and reader.now()>=frozen['deadline']:
                            raise EditorialFailure('edition_deadline_save_unavailable','saving')
                        collection_jobs.state(reader,delivery_id,'generating')
                    self._emit(stage,kind='digest',radar=ident,period=period,**values)
                window_end=reader.con.execute('SELECT window_end FROM collection_jobs WHERE id=?',(delivery_id,)).fetchone()[0]
                delivery_chat=collection_jobs.delivery_chat(reader,delivery_id)
                frozen=editions.lookup(reader.con,delivery_id)
                saved=_saved_job(reader,delivery_id)
                collection=None
                if frozen is None and saved is None:
                    collection = collection_jobs.advance(reader,delivery_id,progress=progress)
                    if collection is None:
                        details=collection_jobs.describe(reader,delivery_id)
                        self._emit('incomplete' if details['reason']=='incomplete' else 'blocked',kind='digest',radar=ident,**details)
                        return
                if frozen or not saved:
                    frozen=begin_analysis(reader,delivery_id,ident,period,language=language,collection=collection,
                                          window_end=window_end,on_progress=progress)
                collection_jobs.state(reader,delivery_id,'analyzing')
                finish_reason=None
                if frozen and frozen['finished_at'] is not None:
                    finish_reason='finished'
                elif frozen:
                    cutoff=frozen['deadline']-editions.FINALIZATION_SECONDS
                    remaining=cutoff-reader.now()
                    if remaining>0:
                        self._arm_resume(delivery_id,cutoff,frozen['deadline'])
                    if remaining<=0:
                        finish_reason='deadline'
                    elif remaining<=15:
                        # Allow time for an owned server to start on earlier passes.
                        # Terminal save itself still waits for the persisted cutoff.
                        self._pause_digest(reader,delivery_id,ident,cutoff,deadline=frozen['deadline'])
                        return
                open_model=self.ai_context and not saved and not finish_reason and (not frozen or frozen['items'])
                with (self.ai_context(reader,ident) if open_model else nullcontext({})) as options:
                    result=reader.digest(ident,period,language=language,on_progress=progress,
                                         collection=collection,window_end=window_end,analysis_job_id=delivery_id,
                                         analysis_cancelled=cancelled,analysis_finish_reason=finish_reason,
                                         analysis_on_preflight=lambda estimate:progress('preflight',estimate=estimate),
                                         delivery_job_id=delivery_id,delivery_chat=delivery_chat,**options)
                if cancelled():raise CollectionCancelled()
                if collection_jobs.state(reader,delivery_id,'completed',report=result['report_id']):
                    self._digest_completed(ident,delivery_id,result)
        except AnalysisPending:
            if cancelled():
                stopped()
                return
            next_at=self.clock()+ANALYSIS_PAUSE_SECONDS
            with self._open() as reader:
                frozen=editions.lookup(reader.con,delivery_id)
                if frozen:
                    next_at=min(next_at,max(self.clock(),frozen['deadline']-editions.FINALIZATION_SECONDS))
                self._pause_digest(reader,delivery_id,ident,next_at,deadline=frozen['deadline'] if frozen else None)
            if cancelled():
                stopped()
                return
        except (CollectionCancelled,InferenceCancelled):
            stopped()
        except Deferred:
            until=self.clock()+30
            with self._open() as reader:
                frozen=editions.lookup(reader.con,delivery_id)
                if frozen:
                    until=min(until,max(self.clock()+1,frozen['deadline']-editions.FINALIZATION_SECONDS))
                collection_jobs.state(reader,delivery_id,'analyzing' if frozen else 'waiting_for_allowed_requests',next_at=until)
            self._emit('blocked',kind='digest',reason='Another Radar operation is already running.',next_at=until)
            if frozen:
                self._arm_resume(delivery_id,until,frozen['deadline'])
        except Exception as exc:
            code=failure_code(exc)
            phase=exc.phase if isinstance(exc,EditorialFailure) else 'preparation'
            with self._open() as reader:
                if not collection_jobs.state(reader,delivery_id,'incomplete'):
                    return
                with reader.con:
                    reader.con.execute('INSERT OR REPLACE INTO digest_failures VALUES (?,?,?,?)',(delivery_id,code,phase,self.clock()))
            self._emit('failed',kind='digest',error_code=code,error_phase=phase,
                       reason='Digest could not complete; no new issue was saved.')

    def _pause_digest(self, reader, job, ident, next_at, *, deadline=None):
        if not collection_jobs.state(reader,job,'analyzing',next_at=next_at):
            return
        self._emit('blocked',kind='digest',radar=ident,reason_code='analysis_pause',
                   reason='Editorial analysis is continuing after a cooling interval. Completed stages are saved.',next_at=next_at)
        if deadline is not None:
            self._arm_resume(job,next_at,deadline)

    def _cancel_jobs(self, job=None, action_id=None):
        # Stop and report admission use the same SQLite writer serialization.
        # A separate connection also permits cancellation from the model worker.
        with closing(sqlite3.connect(self._state_uri.replace('?mode=ro','?mode=rw'),uri=True)) as con, con:
            con.execute('BEGIN IMMEDIATE')
            con.execute('CREATE TABLE IF NOT EXISTS background_action_receipts '
                        '(action_id TEXT PRIMARY KEY, applied REAL NOT NULL)')
            if action_id is not None and con.execute('SELECT 1 FROM background_action_receipts WHERE action_id=?',(action_id,)).fetchone():
                return [],0,False
            marks=','.join('?' for _ in collection_jobs.ACTIVE)
            jobs=([job] if job is not None else [row[0] for row in con.execute(
                f'SELECT id FROM collection_jobs WHERE state IN ({marks})',collection_jobs.ACTIVE)])
            changed=0
            for target in jobs:
                changed+=con.execute(f"UPDATE collection_jobs SET state='cancelled',next_at=NULL WHERE id=? AND state IN ({marks})",
                                     (target,*collection_jobs.ACTIVE)).rowcount
                con.execute("UPDATE digest_delivery_outbox SET status='cancelled' WHERE job=? AND status='unsent'",(target,))
            if action_id is not None:
                con.execute('INSERT INTO background_action_receipts VALUES (?,?)',(action_id,self.clock()))
            return jobs,changed,True

    def cancel(self, *, action_id=None):
        with self._worker_lock:
            busy=self.busy
            target=self._active_digest_job if busy else None
            if action_id is None:
                self._cancel_current.set()
            if not busy or target is not None or action_id is not None:
                jobs,cancelled,fresh=self._cancel_jobs(target,action_id=action_id)
                if not fresh:
                    return False
                self._cancel_current.set()
                for job in jobs:
                    entry=self._resume_timers.pop(job,None)
                    if entry is not None:
                        entry[1].cancel()
                if cancelled:
                    self._emit('cancelled',kind='digest')
                return bool(jobs or cancelled)
            return False

    def tick(self):
        with self._worker_lock:
            return self._tick()

    def _tick(self):
        if self._stop.is_set() or self.busy:
            return False
        if self._lock_retry is not None:
            # Only the polling thread writes its SQLite connection. This
            # metadata backoff never changes collection budgets/cooldowns.
            radars,until=self._lock_retry
            with self.app.con:
                for ident in radars:
                    self.app.con.execute('INSERT INTO background_waits VALUES (?,?) ON CONFLICT(radar) DO UPDATE SET until=excluded.until',(ident,until))
            self._lock_retry=None
        pending=self.app.con.execute("SELECT id,radar,period,language FROM collection_jobs WHERE "
            "state IN ('collecting','ready_for_analysis','generating') OR (state='analyzing' AND COALESCE(next_at,0)<=?) OR "
            "(state='waiting_for_allowed_requests' AND next_at<=?) ORDER BY window_end LIMIT 1",(self.clock(),self.clock())).fetchone()
        if pending:
            job,ident,period,language=pending
            if self.app.con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='edition_corpora'").fetchone():
                rows=self._frozen_wakes(self.app.con,job)
                if rows and self.clock()>=rows[0][-1]-editions.FINALIZATION_SECONDS:
                    return self._launch_finalizer(job,ident,rows[0][-1])
            self._launch_digest(job,ident,period,language)
            return True
        selected = []
        waits = dict(self.app.con.execute('SELECT radar,until FROM background_waits'))
        for cfg in self.app.list_radars():
            if self.app.con.execute("SELECT 1 FROM collection_jobs WHERE radar=? AND state IN ('collecting','waiting_for_allowed_requests','ready_for_analysis','analyzing','generating')",(cfg['id'],)).fetchone():
                continue
            try:
                day = local_day(self.clock(), cfg['timezone'])
            except (ValueError, KeyError):
                self._emit('failed', reason='Invalid radar timezone; review configuration.')
                continue
            if self._finished_at is not None and cfg['id'] in self._batch_radars:
                # A job that finishes after midnight already covers that wake-up;
                # do not immediately run it again for the date it crossed into.
                finished_day = local_day(self._finished_at, cfg['timezone'])
                self._dates[cfg['id']] = max(self._dates[cfg['id']], finished_day)
            previous = self._dates.setdefault(cfg['id'], day)
            approvals = set(self.app.con.execute('SELECT source,fingerprint FROM channel_approvals WHERE radar=?',(cfg['id'],)))
            added = approvals - self._approvals.get(cfg['id'], approvals)
            self._approvals[cfg['id']] = approvals
            trigger = ('startup' if self._startup else 'midnight' if day>previous else
                       'sources_changed' if added else 'resume' if waits.get(cfg['id'],float('inf'))<=self.clock() else None)
            if trigger:
                selected.append((cfg['id'], day, trigger))
                self._dates[cfg['id']] = day
        self._finished_at = None
        self._startup = False
        if not selected:
            return False
        self._emit('starting', trigger=selected[0][2])
        self._cancel_current.clear()
        self._active_digest_job = None
        self._batch_radars = {ident for ident, day, trigger in selected}
        self.thread = threading.Thread(target=self._run, args=(selected,), name='radar-collection')
        self.thread.start()
        return True

    def _run(self, selected):
        from radar.delivery import _collection_recovery
        outcomes = []
        try:
            # Acquire the existing installation lock before opening worker state.
            with RunLock(self.app.data/'run.lock'), self._open() as reader:
                for ident, day, trigger in selected:
                    if self._stop.is_set() or self._cancel_current.is_set(): raise CollectionCancelled()
                    job = ('startup:'+self._session if trigger=='startup' else 'midnight:'+day if trigger=='midnight' else trigger+':'+str(uuid.uuid4()))
                    with reader.con:
                        claimed = reader.con.execute('INSERT OR IGNORE INTO background_runs '
                            '(job,radar,trigger,status,started) VALUES (?,?,?,?,?)',
                            (job,ident,trigger,'running',self.clock())).rowcount
                    if not claimed:
                        continue  # Failed/uncertain daily jobs are never replayed.
                    report_id = None
                    recovery = None
                    wake_at = None
                    try:
                        reader.select_channels(ident)
                        readiness = collection_readiness(reader)
                        if not reader.approved():
                            status = 'no_sources'
                            self._emit(status, radar=ident)
                        elif not readiness['ready']:
                            status = 'blocked'
                            recovery = _collection_recovery(reader, ident)
                            wake_at = readiness['next_at']
                            self._emit(status, radar=ident, recovery=recovery[0], reply_markup=recovery[1], next_at=wake_at)
                        else:
                            def progress(stage, **values):
                                if self._stop.is_set() or self._cancel_current.is_set(): raise CollectionCancelled()
                                self._emit(stage, radar=ident, **values)
                            with (self.ai_context(reader, ident) if self.ai_context else nullcontext({})) as options:
                                result = reader.run(ident, on_progress=progress, **options)
                            report_id = result['report_id']
                            counts = result['context']['endpoint_counts']
                            status = 'completed' if result['items'] else 'quiet' if counts['parsed'] else 'unavailable'
                            readiness = collection_readiness(reader)
                            wake_at = readiness['retry_at']
                            if status=='unavailable': recovery = _collection_recovery(reader,ident)
                    except CollectionCancelled:
                        status = 'cancelled'
                    except Exception:
                        # No exception text, credentials or article contents leave the worker.
                        status = 'failed'
                        self._emit(status, radar=ident)
                    with reader.con:
                        reader.con.execute('UPDATE background_runs SET status=?,finished=?,report_id=? '
                            'WHERE job=? AND radar=?', (status,self.clock(),report_id,job,ident))
                        if wake_at is not None and wake_at>self.clock():
                            reader.con.execute('INSERT INTO background_waits VALUES (?,?) ON CONFLICT(radar) DO UPDATE SET until=excluded.until',(ident,wake_at))
                        else:
                            reader.con.execute('DELETE FROM background_waits WHERE radar=?',(ident,))
                    outcomes.append({'radar':ident, 'status':status, 'report_id':report_id,
                        'recovery':recovery[0] if recovery else None, 'reply_markup':recovery[1] if recovery else None,'next_at':wake_at})
                    if self._stop.is_set() or self._cancel_current.is_set(): break
            self._emit('completed', outcomes=outcomes)
        except Deferred:
            until=self.clock()+30
            self._lock_retry=([ident for ident,day,trigger in selected],until)
            self._emit('blocked', reason='Another Radar operation is already running.',next_at=until)
        except CollectionCancelled:
            self._emit('cancelled')
        except Exception:
            self._emit('failed', reason='Background collection could not complete. Check local configuration.')
        finally:
            self._finished_at = self.clock()

    def close(self):
        with self._worker_lock:
            self._stop.set()
            for _,timer,_,_ in self._resume_timers.values():
                timer.cancel()
            self._resume_timers.clear()
            finalizers=list(self._deadline_workers.values())
        # In-flight transport/model calls retain their bounded timeouts. Never
        # tear down the owned Ollama process while its worker still uses it.
        while self.busy:
            self.thread.join(0.2)
        for worker in finalizers:
            worker.join()
