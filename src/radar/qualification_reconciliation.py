"""Offline reconciliation of seed, plan, qualification, approval and run evidence."""

from copy import deepcopy

RUN_OUTCOME = {
    'fetched': 'fetched', 'cached': 'cache_satisfied', 'unchanged': 'cache_satisfied',
    'checked_quiet': 'checked_quiet', 'deferred_budget': 'deferred', 'deferred_ttl': 'deferred',
    'cooldown': 'deferred', 'rate_limited': 'deferred', 'failed': 'unavailable',
    'failed_parse': 'unavailable', 'restricted': 'unavailable', 'stale': 'unavailable',
    'unavailable': 'unavailable',
}


def reconcile_source_states(seed_records, plans, receipts, approvals=None, run_snapshots=None,
                            unrecorded_outcomes=(), qualification_review=None):
    """Return an evidence report without changing seed records or source state.

    ``approvals`` and ``run_snapshots`` are supplied snapshots keyed by plan ID.
    A state without a matching plan fingerprint is retained as unbound evidence,
    never treated as proof that the current plan is approved or was run.
    """
    approvals = approvals or {}
    run_snapshots = run_snapshots or {}
    unrecorded = {row['source']: row for row in unrecorded_outcomes}
    seed_rows = deepcopy(list(seed_records))
    seed_ids = [row['baseline_id'] for row in seed_rows]
    if len(seed_ids) != len(set(seed_ids)):
        raise ValueError('duplicate seed record identity')

    plans = list(plans)
    plan_ids = [row['id'] for row in plans]
    if len(plan_ids) != len(set(plan_ids)):
        raise ValueError('duplicate plan identity')
    plan_by_id = {row['id']: row for row in plans}
    plan_refs = {row['id']: sorted(set(row.get('record_ids', ())) & set(seed_ids)) for row in plans}
    receipt_ids = set(receipts)
    approval_ids = set(approvals)
    run_ids = set(run_snapshots)

    reconciled = []
    for ident, plan in sorted(plan_by_id.items()):
        fingerprint = plan.get('fingerprint')
        receipt = receipts.get(ident)
        missing = unrecorded.get(ident)
        plan_eligible = (plan.get('wired') is True and plan.get('access') == 'public_allowed'
                         and plan.get('auth_required') is False)
        receipt_matches = bool(plan_eligible and receipt and fingerprint
                               and receipt.get('fingerprint') == fingerprint
                               and receipt.get('endpoint') == plan.get('endpoint')
                               and receipt.get('adapter') == plan.get('adapter_id'))
        missing_matches = bool(missing and fingerprint
                               and missing.get('fingerprint') == fingerprint
                               and missing.get('endpoint') == plan.get('endpoint')
                               and missing.get('adapter') == plan.get('adapter_id'))
        qualification = ('qualified' if receipt_matches else
                         'stale_receipt' if receipt else
                         'outcome_not_recorded' if missing_matches else 'no_receipt')

        approval = approvals.get(ident)
        approval_fp = ((approval.get('fingerprint') or approval.get('plan_fingerprint'))
                       if isinstance(approval, dict) else None)
        approval_state = approval.get('state') if isinstance(approval, dict) else approval
        if approval_state == 'approved' and approval_fp == fingerprint and receipt_matches:
            admission = 'approved'
        elif approval_state == 'approved':
            admission = 'approved_unbound'
        elif receipt_matches:
            admission = 'qualified'
        elif plan.get('wired') and plan.get('access') in {'public_allowed', 'authorized_optional'} and plan.get('auth_required') is False:
            admission = 'eligible'
        else:
            admission = 'candidate'

        run = run_snapshots.get(ident)
        run_fp = ((run.get('fingerprint') or run.get('plan_fingerprint'))
                  if isinstance(run, dict) else None)
        run_state = run.get('state') if isinstance(run, dict) else run
        run_binding = ('matched' if run_state is not None and run_fp == fingerprint and fingerprint
                       else 'unbound' if run_state is not None else 'no_snapshot')
        reconciled.append({
            'plan_identity': {'id': ident, 'fingerprint': fingerprint},
            'record_ids': plan_refs[ident],
            'qualification_state': qualification,
            'qualification_evidence': ({'endpoint': receipt.get('endpoint'), 'adapter': receipt.get('adapter'),
                                        'fingerprint': receipt.get('fingerprint'), 'reviewed_on': receipt.get('reviewed_on'),
                                        'scope': receipt.get('scope'), 'access_basis': receipt.get('access_basis'),
                                        'sample_published_at': receipt.get('sample', {}).get('published_at'),
                                        'sample_title': receipt.get('sample', {}).get('title'),
                                        'matches_current_plan': receipt_matches}
                                       if receipt else
                                       {'endpoint': missing['endpoint'], 'adapter': missing['adapter'],
                                        'fingerprint': missing['fingerprint'], 'outcome': missing['outcome'],
                                        'checked_at': missing['checked_at'], 'reason': missing['reason']}
                                       if missing_matches else None),
            'admission_state': admission,
            'approval_state': approval_state if approval_state else 'not_approved',
            'approval_binding': 'matched' if admission == 'approved' else ('unbound' if approval_state == 'approved' else 'none'),
            'run_state': run_state,
            'run_outcome': RUN_OUTCOME.get(run_state),
            'run_binding': run_binding,
        })

    return {
        'seed_record_count': len(seed_rows),
        'seed_record_ids': seed_ids,
        'seed_records_without_plan': sorted(set(seed_ids) - {r for refs in plan_refs.values() for r in refs}),
        'qualification_review': deepcopy(qualification_review),
        'plans': reconciled,
        'unmatched_receipt_ids': sorted(receipt_ids - set(plan_ids)),
        'unmatched_approval_ids': sorted(approval_ids - set(plan_ids)),
        'unmatched_run_snapshot_ids': sorted(run_ids - set(plan_ids)),
    }
