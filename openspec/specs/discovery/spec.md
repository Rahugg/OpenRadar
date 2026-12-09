# Current bounded event discovery contract

Based on the bounded event discovery proposal and deterministic offline
implementation. Live recall and editorial acceptance remain unverified.

## Purpose

Define how approved, collected publications become bounded event candidates,
how evidence relationships remain explainable, and how event evidence reaches
editorial review without expanding source access or claiming unsupported facts.

## Requirements

### Requirement: Discover candidate events beyond preset people
The runtime MUST evaluate substantive publications from approved discovery
channels even when the author is not in the people catalog. A lead is eligible
for event analysis only when it has a collected evidence ID, publication date
or explicit undated status, source provenance, and a deterministic match to
the selected radar's topic/relevance rules. It MUST retain candidate status
and uncertainty; an unknown author alone MUST NOT discard it. A discovery
lead MUST NOT itself establish a fact, activate a source, or be described as
independently corroborated.

#### Scenario: Discovery source reports an unfamiliar event
- GIVEN an approved discovery channel contains a substantive in-window lead
  that matches the active preset's relevance rules
- AND the author is not in the preset
- WHEN Python evaluates it
- THEN the lead MAY enter bounded event analysis with its evidence ID,
  source/channel ID, date status, and uncertainty intact
- AND the lead MUST NOT be discarded solely because the author is unknown

#### Scenario: Discovery item is only a routine release or low-evidence notice
- GIVEN a candidate is only a version number, routine changelog, automated
  notice, marketing claim, or unsupported rumor under the active editorial
  contract
- WHEN lead eligibility is evaluated
- THEN it MUST be excluded or retained only as a clearly labeled unverified
  lead, never promoted to a supported news event by discovery alone

### Requirement: Match events conservatively and deterministically
Python MUST create event relationships only from collected evidence and
deterministic, versioned match rules. At minimum, a match requires the same
canonical referenced work/event identifier, or an explicit shared canonical
entity plus compatible action/event terms within the configured time window.
The deterministic action/time path also requires a shared non-generic event
term so distinct objects from the same actor stay separate.
Topic similarity, shared publisher, syndicated text, or model-generated
similarity alone MUST NOT merge events. Ambiguous candidates MUST remain
separate or be marked `possible_related`, not silently merged. The rule version,
matched fields, time window, and evidence IDs MUST be persisted so a reviewer
can explain each relationship. The model may propose relationships only among
provided evidence IDs; Python validates every returned ID and preserves the
deterministic evidence graph.

#### Scenario: Same event has independently authored reports
- GIVEN multiple collected publications share a canonical event/work or
  satisfy the deterministic entity/action/time rule
- WHEN event matching runs
- THEN they MAY be grouped under one event candidate with each source and
  provenance preserved
- AND copies/syndications/common-origin statements MUST be marked as related
  derivatives, not independent corroboration

#### Scenario: Similar topics describe distinct events
- GIVEN two publications discuss the same broad topic but different actions,
  entities, or periods
- WHEN event matching runs
- THEN they MUST remain distinct unless the explicit match rule succeeds
- AND ambiguous matches MUST be visible as possible relations rather than
  forced merges

### Requirement: Follow only explicitly permitted related sources
The runtime MUST restrict linked-original retrieval to URLs that appear in a
saved collected observation and the exact URL, host, path scope, source
approval, access policy, capability, robots result, cache, cooldown, and
persistent request budget permit it. Discovery MUST NOT grant domain or
article-scope approval. No recursive crawl, model-generated URL, redirect
bypass, authentication, paywall bypass, or alternate-route evasion is allowed.
Denied, gated, unapproved, duplicate, cyclic, and over-budget links MUST be
persisted as not fetched with a machine-readable reason and must remain visible
to event coverage.

#### Scenario: A relevant link is disallowed
- GIVEN a discovered URL is unapproved, denied, gated, duplicate/cyclic, or
  outside budget
- WHEN follow-up is considered
- THEN no request MUST be made
- AND the link and denial/deferral reason MUST remain associated with the event
- AND the lead MUST NOT be described as corroborated by that link

#### Scenario: Linked originals provide distinct evidence
- GIVEN multiple permitted originals support, qualify, or contradict a lead
- WHEN evidence is assembled
- THEN source IDs, publication IDs, provenance, dates, and relationships MUST
  be preserved for the downstream story composer
- AND contradictions and common-origin relationships MUST remain explicit

### Requirement: Hand off event evidence to story-centered composition
For every event candidate admitted to composition, the discovery pipeline MUST
provide a stable event ID, lead evidence ID, linked-original evidence IDs,
deterministic match explanation, source provenance, corroboration lineage,
contradictions, and unresolved-link/coverage outcomes. The `story-centered-
editions` capability MUST consume that evidence bundle so multiple related
sources can produce one supported story rather than unrelated duplicate
headlines. If only one usable source exists, the story MUST state that scope
and MUST NOT imply corroboration. Event matching is not a guarantee that every
related source on the internet was found.
For a one-way explicit canonical reference between collected items, the
referring item MUST be selected as the lead and the referenced item MUST be
recorded as a linked original. Mutual references and matches without a
one-way reference MUST use a deterministic dated/input-order fallback and
label that choice as a display fallback, not evidence of source authority.
Successfully collected, cached, or unchanged linked items MUST be recorded in
a resolved-link ledger and MUST NOT appear in unresolved-link outcomes.
The model prompt MUST preserve source and channel provenance rows, and MUST
distinguish stable source evidence IDs from the model evidence IDs that are
allowed in citations.

#### Scenario: Event evidence reaches the story composer
- GIVEN an event candidate has a lead and one or more permitted related
  publications
- WHEN story composition consumes the event
- THEN one story dossier MAY cite the distinct evidence IDs and explain how
  they relate
- AND every published source link MUST resolve to evidence actually collected
- AND source coverage/contradictions MUST be retained for validation

#### Scenario: All related links are denied or deferred
- GIVEN a lead has no fetched linked original because links are denied,
  unapproved, or deferred
- WHEN the event is handed to composition
- THEN the unresolved link count and reasons MUST be included
- AND the story MUST remain single-source/unverified as applicable, or be
  omitted under editorial rules
- AND it MUST NOT imply the blocked follow-up was completed
