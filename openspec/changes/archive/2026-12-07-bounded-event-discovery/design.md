# Design: Bounded event discovery

## Lead and event identities

Python considers only collected substantive publications from approved
discovery plans. A lead records evidence ID, source/channel ID, author (or
unknown), publication date or explicit undated state, active-preset relevance
decision, and uncertainty. Routine version notices, automated activity,
marketing-only claims, and unsupported rumors cannot become supported events
under the current editorial policy.

Event matching is deterministic, versioned, and explainable. Match exact
canonical event/work references, or a shared canonical entity plus compatible
action/event terms inside the configured time window. Broad topical similarity,
same publisher, common wording, or model suggestion alone cannot merge items.
Ambiguous links remain separate or `possible_related`. Preserve source
lineage so syndicated/common-origin copies do not become independent
corroboration. The model can only relate supplied evidence IDs; Python checks
all IDs and does not accept model-generated URLs.

## Bounded follow-up and evidence handoff

Follow-up is allowed only for URLs explicitly present in saved approved
observations and individually approved host/path capabilities. Reuse the
existing source governor and limits in `docs/collection-policy.md`; no new
request allowance, recursive crawl, login/cookie, redirect evasion, or
alternate path guessing. Persist the event ID, candidate URL, attempted or
deferred state, machine-readable reason, and source plan fingerprint. Do not
inherit author/date from the parent page.

Provide `story-centered-editions` a stable event bundle containing lead and
related evidence IDs, provenance, dates, match-rule version/explanation,
common-origin relationships, contradictions, and unresolved link outcomes.
This change defines the handoff contract; story selection/composition and
claim validation remain owned by that change. A single-source dossier must
remain explicitly single-source and may not claim corroboration.
