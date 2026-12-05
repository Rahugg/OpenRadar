# Tasks

## 1. Define and reconcile source states
- [ ] Define stable record/plan identities and implement/report catalog, candidate, eligible, qualified, approved, and per-run states without conflation.
- [ ] Document legal state transitions, exact fingerprint fields, receipt expiry/review behavior, and fail-closed behavior on changed plans.
- [ ] Reconcile existing preset records, candidate references, eligible plans, qualification receipts, local approvals, and run outcomes without dropping seed records.
- [ ] Record exact endpoint, adapter, scope, policy/access basis, sample date/content, and review evidence for each qualified plan.

## 2. Apply approval paths
- [ ] Encode the documented `./run` exception only for matching qualified plans in the bundled reviewed AI Engineering publication set.
- [ ] Preserve explicit manual exclusions, health/policy blocks, and excluded adapter/editorial scopes; keep discovery, article scopes, candidates, and custom plans outside the exception.
- [ ] Ensure launch group approval is idempotent, local-only, separately counts examined/eligible/qualified/newly approved/retained/excluded/blocked plans, and makes no reachability claim.
- [ ] Retain explicit approval for other workflows and newly added plans.

## 3. Qualify safely and report evidence
- [ ] Use offline fixtures first and existing bounded authorization for network checks; never bulk-probe the seed catalog without explicit authorization.
- [ ] Keep failed, restricted, undated, content-free, or mismatched candidates inactive; verify transient failures do not erase qualification or bypass cooldowns.
- [ ] Test state transitions and fingerprint invalidation with fixtures, including no credential/paid fallback and no discovery auto-activation.
- [ ] Reconcile dated qualification results and report exact denominators, IDs, timestamps, outcomes, and limits without claiming future availability or complete history.
- [ ] Coordinate per-window channel outcome accounting with `full-active-preset-collection`; do not duplicate its expected-set algorithm.
