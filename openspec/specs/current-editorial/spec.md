# Current editorial contract

Based on README.md, ARCHITECTURE.md and `docs/telegram.md`. Requirements here
describe the intended contract; acceptance gaps remain tracked in changes.

## Purpose

Define evidence, uncertainty, and source provenance requirements for reader-facing stories.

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
Each source used by a story MUST have one role: `original_research`,
`official_statement`, `government_advisory`, `independent_evaluation`,
`practitioner_analysis`, `secondary_reporting`, `community_discussion`, or
`other`. Each claim MUST have one status: `observed`, `source_claim`,
`experimental_result`, `prediction`, `interpretation`, `unconfirmed`, or
`unknown`. The role describes the source; status describes the claim. Python
MUST validate enum values and source/evidence IDs. The renderer MUST show
attribution or uncertainty whenever status is not `observed` or source role
changes how the claim should be interpreted. It MUST NOT treat repeated copies
of a joint statement as independent corroboration.

#### Scenario: Sources repeat one official statement
- GIVEN multiple publishers reproduce the same joint statement
- WHEN the story describes corroboration
- THEN it MUST identify the common origin rather than count copies as
  independent confirmation

### Requirement: Rank stories with a reproducible significance score
The issue planner MUST assign each eligible story four ordinal signals from 0
to 3: evidence strength, practical impact, relevance to the active radar, and
novelty in the reporting window. Signal definitions MUST be versioned in the
editorial profile. The score MUST be calculated exactly in integer hundredths
as `35*relevance + 30*impact + 25*evidence_strength + 10*novelty`; uncertain
claims MUST cap evidence strength at 1 until corroborated or resolved.
Engagement MUST NOT affect the score. Stories MUST be ordered by descending
score, descending evidence strength, publication time ascending, then stable
story identity ascending. An editor override MUST come from a trusted
non-model input, default to none, and use a bounded reason and reader-visible
explanation. Model output MUST NOT set or change an editorial override.
The trusted override map MUST be validated against the frozen story identities
and preserved unchanged across resumptions of that analysis job.

#### Scenario: Equal evidence and profile produce a stable ranking
- GIVEN eligible stories with fixed evidence, profile, and overrides
- WHEN the issue planner computes significance
- THEN it MUST assign the same score and deterministic order

### Requirement: Assign evidence-supported categories
Each story MUST have one primary category from `ai_tools`, `ai_security`,
`ai_research`, `ai_engineering`, `expert_opinion`, or `other_development`.
Zero or more supported secondary tags MAY use those values. Category selection
MUST use story evidence and profile rules, never source role alone. Localized
display labels MUST come from a versioned map. Categories MUST NOT duplicate
stories, and unsupported sections MUST be omitted. `expert_opinion` support
requires explicit opinion language in evidence from a practitioner-analysis
source; source role alone is insufficient.

#### Scenario: Category is unsupported by source role alone
- GIVEN a source has practitioner-analysis role but no opinion language
- WHEN its story category is assigned
- THEN the story MUST NOT be categorized as `expert_opinion` on role alone

### Requirement: Default the standard AI Engineering edition to Russian
The standard AI Engineering edition MUST use Russian explanatory prose unless
the user overrides the language. It MUST preserve source-supported names,
technical terms, numbers, claims, uncertainty, limitations and citations.

#### Scenario: User does not override the standard language
- GIVEN the standard AI Engineering edition is requested without a language override
- WHEN explanatory prose is rendered
- THEN it MUST be in Russian while preserving source-supported details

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
The editorial filter MUST reject release-only noise as substantive stories.
Routine versions, changelogs, commits, automated notices and release-only
announcements MUST NOT be presented as substantive stories. A meaningful
capability or research result MUST remain eligible when a release is merely its
publication context.

#### Scenario: A release includes a substantive new capability
- GIVEN an announcement contains evidence of a meaningful technical change
- WHEN editorial filtering runs
- THEN the meaningful change MAY be considered
- AND the version number MUST NOT be the story's substance

### Requirement: Return bounded structured story dossiers
The local edition response schema MUST require `claims`, `limitations`, and
`unknowns` alongside the existing paragraphs. Dossier text MUST cite evidence
IDs from the assigned work unit. Python MUST reject unknown IDs, resolve
publication URLs and source relations from frozen corpus metadata, and keep
the source-relation map authoritative. The report MUST expose exact planned,
checked, excluded, rejected, and pending fragment counts whose accounted total
equals the plan. A budget-deferred fragment MUST remain pending and MUST NOT
be labelled rejected.
Cancellation, interruption, and charged deadline attempts without a checked
response MUST also remain pending. Invalid or grounding-rejected responses
remain rejected and retain their reason.
Overview inclusion IDs MUST be resolved from the checked stories selected by
Python.

The validator requires the structured fields for this profile, and reusable
story-cache entries preserve them under the profile-versioned cache identity.
Lexical checks and evidence IDs do not prove entailment or completeness. Human
editorial acceptance and live-model evaluation remain open.

#### Scenario: A bounded dossier accounts for its assigned work unit
- GIVEN a frozen work unit contains eligible fragments and the local model returns a dossier
- WHEN Python validates the response
- THEN each cited evidence ID MUST belong to that work unit
- AND planned, checked, excluded, rejected, and pending counts MUST account for every fragment
- AND any budget-deferred fragment MUST remain pending
