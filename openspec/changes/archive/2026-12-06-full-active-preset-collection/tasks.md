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
