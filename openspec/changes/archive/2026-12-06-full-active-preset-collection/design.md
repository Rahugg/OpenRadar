# Design: Cover the due active preset

## Fixed-window planning

At job creation, snapshot radar/preset version, requested UTC window, plan IDs
and exact fingerprints, relevance/approval/policy decisions, source refresh
schedule, and cache facts. This produces a stable expected set. Configuration
changes affect later jobs only. The expected denominator contains approved,
relevant publication plans due at that planning instant. Manual exclusions,
unqualified plans, blocked plans, discovery candidates, and editorially
excluded adapters are reported outside the denominator with explicit reasons.

## Due schedule and rotation

Interpret source-policy refresh intervals and tiers deterministically. Each
plan has a last eligible check and next due time. A plan not due at snapshot
time is a separately visible not-due rotation count; an already due plan that
cannot be reached due to request/time/service budgets remains in the expected
set with a deferred/pending outcome. Rotation never erases a due obligation,
resets a reservation, or labels an endpoint quiet. Apply global and per-service
fairness within the existing limits. Do not add new budgets or weaken
`docs/collection-policy.md`.

## Outcomes and edition status

Persist exactly one primary outcome per expected plan and window, plus append-
only attempts: fetched, cache-satisfied, checked-quiet, pending,
deferred-cooldown, deferred-budget, deferred-rotation, unavailable, or
policy-blocked. Preserve plan/source ID, fingerprint, timestamps, safe error
class, next eligible time, cache age, and rotation tier as applicable.
Complete-for-expected-set means every expected plan is fetched, cache-satisfied,
or checked-quiet. Any expected unresolved/deferred/failed outcome is partial.
No-free-channel and not-due counts remain separately visible. Persist the
coverage denominator and dimension-level mappings used by an edition so a
later catalog change cannot rewrite historical coverage.

Collection may proceed to analysis after its bounded pass and may save a
useful partial edition at its deadline, consistent with the current
`ARCHITECTURE.md` contract. It must label collection status and unresolved
channels explicitly; errors and deferrals are not “no news.” Analysis omissions
and model/article omissions are separate and owned by their respective
editorial specs; they must not be folded into the source denominator.

## Background work

Background scheduling advances the same durable job/outcome state with the
same RunLock, request identity, cache, rotation, and governor. Restart resumes
eligible work without changing the frozen denominator or probing before
cooldown/next-due time. A later request window creates a new snapshot.
