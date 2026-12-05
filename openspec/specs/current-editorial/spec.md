# Current editorial contract

Based on README.md, ARCHITECTURE.md and `docs/telegram.md`. Requirements here
describe the intended contract; acceptance gaps remain tracked in changes.

## Requirements

### Requirement: Ground published claims in collected source evidence
Every factual story claim MUST be traceable to collected evidence and a real
source URL resolved by Python from collected metadata. Model-proposed URLs MUST
NOT become publication links.

#### Scenario: A claim has no supporting evidence
- GIVEN the analysis proposes a factual claim without a matching evidence ID
- WHEN the issue is validated
- THEN that claim MUST be rejected, qualified, or omitted

### Requirement: Preserve editorial uncertainty and source distinctions
The edition MUST distinguish verified observations from source claims,
interpretations, predictions and unknowns. It MUST NOT treat repeated copies
of a joint statement as independent corroboration.

#### Scenario: Sources repeat one official statement
- GIVEN multiple publishers reproduce the same joint statement
- WHEN the story describes corroboration
- THEN it MUST identify the common origin rather than count copies as
  independent confirmation

### Requirement: Give a story a stable identity across deterministic grouping
Production editorial planning MUST derive a story identity from sorted
canonical publication identities and frozen evidence. It MUST group materials
with the same canonical publication URL or an explicit in-corpus reference
edge, and preserve that edge as source provenance. An explicit reference MUST
be represented as common-origin lineage; it MUST NOT be treated as independent
confirmation. Identical normalized publication text MUST also be represented as
common-origin lineage without asserting which publisher originated it. Unknown
provenance MUST remain unknown and MUST NOT count as independent confirmation.

#### Scenario: An explicit in-corpus reference joins materials
- GIVEN one frozen material references another material's canonical URL
- WHEN the production edition is planned
- THEN both materials MUST share a stable story identity
- AND the source relationship MUST retain the reference URL and common-origin
  status

#### Scenario: Planning repeats over the same frozen evidence
- GIVEN the same materials are supplied in a different input order
- WHEN story identities and units are planned again
- THEN story identity and unit order MUST remain stable

#### Scenario: Multiple publishers copy identical text
- GIVEN two different canonical URLs contain the same normalized substantive
  publication text
- WHEN the production edition is planned
- THEN the publications MUST share one story identity
- AND each source MUST be marked common-origin with an unknown origin

### Requirement: Render one bounded story across deterministic parts
A story identity MUST render at most once in an issue and MUST have one primary
category with zero or more secondary tags. When checked units for one story
provide secondary tags or additional categories, the issue MUST preserve them
as tags without duplicating the story. If its evidence exceeds the current
story-unit limit, the planner MUST split evidence in stable order and record a
shared story identity and part index for each unit. The issue MUST retain exact
omission ranges and identify the story parts that remain unchecked.

#### Scenario: One story spans multiple checked units
- GIVEN an explicit-reference group exceeds one story unit
- WHEN all its units are checked
- THEN the issue MUST render one story with all checked part indices

#### Scenario: A story part remains unchecked
- GIVEN a bounded run checks only some units of a story
- WHEN the issue is returned
- THEN omitted evidence ranges MUST identify the story identity and unchecked
  part index

### Requirement: Record only supported source relationships
The issue MUST record `origin`, `secondary_report`, `independent_analysis`,
`independent_confirmation`, or `unknown` as source relationships. Explicit
independent-evaluation metadata MAY support `independent_analysis`. The planner
MUST leave unsupported relationships `unknown`; it MUST NOT infer independent
confirmation from different URLs or repeated text. Identical normalized text
and explicit reference copies MUST be marked common-origin.

#### Scenario: A source is classified as an independent evaluation
- GIVEN source metadata explicitly classifies a publication as an independent
  evaluation
- WHEN it references the evaluated publication in its own analysis
- THEN its relationship MUST be `independent_analysis`
- AND the reference alone MUST NOT mark the analysis as a common-origin copy

#### Scenario: Independent confirmation cannot be established
- GIVEN separate URLs have no verified provenance showing independent work
- WHEN their relationship is recorded
- THEN it MUST remain `unknown`
- AND MUST NOT be reported as independent confirmation

### Requirement: Avoid release-noise headlines
Routine versions, changelogs, commits, automated notices and release-only
announcements MUST NOT be presented as substantive stories. A meaningful
capability or research result MUST remain eligible when a release is merely its
publication context.

#### Scenario: A release includes a substantive new capability
- GIVEN an announcement contains evidence of a meaningful technical change
- WHEN editorial filtering runs
- THEN the meaningful change MAY be considered
- AND the version number MUST NOT be the story's substance
