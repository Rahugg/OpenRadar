# Tasks

- [x] Audit selected-plan planning, per-source schedules, rotation, cache freshness, persistent jobs, and coverage report counters.
- [x] Define a frozen window snapshot schema: radar/preset version, window bounds, expected plan IDs/fingerprints, eligibility decisions, cache evidence, and schedule timestamps.
- [x] Implement deterministic due-set construction from approved relevant plans and configured refresh tiers; report excluded, blocked, not-due, and no-free-channel counts separately.
- [x] Reconcile every expected plan to one current coverage outcome and append-only attempt history; retain error class, timestamp, next due, cache age, and tier.
- [x] Ensure due plans deferred by budget remain in the denominator; honor all persistent request/byte/time/service limits and cooldowns.
- [x] Define complete-for-expected-set and partial edition criteria; persist denominator and exact per-plan statuses in the edition snapshot.
- [x] Ensure bounded partial editions can proceed per current architecture while visibly identifying unresolved sources; keep editorial-analysis omissions separate from source coverage.
- [x] Verify fresh cache evidence, quiet response, unavailable, pending, cooldown, budget deferral, rotation, manual exclusion, and stale/unqualified/removed plan fixtures.
- [x] Verify restart/resume retains the frozen expected set, job identity, reservations, and next-due schedule.
- [x] Specify and verify bounded background advancement using the same governor and outcome ledger.

## Verification evidence

- `PYTHONPATH=src python3 -m unittest discover -s tests -p test_active_preset_collection.py -v` — 7 passed.
- `PYTHONPATH=src python3 -m unittest discover -s tests -p test_digest_no_store.py -v` — 6 passed.
- `PYTHONPATH=src python3 -m unittest discover -s tests` — 514 passed, 3 skipped.
- `git diff --check` — clean.

All collection tests use synthetic time, local SQLite, and mocked collection outcomes. No live-source qualification or network smoke test is claimed.

## Post-archive regression follow-up

Run byte accounting is reserved in SQLite by durable run/job ID before
outbound I/O, then settled to the received body size. Failed requests release
their reservation; interrupted processes leave the worst-case reservation in
place. `test_run_byte_budget_resumes_from_persisted_usage` confirms that a
second collector process cannot exceed the byte ceiling after reopening the
same job ledger. Focused tests passed after syncing the implementation branch
with `develop`; these synthetic transports do not establish live-source
qualification or background dispatch behavior.

Cumulative active collection time is checkpointed in the persistent governor
ledger by durable job ID. Resume restores accumulated monotonic active time but
excludes process downtime. `test_active_duration_budget_accumulates_across_job_restart`
simulates the 15-minute ceiling, restarts the application, and verifies the
due source remains `run_duration` deferred without an outbound request. This
offline fixture does not certify live provider timing or background dispatch.

The complete offline partial-issue path is now exercised by
`test_partial_collection_outcomes_survive_saved_issue_rendering`: one fetched
due plan and one pending plan pass through job reconciliation, zero-attempt
edition preparation, persisted article JSON, and rendered issue text. The exact
plan outcomes and preliminary status survive each boundary. Collection output
and publication data are synthetic; no model, provider, or Telegram dispatch
was performed.

The latest per-source outcome snapshot and append-only attempt history now
commit in one SQLite transaction. `test_outcome_snapshot_and_attempt_history_commit_atomically`
injects a failure on the second history insert and verifies that neither the
first history row nor the partially updated snapshot is committed. This
protects restart reconciliation from recording only half of a collection pass.
