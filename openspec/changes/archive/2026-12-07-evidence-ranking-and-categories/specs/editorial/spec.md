# Delta for evidence ranking and categories

## MODIFIED Requirements

### Requirement: Preserve editorial uncertainty and source distinctions
Each source used by a story MUST have one role: `original_research`,
`official_statement`, `government_advisory`, `independent_evaluation`,
`practitioner_analysis`, `secondary_reporting`, `community_discussion`, or
`other`. Each claim MUST have one status: `observed`, `source_claim`,
`experimental_result`, `prediction`, `interpretation`, `unconfirmed`, or
`unknown`. The role describes the source; status describes the claim. Python
MUST validate enum values and source IDs, and the renderer MUST show
attribution/uncertainty whenever status is not `observed` or when role changes
how the claim should be interpreted. Common-origin evidence MUST NOT be
described as independent corroboration.

#### Scenario: An official claim has no independent evidence
- GIVEN an organization makes a claim and all collected reports trace to that
  organization's statement
- WHEN the story summarizes it
- THEN it MUST be labelled as that organization's claim
- AND MUST NOT call it independently confirmed

#### Scenario: The source is a laboratory experiment
- GIVEN a paper reports a measured experimental result
- WHEN the result appears in a story
- THEN it MUST retain experimental conditions and source role
- AND MUST NOT generalize the measured outcome beyond those conditions

## ADDED Requirements

### Requirement: Rank stories with a reproducible significance score
The issue planner MUST assign each eligible story four ordinal signals from 0
to 3: evidence strength, practical impact, relevance to the active radar, and
novelty in the reporting window. Signal definitions MUST be versioned in the
editorial profile. The score MUST be calculated exactly in integer hundredths
as `35*relevance + 30*impact + 25*evidence_strength + 10*novelty`; uncertainty
MUST cap evidence strength at 1 until corroborated or explicitly resolved.
When one story spans multiple analyzed parts, each story-level signal MUST be
the maximum value for that signal among the checked parts; unchecked parts
remain subject to the edition's omission accounting.
Engagement/popularity MUST NOT enter the score. Stories MUST be sorted by
descending score, then descending evidence strength, publication time ascending, then stable
story identity ascending. An editor override MUST come from trusted non-model
input, default to none, and include a bounded reason code (`urgency`,
`user_priority`, `coverage_balance`, `chronology`) with a short reader-visible
explanation; unsupported override codes MUST fail validation. Model output
MUST NOT set or change overrides. Trusted maps MUST be checked against frozen
story identities and remain unchanged across analysis-job resumptions.

#### Scenario: High impact advisory outranks routine release
- GIVEN the advisory has higher relevance and impact scores than a routine
  version release
- WHEN the issue is ordered
- THEN the advisory MUST appear first unless a valid override reason is
  recorded

#### Scenario: Scores tie
- GIVEN two stories have equal weighted scores and evidence strength
- WHEN the issue is ordered
- THEN the earlier publication time MUST come first
- AND exact ties MUST be resolved by stable story identity

#### Scenario: Speculation appears popular
- GIVEN an unconfirmed claim has higher engagement than a sourced result
- WHEN stories are ranked
- THEN engagement MUST NOT change either score or order
- AND the unconfirmed claim MUST be labelled as such

### Requirement: Assign one primary category and supported secondary tags
The standard profile MUST choose one primary category from `ai_tools`,
`ai_security`, `ai_research`, `ai_engineering`, `expert_opinion`, or
`other_development`. Zero or more secondary tags MAY use those values.
Category selection MUST use story evidence and profile rules, never source role
alone. `expert_opinion` requires explicit opinion language from a
practitioner-analysis source. Unsupported categories MUST be omitted. Display
labels MUST be localized from a versioned label map; categories MUST NOT cause duplicate story
rendering.

#### Scenario: Evidence supports two themes
- GIVEN a story concerns model security and deployment infrastructure
- WHEN category selection runs
- THEN one category MUST be primary
- AND any second supported theme MUST be a tag
- AND the story MUST render once

#### Scenario: A category has no evidence
- GIVEN no story meets the versioned support rule for research
- WHEN sections are rendered
- THEN the research category MUST be omitted

### Requirement: Default to Russian publication language
The standard AI Engineering edition MUST use Russian for explanatory prose by
default while preserving names, technical terms, numbers, source meaning and
uncertainty.

#### Scenario: Source evidence is in English
- GIVEN the report language is not overridden
- WHEN an English source is used
- THEN the explanation MUST be in Russian
- AND names, numbers, claims and uncertainty MUST remain source-grounded
