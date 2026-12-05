# Tasks

- [ ] Audit selected-plan planning, per-source schedules, rotation, cache freshness, persistent jobs, and coverage report counters.
- [ ] Define a frozen window snapshot schema: radar/preset version, window bounds, expected plan IDs/fingerprints, eligibility decisions, cache evidence, and schedule timestamps.
- [ ] Implement deterministic due-set construction from approved relevant plans and configured refresh tiers; report excluded, blocked, not-due, and no-free-channel counts separately.
- [ ] Reconcile every expected plan to exactly one primary outcome and append-only attempt history; retain error class, timestamp, next due, cache age, and tier.
- [ ] Ensure due plans deferred by budget remain in the denominator; honor all persistent request/byte/time/service limits and cooldowns.
- [ ] Define complete-for-expected-set and partial edition criteria; persist denominator and exact per-plan statuses in the edition snapshot.
- [ ] Ensure bounded partial editions can proceed per current architecture while visibly identifying unresolved sources; keep editorial-analysis omissions separate from source coverage.
- [ ] Verify fresh cache satisfaction, quiet response, unavailable, pending, cooldown, budget deferral, rotation, manual exclusion, and stale/unqualified plan fixtures.
- [ ] Verify restart/resume retains the frozen expected set, job identity, cooldowns, reservations, and next-due schedule.
- [ ] Specify and verify bounded background advancement using the same governor and outcome ledger.
