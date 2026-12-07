# Tasks

## 1. Define and reconcile source states
- [ ] Define stable record/plan identities and implement/report catalog, candidate, eligible, qualified, approved, and per-run states without conflation.
- [x] Document legal state transitions, exact fingerprint fields, receipt expiry/review behavior, and fail-closed behavior on changed plans.
- [ ] Reconcile existing preset records, candidate references, eligible plans, qualification receipts, local approvals, and run outcomes without dropping seed records.
- [x] Record exact endpoint, adapter, scope, policy/access basis, sample date/content, and review evidence for each qualified plan.

## 2. Apply approval paths
- [x] Encode the documented `./run` exception only for matching qualified plans in the bundled reviewed AI Engineering publication set.
- [x] Preserve explicit manual exclusions, health/policy blocks, and excluded adapter/editorial scopes; keep discovery, article scopes, candidates, and custom plans outside the exception.
- [x] Ensure launch group approval is idempotent, local-only, separately counts examined/eligible/qualified/newly approved/retained/excluded/blocked plans, and makes no reachability claim.
- [x] Retain explicit approval for other workflows and newly added plans.

## 3. Qualify safely and report evidence
- [x] Use offline fixtures first and existing bounded authorization for network checks; never bulk-probe the seed catalog without explicit authorization.
- [x] Keep failed, restricted, undated, content-free, or mismatched candidates inactive; verify transient failures do not erase qualification or bypass cooldowns.
- [x] Test state transitions and fingerprint invalidation with fixtures, including no credential/paid fallback and no discovery auto-activation.
- [ ] Reconcile dated qualification results and report exact denominators, IDs, timestamps, outcomes, and limits without claiming future availability or complete history.
- [ ] Coordinate per-window channel outcome accounting with `full-active-preset-collection`; do not duplicate its expected-set algorithm.

## Verified in this increment

- Launch approval now reports examined plans, policy-eligible candidates, exact
  qualified plans, new and retained approvals, manual exclusions, policy and
  health blocks, and unqualified and unapproved plans separately.
- Launch approval skips new grants for restricted/stale health-blocked plans;
  manual exclusions and previously granted approvals remain distinct states.
- Verification: `tests.test_launch_publications` and
  `tests.test_publication_qualification` (11 passed); full unit/regression
  suite: 530 passed, 3 skipped. `git diff --check` passed.
- This increment enriches the 29 qualified receipts with exact scope, access,
  identity and policy evidence, and reconciles the 39-plan denominator. The ten
  absent historical results are listed with exact plan identity as
  `not_recorded`; their request outcome and timestamp remain unknown.
- Verification in this increment: 13 focused launch/qualification tests passed;
  the full suite passed (532 tests, 3 skipped); no live network requests were
  made; `git diff --check` passed.
- Exact plan fingerprint, endpoint, and adapter changes now each have regression
  coverage; a discovery-scoped plan cannot enter group approval. Existing
  unqualified-plan test verifies no credential or paid fallback and no request.
  Focused launch/qualification suite: 14 passed.
- Tasks 1.1 and 1.3 remain open for end-to-end state/report reconciliation and
  seed-record preservation evidence.
  Task 3.4 remains open because the original ten per-plan outcomes and
  timestamps were not retained. This proposal is not ready to archive.
- Qualification catalog loading now rejects inconsistent denominator arithmetic,
  overlapping or duplicate plan IDs, malformed unrecorded outcomes, and receipts
  missing scope, dated review, identity/policy evidence, or sample title.
- Verification in this increment: focused qualification and launch tests passed
  (15); runtime validation passed; strict OpenSpec validation and `git diff
  --check` passed. No live requests were made.
