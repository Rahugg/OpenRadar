# Cover the due active preset

## Intent
Prevent a partial or arbitrary channel sample from being presented as a full
check of the requested active preset, while honoring policy and bounded
rotation.

## Scope
Freeze an exact per-job expected set of due, relevant, approved publication
plans; reconcile every member with durable per-window outcomes; distinguish
due denominator from not-due rotation plans and source gaps; expose auditable
coverage denominators/status in partial editions; resume work under the same
budgets and identity; maintain bounded background freshness.

## Approach
Use exact approved fingerprints and policy/editorial eligibility at planning
time. Respect the cache TTL, fair scheduling, rotation tiers, request/byte/time
limits, service cooldowns, and persistent governor in `docs/collection-policy.md`.
Fresh cache can satisfy an expected plan. Due work deferred by a budget stays
in the denominator; plans not due under recorded rotation stay visible outside
it. At a bounded publication deadline, an issue may use available material but
must carry a partial status and the exact unresolved coverage ledger.
