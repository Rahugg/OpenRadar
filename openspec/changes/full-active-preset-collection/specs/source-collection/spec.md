# Delta for active-preset collection

## ADDED Requirements

### Requirement: Freeze and account for the exact expected channel set
The collection job MUST freeze the active radar/preset identity and version,
window start/end, and the expected channel set for each requested 24-hour or
168-hour reporting window before collection begins. It MUST retain the
approved exact-plan fingerprints, policy/editorial eligibility decisions,
and cache snapshot identity. A channel plan is in the expected set only when it is an approved
publication plan for that radar, relevant under its configured policy, and due
under its source refresh schedule at the job's planning time. Removed, manual-
excluded, unqualified, discovery-only, activity/release-excluded, and
policy-blocked plans MUST be reported separately as excluded/gap counts, not
silently removed from the catalog or misrepresented as checked. The frozen
set MUST NOT change when configuration or approval changes during the job.

The planner MUST account for every expected plan exactly once with one
primary outcome: `fetched`, `cache_satisfied`, `checked_quiet`, `pending`,
`deferred_cooldown`, `deferred_budget`, `deferred_rotation`,
`unavailable`, or `policy_blocked`. Each outcome MUST retain plan ID and
fingerprint, reporting window, time, and reason/next eligible time where
applicable. A retry/update MAY add attempt history but MUST NOT erase the
primary outcome lineage.

#### Scenario: Eligible set exceeds a pass budget
- GIVEN the frozen expected set has more due plans than this bounded pass can
  fetch
- WHEN the run reaches its attempt, time, provider, or byte budget
- THEN every remaining expected plan MUST be recorded as pending or deferred
  with a machine-readable reason and next due time when known
- AND no omitted plan may disappear from the denominator
- AND collection coverage MUST be incomplete

#### Scenario: Fresh cache satisfies a plan
- GIVEN a frozen expected plan has a permitted, usable cached response within
  its source-specific freshness lifetime
- WHEN the planner evaluates it
- THEN it MAY receive `cache_satisfied` without a network request
- AND coverage MUST distinguish cache reuse from a new fetch and retain the
  cache age/evidence window

#### Scenario: Configuration changes while collection runs
- GIVEN approval, preset version, or a plan fingerprint changes after the
  expected set is frozen
- WHEN the current job continues or resumes
- THEN the job MUST retain its frozen expected set and original identity
- AND a later job MUST use the updated configuration

### Requirement: Apply rotation without hiding due work
The planner MUST honor `docs/collection-policy.md` hard budgets, per-service
limits, cache TTLs, cooldowns, and tiered rotation. Rotation schedule MUST be
deterministic and recorded per plan (tier, last eligible check, next due time,
and policy basis). A plan not due under its configured tier at the frozen
planning time is outside that window's expected set and MUST be reported in a
separate not-due/rotation count; a due plan deferred because the bounded pass
cannot reach it remains in the expected denominator as `deferred_rotation` or
`deferred_budget`. Rotation MUST NOT reset request reservations or reclassify
failed/deferred work as quiet. For a reporting window, the issue MUST disclose
the rotation scope and the number of configured active plans not scheduled in
that pass.

#### Scenario: Secondary tier is scheduled on a later day
- GIVEN an approved secondary plan has a recorded next due time after this
  job's planning time under the documented rotation schedule
- WHEN the expected set is frozen
- THEN the plan MUST be reported outside the due denominator as not due for
  this pass, with its next due time and tier visible
- AND it MUST NOT be described as checked or quiet

#### Scenario: Due plans remain after tier scheduling
- GIVEN an approved plan is due but the current pass exhausts an existing
  budget before reaching it
- WHEN the pass ends
- THEN it MUST remain in the expected denominator as deferred/pending
- AND its request reservation, cooldown and next due state MUST persist across
  restart and resumption

### Requirement: Reconcile coverage per reporting window
The coverage report MUST expose an auditable denominator and counts by the
primary outcomes above, plus separately counted not-due plans, plans with no
verified free channel, and candidates not admitted. Each plan outcome MUST
include a stable plan/source ID; failures MUST include a machine-readable error
class and human-readable safe explanation. It MUST report the window bounds,
frozen preset identity/version, coverage timestamp, cache use, rotation tier,
budget/cooldown deferrals, and the applicable coverage dimension where known.
The report SHOULD also provide person, topic, source-class, and window coverage
with explicit denominators where mapping evidence exists; unmapped entities
MUST remain unknown rather than counted as covered.

Collection is complete for the frozen expected set only if every due plan is
`fetched`, `cache_satisfied`, or `checked_quiet`. Any due plan still pending,
deferred, unavailable, or policy-blocked makes collection partial. A
`checked_quiet` result means the endpoint was successfully checked and yielded
no relevant publication for this window; failure or stale cache MUST NOT be
reported as quiet. No-free-channel gaps and not-due rotation plans MUST remain
visible outside the expected denominator.

#### Scenario: A feed responds without relevant dated items
- GIVEN an expected plan is successfully checked for the requested window
- WHEN it has no matching dated publication
- THEN its outcome MUST be `checked_quiet`
- AND it MUST NOT be unavailable, unchecked, or no-free-channel

#### Scenario: Some expected plans are unresolved at cutoff
- GIVEN a bounded publication deadline arrives while one or more due plans
  remain pending, deferred, unavailable, or policy-blocked
- WHEN an edition is finalized
- THEN the edition MAY be saved with available material
- AND MUST be labeled materially partial/incomplete
- AND MUST identify unresolved plan IDs, outcome counts, denominator, causes,
  and rotation/cache scope
- AND MUST NOT call unresolved plans “no news” or describe the issue as full
  coverage

#### Scenario: All expected plans have terminal successful outcomes
- GIVEN every due expected plan is fetched, cache-satisfied, or checked quiet
- WHEN collection coverage is finalized
- THEN it MAY be labeled complete for the frozen expected set
- AND MUST still disclose not-due plans, no-free-channel gaps, and the limits
  of publisher/internet coverage

### Requirement: Maintain bounded background freshness
Background collection MUST advance due plans only while enabled and running,
using the same planner, frozen jobs, durable request governor, cache,
rotation, and outcome ledger as user-requested collection. It MUST NOT create
a new identity to reset budgets or probe early.

#### Scenario: Background work resumes after restart
- GIVEN a fixed-window job has pending work or a source is cooling down
- WHEN the application restarts
- THEN it MUST resume that job at the permitted time without resetting
  reservations, changing its expected set, or probing early
