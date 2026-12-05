"""Offline preflight and bounded, explicitly requested saved-public acceptance."""
import argparse
from contextlib import ExitStack, closing
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import hmac
import json
import math
import os
from pathlib import Path
import socket
import sqlite3
import tempfile
import time
from unittest.mock import patch

from radar import editions
from radar.app import Application
from radar.articles import begin_analysis
from radar.channels import editorial_channel, policy_state
from radar.core import Item
from radar.governor import RunLock
from radar.inference import OwnedOllamaServer, _call_provider
from radar.newspaper import AnalysisPending, EditorialFailure, failure_code

ROOT = Path(__file__).resolve().parents[1]
LIVE_DIRECTORY = ROOT/'private/digest-acceptance-v2'
RADAR = 'ai-engineering'
MODEL = 'qwen3.5:4b'
PERIODS = ('primary', 'weekly')
MAX_CALLS = 60
MAX_SECONDS = 7200
PERIOD_SECONDS = 3600
# Leave 15 seconds for app finalization, plus 15 for artifacts and owned shutdown.
RESERVE_SECONDS = 30
TERMINAL = {'saved_full', 'saved_partial', 'exhausted', 'failed'}
SNAPSHOT_VERSION = 2


def _save_text(path, body):
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as out:
        temporary = Path(out.name)
        try:
            out.write(body)
            out.flush()
            os.fsync(out.fileno())
            temporary.replace(path)
            directory = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            temporary.unlink(missing_ok=True)


def save(path, data):
    _save_text(path, json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + '\n')


def snapshot_digest(data):
    payload = {k: v for k, v in data.items() if k != 'digest'}
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, allow_nan=False,
                                     sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def read_snapshot(path):
    data = json.loads(path.read_text())
    if not isinstance(data, dict) or data.get('version') != SNAPSHOT_VERSION:
        raise ValueError('snapshot version is unsupported')
    digest = data.get('digest')
    if (not isinstance(digest, str) or not hmac.compare_digest(digest, snapshot_digest(data)) or
            data.get('public_observations_only') is not True or not isinstance(data.get('items'), list) or
            not isinstance(data.get('plans'), dict) or not isinstance(data.get('approvals'), dict) or
            data['approvals'] != {key: plan['fingerprint'] for key, plan in data['plans'].items()} or
            not isinstance(data.get('window_end'), (int, float)) or not math.isfinite(data['window_end'])):
        raise ValueError('snapshot integrity check failed')
    return data


def _public_plans(con):
    plans = {}
    rows = con.execute('''SELECT r.source,r.plan,r.fingerprint FROM resolved_channel_registry r
                          JOIN channel_approvals a ON a.radar=r.radar AND a.source=r.source AND a.fingerprint=r.fingerprint
                          WHERE r.radar=?''', (RADAR,))
    for source, raw, fingerprint in rows:
        plan = json.loads(raw)
        if plan['fingerprint'] == fingerprint and editorial_channel(RADAR,plan) and policy_state(plan) is None:
            plans[source] = plan
    return plans


def _read_only(source):
    return sqlite3.connect(source.resolve().as_uri() + '?mode=ro', uri=True, timeout=1)


def check_current_approvals(source, data):
    with closing(_read_only(source)) as con:
        current = _public_plans(con)
    if not data['approvals'] or any(channel not in current or current[channel]['fingerprint'] != fingerprint
                                    for channel, fingerprint in data['approvals'].items()):
        raise ValueError('current public channel approval or fingerprint changed')


def snapshot(source, target, window_end):
    """Read only approved public observation columns and their routing metadata."""
    with closing(_read_only(source)) as con:
        con.execute('BEGIN')
        plans = _public_plans(con)
        if not plans:
            raise ValueError('no approved public publication channels')
        marks = ','.join('?' for _ in plans)
        lower = datetime.fromtimestamp(window_end - 7*86400, timezone.utc).isoformat()
        upper = datetime.fromtimestamp(window_end, timezone.utc).isoformat()
        rows = con.execute(
            'SELECT DISTINCT i.url,i.version,o.source,o.title,o.author,o.published_at,o.submitted_at,o.description,o.external_id '
            'FROM observations o JOIN items i ON i.identity=o.identity JOIN observation_channels c '
            'ON c.identity=o.identity AND c.source=o.source AND c.external_id=o.external_id '
            f'WHERE c.channel IN ({marks}) AND COALESCE(o.published_at,o.submitted_at)>=? '
            'AND COALESCE(o.published_at,o.submitted_at)<=? '
            'ORDER BY COALESCE(o.published_at,o.submitted_at) DESC,i.url,o.source,o.external_id LIMIT 2001',
            (*plans,lower,upper)).fetchall()
        if len(rows)>2000:
            raise ValueError('snapshot exceeds reviewed 2000 observation cap')
        items = []
        for row in rows:
            item = Item(row[2],row[0],row[3],row[5],row[6],row[4],row[1],row[7],row[8])
            provenance = tuple((channel,record,bool(author)) for channel,record,author in con.execute(
                'SELECT channel,record_id,author_channel FROM observation_channels WHERE identity=? AND source=? AND external_id=? '
                'ORDER BY channel,record_id', (item.identity,item.source,item.external_id)) if channel in plans)
            items.append({**asdict(item),'channel_provenance':provenance})
    data = {'version':SNAPSHOT_VERSION,'window_end':window_end,'plans':plans,'items':items,
            'approvals':{key:plan['fingerprint'] for key,plan in plans.items()},'public_observations_only':True}
    data['digest'] = snapshot_digest(data)
    save(target,data)
    return data


class AcceptanceLedger:
    """Fixed wall-clock envelope. Each generation is recorded before dispatch."""
    VERSION = 2
    def __init__(self, path, now):
        self.path, self.wall_clock = path, now
        self.elapsed_clock = time.monotonic if now is time.time else None
        self.initial_wall = now()
        self.initial_ticks = self.elapsed_clock() if self.elapsed_clock else 0
        if path.exists():
            self.data = json.loads(path.read_text())
            if self.data.get('version') != self.VERSION:
                raise ValueError('acceptance ledger version is unsupported')
            if (self.data['deadline'] != self.data['started_at'] + MAX_SECONDS or
                    len(self.data['calls']) > MAX_CALLS or
                    any(run['deadline'] != min(run['started_at']+PERIOD_SECONDS,self.data['deadline'])
                        for run in self.data['runs'].values())):
                raise ValueError('invalid acceptance deadline or generation ledger')
        else:
            stamp = now()
            self.data = {'version':self.VERSION, 'started_at':stamp, 'deadline':stamp+MAX_SECONDS, 'last_seen':stamp,
                         'calls':[], 'runs':{}, 'snapshot_digest':None}
            self.persist()

    def now(self):
        wall = self.wall_clock()
        if self.elapsed_clock is not None:
            wall = max(wall,self.initial_wall+self.elapsed_clock()-self.initial_ticks)
        return wall

    def persist(self):
        self.data['last_seen'] = max(self.now(),self.data['last_seen'])
        save(self.path,self.data)

    def start_period(self, period):
        if period not in self.data['runs']:
            stamp = self.now()
            self.data['runs'][period] = {'started_at':stamp,'deadline':min(stamp+PERIOD_SECONDS,self.data['deadline']),
                                         'status':'pending','passes':0}
            self.persist()
        return self.data['runs'][period]

    def remaining_seconds(self, period):
        stamp = self.now()
        if stamp < self.data['last_seen']:
            return 0
        return max(0, self.data['runs'][period]['deadline'] - stamp)

    @property
    def remaining_calls(self):
        return MAX_CALLS-len(self.data['calls'])

    def pass_budget(self, temporary_cap, initial_calls):
        return max(0, min(editions.PASS_CALLS,self.remaining_calls,temporary_cap-(len(self.data['calls'])-initial_calls)))

    def can_generate(self, period):
        return self.remaining_calls>0 and self.remaining_seconds(period)>RESERVE_SECONDS

    def reserve_call(self, period, record):
        if not self.can_generate(period):
            raise AcceptanceCutoff('attempt_limit' if not self.remaining_calls else 'deadline')
        record.update(index=len(self.data['calls'])+1,period=period)
        self.data['calls'].append(record)
        self.persist()


class AcceptanceCutoff(Exception):
    """An outer acceptance deadline closed after the edition reservation."""
    def __init__(self, code):
        self.code=code
        super().__init__(code)


def _source_transport_denied(*args, **kwargs):
    raise AssertionError('source networking is prohibited during acceptance')


def _isolated(app, data):
    app.select_channels(RADAR)
    for source, fingerprint in data['approvals'].items():
        if (source not in app.plans or app.plans[source]['fingerprint'] != fingerprint or
                policy_state(app.plans[source]) is not None):
            raise ValueError('isolated approval fingerprint mismatch')
    for source in data['approvals']:
        app.approve(source)
    items = []
    for row in data['items']:
        provenance = tuple(tuple(v) for v in row['channel_provenance'])
        if not provenance or any(v[0] not in data['approvals'] for v in provenance):
            raise ValueError('snapshot contains an observation without approved provenance')
        items.append(Item(**{**row,'channel_provenance':provenance}))
    app.store.save_items(items)
    app.configure_ai(RADAR,mode='local',model=MODEL,activate=True)


def _job(period):
    return 'acceptance-v2-'+period


def _migrate_profile(app, period, data, ledger):
    """Bind explicit migration to the existing acceptance envelope and call ledger."""
    frozen=editions.lookup(app.con,_job(period))
    run=ledger.data['runs'].get(period)
    charged=editions._charged(editions._attempts(app.con,_job(period))) if frozen else 0
    if (not frozen or not run or run['status']!='pending' or
            not ledger.data['snapshot_digest'] or ledger.data['snapshot_digest']!=data['digest'] or
            not run['started_at']<=frozen['started_at']<frozen['deadline']<=run['deadline'] or
            ledger.remaining_seconds(period)<=0 or ledger.now()>=ledger.data['deadline'] or
            charged>sum(call['period']==period for call in ledger.data['calls'])):
        raise EditorialFailure('edition_profile_migration_rejected','preparation')
    return editions.migrate_acceptance_profile(app.con,_job(period),expected_corpus_hash=frozen['corpus_hash'],
                                               expected_model=ledger.data.get('model_identity'),now=ledger.now)


def _estimate(app, period, data, *, auth_deadline=None, model=None, new_call_allowance=MAX_CALLS, job_id=None):
    job_id = job_id or _job(period)
    begin_analysis(app,job_id,RADAR,period,language='ru',window_end=data['window_end'],deadline=auth_deadline)
    work = editions.preflight(app.con,job_id,now=app.now,model=model,new_call_allowance=new_call_allowance)
    work['minimum_new_story_calls'] = work['pending_story_units']-work['reusable_story_units']
    work['overview_calls_if_stories_pass'] = int(work['story_units']>0)
    return work


def _open_server(stack, models_dir, remaining):
    if remaining() <= RESERVE_SECONDS:
        raise AcceptanceCutoff('deadline')
    with socket.socket() as probe:
        probe.settimeout(.25)
        if probe.connect_ex(('127.0.0.1',11435))==0:
            raise ValueError('port 11435 is occupied by another local service')
    store = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix='radar-acceptance-')))
    for name in ('manifests','blobs'):
        target = models_dir/name
        if not target.is_dir():
            raise ValueError('existing weights required; downloads forbidden')
        (store/name).symlink_to(target.resolve(),target_is_directory=True)
    time_left=remaining()-RESERVE_SECONDS
    if time_left <= 0:
        raise AcceptanceCutoff('deadline')
    return stack.enter_context(OwnedOllamaServer(store,port=11436,startup_timeout=min(15,time_left)))


def _record_article(directory, period, run, result, ledger):
    article = result['article']
    if not article['sections']:
        run.update(status='failed',error_code='model_no_validated_stories')
    else:
        full = article['analysis']['complete_corpus_processed']
        run.update(status='saved_full' if full else 'saved_partial', report_id=result['report_id'],
                   editorial_acceptance='pending_manual_review', mode=article['mode'],
                   material_count=article['material_count'],sections=len(article['sections']),
                   analysis=article['analysis'],coverage=article['coverage'])
        if ledger.remaining_seconds(period)>7:
            save(directory/(period+'-article.json'),article)
            _save_text(directory/(period+'-article.md'),article['markdown'])
        else:
            run['artifacts']='isolated_report_only_at_deadline'
    ledger.persist()


def _accept(args, data, data_dir, ledger, *, sleep=time.sleep, monotonic=time.monotonic):
    initial_calls = len(ledger.data['calls'])
    def application():
        return Application(data_dir,transport=_source_transport_denied,now=ledger.now)

    with ExitStack() as stack:
        server = None
        for period in PERIODS:
            job_id=ledger.job_id(period) if hasattr(ledger,'job_id') else _job(period)
            run = ledger.start_period(period)
            if run['status'] in TERMINAL:
                continue
            while run['status'] == 'pending':
                reason = ('deadline' if ledger.remaining_seconds(period)<=RESERVE_SECONDS else
                          'attempt_limit' if not ledger.remaining_calls else None)
                budget = ledger.pass_budget(args.max_new_calls, initial_calls)
                if budget==0 and reason is None:
                    run['reason']='invocation_cap'
                    ledger.persist()
                    return
                try:
                    check_current_approvals(args.source_db,data)
                    with application() as app:
                        existing = editions.lookup(app.con,job_id)
                        if ledger.remaining_seconds(period)<=0:
                            # Read back a report that was already committed before a crash.
                            from radar.articles import _saved_job
                            saved = _saved_job(app,job_id)
                            if saved is not None:
                                _record_article(args.directory,period,run,saved,ledger)
                            else:
                                run.update(status='exhausted',error_code='deadline')
                                ledger.persist()
                            break
                        if reason and existing is None:
                            run.update(status='exhausted',error_code=reason)
                            ledger.persist()
                            break
                        if existing and existing['profile']!=editions.PROFILE:
                            if not getattr(args,'migrate_profile_6_to_7',False):
                                raise EditorialFailure('edition_model_profile_mismatch','preparation')
                            _migrate_profile(app,period,data,ledger)
                            existing=editions.lookup(app.con,job_id)
                        estimate = _estimate(app,period,data,auth_deadline=run['deadline']-15,
                                             model=ledger.data.get('model_identity'),new_call_allowance=ledger.remaining_calls,
                                             job_id=job_id)
                        limit = estimate['attempt_limit']
                        if run.get('preflight') != estimate:
                            run['preflight']=estimate
                            ledger.persist()
                            print(json.dumps({'period':period,'preflight':estimate}),flush=True)

                    if not reason and estimate['story_units'] and server is None:
                        check_current_approvals(args.source_db,data)
                        try:
                            server = _open_server(stack,args.models_dir,lambda:ledger.remaining_seconds(period))
                        except (ValueError,OSError):
                            if not existing or not existing['model']:
                                raise
                            reason='local_model_verification_failed'

                    def generate(provider, model, prompt, **options):
                        if provider!='local' or model!=MODEL or server is None:
                            raise ValueError('only the approved owned local model is allowed')
                        # Permission is checked immediately before each actual dispatch.
                        try:
                            check_current_approvals(args.source_db,data)
                        except (ValueError,sqlite3.Error) as exc:
                            raise AcceptanceCutoff('edition_approval_changed') from exc
                        if ledger.pass_budget(args.max_new_calls,initial_calls)==0 and ledger.remaining_calls>0:
                            raise AcceptanceCutoff('invocation_cap')
                        if hasattr(ledger,'check_dispatch'):
                            ledger.check_dispatch(period,data,editions.lookup(app.con,job_id))
                        row = {'prompt':prompt,'schema':options.get('output_schema'),'raw':None,'metrics':{}}
                        ledger.reserve_call(period,row)
                        seconds = min(options.get('timeout_seconds',60),ledger.remaining_seconds(period)-RESERVE_SECONDS)
                        if seconds <= 0:
                            row['error_code']='deadline'
                            ledger.persist()
                            raise AcceptanceCutoff('deadline')
                        start = monotonic()
                        try:
                            return _call_provider(
                                'local',MODEL,prompt,ollama_endpoint=server.endpoint,
                                output_schema=options.get('output_schema'),timeout_seconds=seconds,
                                metrics_callback=lambda m:(row['metrics'].update(m),
                                                           options.get('metrics_callback',lambda x:None)(m)),
                                response_callback=lambda raw:row.update(raw=raw),cancelled=options.get('cancelled'))
                        except Exception as exc:
                            row['error_code']=failure_code(exc)
                            raise
                        finally:
                            row['duration_seconds']=round(monotonic()-start,3)
                            ledger.persist()
                            print(json.dumps({'call':row['index'],'seconds':row['duration_seconds'],
                                              'error':row.get('error_code')}),flush=True)

                    run['passes']+=1
                    run.pop('reason',None)
                    ledger.persist()
                    def progress(stage):
                        if stage=='saving' and ledger.remaining_seconds(period)<=7:
                            raise AcceptanceCutoff('deadline')
                    with application() as app, patch('radar.inference._call_provider',side_effect=generate):
                        result = app.digest(RADAR,period,window_end=data['window_end'],analysis_job_id=job_id,
                                            on_progress=progress,
                                            analysis_deadline=run['deadline']-15,analysis_budget=budget,
                                            analysis_max_attempts=limit,analysis_finish_reason=reason,
                                            analysis_expected_model=ledger.data.get('model_identity'),
                                            ollama_endpoint=server.endpoint if server else None,owned_no_cloud=server is not None)
                        model_digest=result['article']['analysis'].get('model_digest')
                        if model_digest:
                            ledger.data['model_identity']=MODEL+'@'+model_digest
                    _record_article(args.directory,period,run,result,ledger)
                except AnalysisPending:
                    with application() as app:
                        frozen=editions.lookup(app.con,job_id)
                        if frozen and frozen['model']:
                            ledger.data['model_identity']=frozen['model']
                    ledger.persist()
                    if ledger.pass_budget(args.max_new_calls,initial_calls)==0:
                        # The loop will finalize on the hard cap, or checkpoint on a temporary cap.
                        continue
                    sleep(max(0,min(60,ledger.remaining_seconds(period)-RESERVE_SECONDS)))
                except (AcceptanceCutoff,ValueError,OSError,sqlite3.Error) as exc:
                    # If admission expires before a request, the next pass is generation-free.
                    if isinstance(exc,AcceptanceCutoff) and exc.code=='invocation_cap':
                        run['reason']='invocation_cap'
                        ledger.persist()
                        return
                    if isinstance(exc,AcceptanceCutoff) and exc.code in ('deadline','attempt_limit') and not reason:
                        if ledger.remaining_seconds(period)<=RESERVE_SECONDS or ledger.remaining_calls==0:
                            continue
                    code=exc.code if isinstance(exc,AcceptanceCutoff) else failure_code(exc)
                    run.update(status='exhausted' if reason and code!='edition_approval_changed' else 'failed',
                               error_code=code if not reason or code=='edition_approval_changed' else reason)
                    ledger.persist()
                except Exception as exc:
                    run.update(status='failed',error_code=failure_code(exc))
                    ledger.persist()


def main(argv=None, *, now=time.time):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-local',action='store_true')
    parser.add_argument('--source-db',type=Path,default=Path.home()/'Library/Application Support/radar/radar.sqlite3')
    parser.add_argument('--directory',type=Path,default=LIVE_DIRECTORY,help='offline preflight directory; live acceptance uses the persistent recovery ledger')
    parser.add_argument('--models-dir',type=Path,default=Path.home()/'.ollama/models')
    parser.add_argument('--max-new-calls',type=int,default=MAX_CALLS)
    parser.add_argument('--migrate-profile-6-to-7',action='store_true',
                        help='explicitly invalidate unfinished profile-6 results in the existing acceptance ledger')
    args = parser.parse_args(argv)
    if not 1<=args.max_new_calls<=MAX_CALLS:
        parser.error('max-new-calls must be 1..60')
    if args.run_local and args.directory.resolve()!=LIVE_DIRECTORY.resolve():
        parser.error('live acceptance must use the existing dedicated recovery directory')
    if args.migrate_profile_6_to_7 and (not args.run_local or not (args.directory/'acceptance.json').is_file()):
        parser.error('profile migration requires the existing live acceptance ledger')
    args.directory.mkdir(parents=True,exist_ok=True,mode=0o700)
    info=args.directory.stat()
    if (args.directory.is_symlink() or info.st_uid != os.getuid() or info.st_mode & 0o077 or
            args.source_db.resolve().is_relative_to(args.directory.resolve())):
        raise ValueError('acceptance requires an isolated private directory')
    with RunLock(args.directory/'acceptance.lock'):
        ledger = AcceptanceLedger(args.directory/'acceptance.json',now) if args.run_local else None
        if ledger:
            ledger.start_period('primary')
            stamp=ledger.now()
            aggregate_expired=stamp>=ledger.data['deadline'] or stamp<ledger.data['last_seen']
            if aggregate_expired:
                for period in PERIODS:
                    run=ledger.start_period(period)
                    if run['status'] not in TERMINAL:
                        run.update(status='exhausted',error_code='deadline')
                ledger.persist()
                print(json.dumps({'calls':len(ledger.data['calls']),'status':'exhausted','error_code':'deadline'}),flush=True)
                return
            # While the aggregate is eligible, _accept must recover committed
            # reports before exhausting expired periods. It admits no new calls
            # for those periods; aggregate expiry above still performs no app I/O.
            ledger.persist()
        path = args.directory/'source-snapshot.json'
        try:
            if ledger and not path.exists() and (ledger.data['snapshot_digest'] or ledger.remaining_seconds('primary')<=0):
                raise ValueError('persisted snapshot unavailable or live preparation expired')
            data = read_snapshot(path) if path.exists() else snapshot(args.source_db,path,now())
            if ledger and ledger.data['snapshot_digest'] not in (None,data['digest']):
                raise ValueError('acceptance snapshot changed')
            check_current_approvals(args.source_db,data)
            if ledger:
                ledger.data['snapshot_digest']=data['digest']
                ledger.persist()
            data_dir = args.directory/'isolated-app'
            if ledger and ledger.remaining_seconds('primary') <= 0 and not data_dir.exists():
                raise ValueError('live preparation expired before isolated selection')
            with Application(data_dir,transport=_source_transport_denied,now=now) as app:
                _isolated(app,data)
                if not ledger:
                    work = {period:_estimate(app,period,data,job_id=f'preflight-v2-{editions.PROFILE}-{period}')
                            for period in PERIODS}
            if not ledger:
                report={'snapshot_digest':data['digest'],'observations':len(data['items']),
                        'characters':sum(len(row['description']) for row in data['items']),
                        'approved_snapshot_channels':len(data['approvals']),'periods':work,
                        'model_generations':0,'max_aggregate_generations':MAX_CALLS,'max_aggregate_seconds':MAX_SECONDS}
                save(args.directory/'preflight.json',report)
                print(json.dumps(report),flush=True)
                return
            _accept(args,data,data_dir,ledger)
        except Exception as exc:
            if ledger:
                for period in PERIODS:
                    run=ledger.start_period(period)
                    if run['status'] not in TERMINAL:
                        run.update(status='exhausted' if ledger.remaining_seconds(period)<=0 else 'failed',
                                   error_code=failure_code(exc))
                ledger.persist()
            raise
        if ledger:
            print(json.dumps({'calls':len(ledger.data['calls']),'deadline':ledger.data['deadline'],
                              'runs':{period:{key:val for key,val in run.items() if key not in ('analysis','coverage')}
                                      for period,run in ledger.data['runs'].items()}}),flush=True)


if __name__ == '__main__':
    main()
