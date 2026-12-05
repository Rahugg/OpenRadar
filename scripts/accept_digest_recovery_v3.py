"""Separately granted profile-10 acceptance; first four calls require controller review."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import time

from radar import editions
from scripts import accept_digest_recovery as base

LIVE_DIRECTORY=base.ROOT/'private/digest-acceptance-v3'
PREVIOUS_DIRECTORY=base.LIVE_DIRECTORY
GRANT_ID='2026-12-04-profile10-60calls'
PROFILE='durable-edition-10-publication-contract'
PRIOR_CALLS=60
REVIEW_NAME='first-four-review.json'


def _owned(path, *, directory=False):
    info=path.stat()
    if (path.is_symlink() or info.st_uid!=os.getuid() or info.st_mode & 0o077 or
            not (path.is_dir() if directory else path.is_file())):
        raise ValueError('owner-only regular acceptance artifacts required')


class GrantLedger(base.AcceptanceLedger):
    VERSION=3

    def __init__(self,path,now):
        fresh=not path.exists()
        if fresh and any(entry.name!='acceptance.lock' for entry in path.parent.iterdir()):
            raise ValueError('missing V3 ledger cannot reset existing acceptance artifacts')
        if not fresh:_owned(path)
        self.review_approved=False
        super().__init__(path,now)
        if fresh:
            self.data.update(grant_id=GRANT_ID,profile=PROFILE,prior_calls=PRIOR_CALLS,
                             predecessor=None,model_identity=None,review_status='pending',grant_status='active',
                             authorization={'id':GRANT_ID,'started_at':self.data['started_at'],
                                            'deadline':self.data['deadline'],'max_calls':base.MAX_CALLS})
            self.persist()
        if (self.data.get('grant_id')!=GRANT_ID or self.data.get('profile')!=PROFILE or
                self.data.get('prior_calls')!=PRIOR_CALLS or
                self.data.get('authorization')!={'id':GRANT_ID,'started_at':self.data['started_at'],
                                              'deadline':self.data['deadline'],'max_calls':base.MAX_CALLS} or
                self.data.get('combined_calls')!=PRIOR_CALLS+len(self.data['calls'])):
            raise ValueError('new acceptance grant identity changed')

    def persist(self):
        self.data['combined_calls']=PRIOR_CALLS+len(self.data['calls'])
        super().persist()

    @staticmethod
    def job_id(period):return 'acceptance-v3-'+period

    def pass_budget(self,temporary_cap,initial_calls):
        budget=super().pass_budget(min(temporary_cap,4),initial_calls)
        return budget if self.review_approved else min(budget,max(0,4-len(self.data['calls'])))

    def reserve_call(self,period,record):
        if self.data['grant_status']!='active' or (len(self.data['calls'])>=4 and not self.review_approved):
            raise base.AcceptanceCutoff('manual_review_required')
        super().reserve_call(period,record)

    def check_dispatch(self,period,data,frozen):
        source=self.path.parent/'source-snapshot.json';_owned(source)
        current=base.read_snapshot(source)
        if (editions.PROFILE!=PROFILE or current['digest']!=self.data['snapshot_digest'] or
                base.snapshot_digest(data)!=self.data['snapshot_digest'] or
                not frozen or frozen['profile']!=PROFILE or frozen['window_end']!=data['window_end'] or
                frozen['period']!=period or not frozen['model'] or
                not frozen['model'].startswith(base.MODEL+'@') or
                self.data['model_identity'] not in (None,frozen['model'])):
            raise ValueError('new acceptance snapshot, profile or installed model changed')
        if self.review_approved and self.data.get('review_fingerprint')!=review_fingerprint(self):
            raise ValueError('reviewed first-four records changed')
        self.data['model_identity']=frozen['model']
        self.persist()


def bind_predecessor(ledger):
    """Read-only chain reference; never instantiate/reopen the old writer ledger."""
    _owned(PREVIOUS_DIRECTORY,directory=True)
    path=PREVIOUS_DIRECTORY/'acceptance.json';_owned(path)
    raw=path.read_bytes();prior=json.loads(raw)
    if (prior.get('version')!=2 or len(prior.get('calls',[]))!=PRIOR_CALLS or
            prior.get('deadline')!=prior.get('started_at',0)+base.MAX_SECONDS or
            not prior.get('snapshot_digest') or
            any(run['deadline']!=min(run['started_at']+base.PERIOD_SECONDS,prior['deadline'])
                for run in prior['runs'].values()) or
            not (ledger.now()>=prior['deadline'] or all(run['status'] in base.TERMINAL for run in prior['runs'].values()))):
        raise ValueError('predecessor must preserve the closed original 60-call envelope')
    reference={'path':str(path.resolve()),'sha256':hashlib.sha256(raw).hexdigest(),
               'calls':PRIOR_CALLS,'started_at':prior['started_at'],'deadline':prior['deadline'],
               'period_deadlines':{period:run['deadline'] for period,run in prior['runs'].items()},
               'snapshot_digest':prior['snapshot_digest'],'raw_records_reference':str(path.resolve())+'#calls'}
    if ledger.data['predecessor'] not in (None,reference):
        raise ValueError('predecessor reference changed')
    ledger.data['predecessor']=reference
    ledger.persist()
    source=PREVIOUS_DIRECTORY/'source-snapshot.json';_owned(source)
    data=base.read_snapshot(source)
    if data['digest']!=reference['snapshot_digest']:
        raise ValueError('predecessor source snapshot changed')
    target=ledger.path.parent/'source-snapshot.json'
    if target.exists():
        _owned(target)
        if base.read_snapshot(target)!=data:
            raise ValueError('new acceptance source snapshot changed')
    else:
        if ledger.data['snapshot_digest'] is not None:
            raise ValueError('persisted source snapshot unavailable')
        base.save(target,data)
    ledger.data['snapshot_digest']=data['digest']
    ledger.persist()
    return data


def review_fingerprint(ledger):
    payload={key:ledger.data[key] for key in ('grant_id','profile','snapshot_digest','model_identity','predecessor')}
    payload['first_four_calls']=ledger.data['calls'][:4]
    return hashlib.sha256(json.dumps(payload,ensure_ascii=False,sort_keys=True,
                                     separators=(',',':'),allow_nan=False).encode()).hexdigest()


def review_gate(ledger):
    if ledger.data['review_status']=='rejected':return False
    if len(ledger.data['calls'])<4:return True
    path=ledger.path.parent/REVIEW_NAME
    if not path.exists():
        ledger.data['review_status']='pending';ledger.persist();return False
    _owned(path)
    review=json.loads(path.read_text())
    expected={'version':1,'grant_id':GRANT_ID,'reviewer':'codex_controller','method':'manual_source_comparison',
              'assessed_call_count':4,'fingerprint':review_fingerprint(ledger),
              'snapshot_digest':ledger.data['snapshot_digest'],'profile':PROFILE,
              'model_identity':ledger.data['model_identity']}
    if any(review.get(key)!=value for key,value in expected.items()) or review.get('outcome') not in ('approved','rejected'):
        ledger.data['review_status']='mismatched';ledger.persist();return False
    ledger.data['review_status']=review['outcome']
    if review['outcome']=='rejected':
        ledger.data['grant_status']='rejected';ledger.persist();return False
    ledger.review_approved=True
    ledger.data['review_fingerprint']=expected['fingerprint']
    ledger.persist()
    return True


def main(argv=None, *, now=time.time,sleep=time.sleep):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-local',action='store_true',required=True)
    parser.add_argument('--grant',choices=[GRANT_ID],required=True)
    parser.add_argument('--directory',type=Path,default=LIVE_DIRECTORY)
    parser.add_argument('--source-db',type=Path,default=Path.home()/'Library/Application Support/radar/radar.sqlite3')
    parser.add_argument('--models-dir',type=Path,default=Path.home()/'.ollama/models')
    parser.add_argument('--max-new-calls',type=int,default=4)
    args=parser.parse_args(argv)
    if args.directory.resolve()!=LIVE_DIRECTORY.resolve():parser.error('V3 requires its fixed dedicated directory')
    if not 1<=args.max_new_calls<=base.MAX_CALLS:parser.error('max-new-calls must be 1..60')
    if editions.PROFILE!=PROFILE:raise ValueError('V3 requires reviewed profile 10')
    args.directory.mkdir(parents=True,exist_ok=True,mode=0o700);_owned(args.directory,directory=True)
    with base.RunLock(args.directory/'acceptance.lock'):
        ledger=GrantLedger(args.directory/'acceptance.json',now)
        ledger.start_period('primary')
        stamp=ledger.now()
        if stamp>=ledger.data['deadline'] or stamp<ledger.data['last_seen']:
            ledger.data['grant_status']='expired';ledger.persist()
            print(json.dumps({'grant':GRANT_ID,'status':'expired','new_calls':len(ledger.data['calls']),
                              'combined_calls':ledger.data['combined_calls']}),flush=True)
            return
        if ledger.data['grant_status']!='active' or not review_gate(ledger):return
        if args.source_db.resolve().is_relative_to(args.directory.resolve()):
            raise ValueError('source database must be outside the isolated acceptance directory')
        data=bind_predecessor(ledger)
        base.check_current_approvals(args.source_db,data)
        data_dir=args.directory/'isolated-app'
        with base.Application(data_dir,transport=base._source_transport_denied,now=ledger.now) as app:
            base._isolated(app,data)
        base._accept(args,data,data_dir,ledger,sleep=sleep)
        # The authorized controller records its comparison; never auto-approve here.
        if len(ledger.data['calls'])>=4 and not ledger.review_approved:
            ledger.data['review_status']='pending';ledger.persist()
        print(json.dumps({'grant':GRANT_ID,'new_calls':len(ledger.data['calls']),
                          'combined_calls':ledger.data['combined_calls'],'review_status':ledger.data['review_status'],
                          'review_fingerprint':review_fingerprint(ledger)}),flush=True)


if __name__=='__main__':main()
