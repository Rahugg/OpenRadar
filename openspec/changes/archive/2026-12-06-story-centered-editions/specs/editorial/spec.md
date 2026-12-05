# Delta for story-centered editions

## ADDED Requirements

### Requirement: Group publications by evidenced event identity
The system MUST persist a stable story identity derived from sorted canonical
publication identities and the frozen evidence digest. Python MUST auto-merge
items sharing an exact canonical publication URL or an explicit in-corpus
`canonical_url`/`references` edge. For items without such an edge, a model MAY
propose a merge only when it cites evidence IDs from both items and identifies
at least two matching event attributes among actor, action, object, location,
and event date/window. Python MUST validate IDs and attributes against the
frozen text and MUST reject title-only, topic-only, or unsupported merges.
Source relation MUST be recorded as `origin`, `independent_confirmation`,
`independent_analysis`, `secondary_report`, or `unknown`; `unknown` MUST NOT
count as independent confirmation. Shared press releases, syndicated text,
and explicit citations to one original statement MUST be marked common-origin.

#### Scenario: Explicit references connect reports
- GIVEN two collected publications have a validated canonical reference edge
- WHEN the issue is planned
- THEN they MUST be members of one story unit
- AND their source relationship MUST retain the reference provenance

#### Scenario: Separate outlets independently verify one event
- GIVEN two items describe the same actor, action, and event window
- AND the model proposes a merge with valid evidence IDs from both items
- WHEN Python validates the proposal
- THEN they MAY be one story
- AND each publication MUST remain a distinct source
- AND independence MUST be asserted only when provenance does not show a
  shared origin

#### Scenario: Similar titles describe separate events
- GIVEN titles are similar but the actor/action/object evidence conflicts or
  lacks two matching event attributes
- WHEN a merge is proposed
- THEN Python MUST keep separate story identities
- AND MUST retain the rejected-merge reason for diagnostics

#### Scenario: Reports copy one announcement
- GIVEN multiple publishers reproduce the same official announcement
- WHEN one story is composed
- THEN the items MAY be grouped
- AND the announcement MUST count as one originating claim, not independent
  corroboration

#### Scenario: A story dossier exceeds the current unit limit
- GIVEN a connected event has more evidence fragments than one current story
  unit permits
- WHEN the corpus is planned
- THEN units MUST be split deterministically by stable evidence order
- AND carry the same story identity and explicit part index
- AND the final issue MUST combine checked parts or state which parts remain
  omitted

### Requirement: Keep story identity and category unique in an issue
Every published story MUST have exactly one primary category and zero or more
secondary tags. A story identity MUST appear at most once in the issue. When
multiple units resolve to the same identity, the planner MUST order source
items by canonical URL then stable item identity, select the earliest stable
unit as the identity owner, and combine checked evidence without discarding
provenance. Category ties MUST use the ranking contract in
`evidence-ranking-and-categories`; implementation MUST NOT invent a second
story to satisfy another section.

#### Scenario: One story fits multiple categories
- GIVEN the same story supports security and infrastructure tags
- WHEN categories are assigned
- THEN it MUST have one primary category
- AND the other supported theme MAY be a secondary tag
- AND the story MUST render once

#### Scenario: Retry sees the same frozen corpus
- GIVEN an issue resumes with the same evidence and profile digests
- WHEN story identities are recomputed
- THEN identity and unit ordering MUST remain byte-for-byte stable
- AND changed evidence/profile digests MUST use a new cache identity
