# Tasks

- [ ] Audit selected-plan planning, per-source schedules, rotation, cache freshness, persistent jobs, and coverage report counters.
- [ ] Define a frozen window snapshot schema: radar/preset version, window bounds, expected plan IDs/fingerprints, eligibility decisions, cache evidence, and schedule timestamps.
- [ ] Implement deterministic due-set construction from approved relevant plans and configured refresh tiers; report excluded, blocked, not-due, and no-free-channel counts separately.
- [ ] Reconcile every expected plan to exactly one primary outcome and append-only attempt history; retain error class, timestamp, next due, cache age, and tier.
- [ ] Ensure due plans deferred by budget remain in the denominator; honor all persistent request/byte/time/service limits and cooldowns.
- [x] Verify active-pass duration expiry leaves due plans in the denominator with `run_duration` outcomes and attempt history.
- [ ] Define complete-for-expected-set and partial edition criteria; persist denominator and exact per-plan statuses in the edition snapshot.
- [x] Verify a mixed fetched/pending due set remains partial through edition handoff, with one exact outcome per expected source and disjoint outcome counts.
- [ ] Ensure bounded partial editions can proceed per current architecture while visibly identifying unresolved sources; keep editorial-analysis omissions separate from source coverage.
- [x] Verify fresh cache satisfaction, quiet response, unavailable, pending, cooldown, budget deferral, rotation, manual exclusion, and stale/unqualified plan fixtures.
- [x] Verify restart/resume retains the frozen expected set, job identity, cooldowns, reservations, and next-due schedule.
- [ ] Specify and verify bounded background advancement using the same governor and outcome ledger.

## Evidence

The offline catalog reconciliation in `scripts/validate_runtime.py` and
`tests/test_launch_publications.py` requires every resolved channel plan to
match a checked-in manifest entry or have registry-backed record IDs. It
reports missing manifest plans and unregistered associations deterministically.
The fixture reconciles 128 manifest plans and 135 resolved catalog plans,
including seven registry-derived plans. Catalog reconciliation alone does not
establish external qualification or verify background scheduling.

`tests/test_active_preset_collection.py` also covers the existing frozen due
and not-due decisions and now verifies that a changed plan fingerprint
invalidates the old job without rewriting its manifest/snapshot or collecting
against changed configuration. This is offline proof of deterministic plan
invalidation, not a live source qualification result.

Duplicate collector rows for one expected source now fail closed as one
unavailable primary outcome, with one append-only attempt record. The focused
regression is `test_duplicate_collector_outcomes_fail_closed_with_one_attempt_record`;
this covers duplicate reconciliation only and does not complete the outcome
semantics task.

Resuming a job whose expected sources already have terminal fetched/cache
outcomes skips an empty collector pass and keeps its attempt history unchanged.
`test_resuming_terminal_job_does_not_collect_or_append_attempts` verifies this
offline; cooldown, reservation, and next-due replay still need separate checks.
When such a pass has pending linked-publication work, it now reads the durable
link queue summary without re-entering source collection; the pending count and
stored next permitted time remain visible unchanged, whether future or already
due. The regression is
`test_pending_article_does_not_delay_available_digest_and_preserves_run_identity`.

The deferred-budget resume regression now also compares the frozen window,
preset version, denominator, and source fingerprint across a retry. Its
append-only attempt ledger retains both the initial `deferred_budget` and the
later `fetched` result while the current coverage snapshot reports the latest
primary outcome. `test_wait_then_resume_keeps_reserved_attempts_cumulative`
verifies these properties with offline fixtures. This does not verify crash
recovery of transport reservations or scheduled cooldown replay.

`test_restart_keeps_snapshot_identity_and_request_reservations` seeds a
provider cooldown before freezing the job, then closes and reopens the
application. It verifies the snapshot retains the original cooldown deadline,
the request reservation and append-only attempt remain present, and the
reopened read-only scheduler reports that same future eligibility time with
`service_cooldown`; the governor rejects a reservation before that deadline
and permits one when the fixture clock reaches it. This proves local SQLite
restart persistence and deadline enforcement for one cooldown/reservation
fixture; it does not test a live provider or background timer dispatch.

This test also compares the frozen plans and expected set after resume under
the same job ID. `test_run_budget_keeps_unreached_due_plans_and_reservation_after_restart`
drives the real collector with a synthetic transport and a one-request run
limit: both due sources stay in the denominator with `deferred_budget`, one
request is reserved, and reopening the database does not permit another
request under the same job ID. This verifies only the existing request-count
run limit. The same test passes that partial collection to `begin_analysis`
with a local mock configuration and verifies its frozen edition retains the
denominator, exact per-plan outcomes, and partial status. This proves snapshot
handoff only; byte/time/provider-window budgets, bounded finalization, and full
edition integration remain open.

After syncing master at `327675a8ec7dc62afbbc3557ac1e5df3b95c19c2`, focused
collection and edition verification passed: 74 tests across
`test_active_preset_collection`, `test_digest_immediate`,
`test_linked_publications`, and `test_editions`. Strict validation of this
change passed; `git diff --check` passed. These checks do not close the
remaining budget dimensions or full edition integration work.

The fixture matrix for cache satisfaction, quiet, unavailable, pending,
cooldown, and budget outcomes is verified by
`test_due_outcomes_have_stable_primary_states`. Rotation is covered by
`test_not_due_plan_is_reported_outside_denominator` and
`test_core_and_secondary_rotation_intervals_are_frozen`. Manual exclusion,
stale/unqualified plans, and no-free-channel are covered by
`test_fresh_cache_evidence_manual_exclusion_and_unqualified_plan`. The focused
11-test `test_active_preset_collection` suite passed with strict OpenSpec
validation and `git diff --check`. These are deterministic offline fixtures;
they do not qualify live sources.

`test_duration_budget_keeps_due_sources_in_denominator` expires the active pass
before collection, verifies no transport call occurs, and checks both expected
plans retain partial `deferred_budget` outcomes plus append-only
`run_duration` attempts. The focused regression passed. This proves the
per-pass duration guard; cumulative active-time persistence across process
restart and byte-budget replay remain open.

New fixed-window snapshots now persist a deterministic `decision_counts`
summary for due, excluded, blocked, not-due, no-free-channel, and not-approved
plans. The result reuses those frozen counts rather than recounting after
collection. `test_not_due_plan_is_reported_outside_denominator` and
`test_frozen_decision_counts_cover_each_plan_exactly_once` verify due/not-due
separation and that each frozen plan belongs to exactly one decision. This is
only the frozen classification/count slice; full deterministic due-set and
outcome reconciliation remain open.

`test_mixed_fetched_and_missing_outcomes_stay_partial_in_edition_snapshot`
hands one fetched source and one missing due-source outcome through collection
and edition creation. It verifies the frozen expected set, exact per-source
`fetched`/`pending` statuses, partial collection status, disjoint counts that
sum to the denominator, and one append-only attempt per source. This is a
mixed-outcome snapshot regression, not completion of full reconciliation or
the remaining budget/scheduler work.
Run byte accounting is now reserved in SQLite by durable run/job ID before
outbound I/O, then settled to the received body size. A failed request releases
its reservation; an interrupted process leaves the worst-case reservation in
place. `test_run_byte_budget_resumes_from_persisted_usage` confirms that a
second collector process cannot exceed the byte ceiling after reopening the
same job ledger. This verifies byte accounting across restart for synthetic
transports; cumulative active-time persistence and live background dispatch
 remain open.
