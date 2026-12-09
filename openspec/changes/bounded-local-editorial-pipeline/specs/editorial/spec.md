# Delta for local editorial analysis

## MODIFIED Requirements

### Requirement: Ground published claims in collected source evidence
Every factual claim in a story or overview MUST refer to one or more stable
evidence IDs from the frozen edition corpus. Python MUST resolve publication
URLs and source metadata from that corpus; model-proposed URLs MUST be ignored.
The frozen corpus MUST retain its source text, stable material identity,
publication metadata, provenance, reporting window, approval fingerprint,
profile version and content digest. Every material and source fragment MUST
end in exactly one accounted state: checked and represented, checked and
editorially excluded with a reason, omitted due to empty/non-substantive text,
or unchecked/rejected/deferred with a reason. Attempt/deadline exhaustion
MUST remain explicit and MUST NOT be converted into a successful-complete
state.

#### Scenario: A claim cites a foreign evidence ID
- GIVEN a model result cites an ID absent from its frozen work unit
- WHEN Python validates the result
- THEN the result MUST be rejected or repaired through the existing bounded
  correction attempt
- AND no model-proposed URL may be published

#### Scenario: A condition or negation changes the meaning
- GIVEN the source text contains a condition, negation, limitation or
  counterargument
- WHEN a draft materially drops or reverses it
- THEN the draft MUST fail the corresponding validation/review gate or the
  affected claim MUST be omitted

#### Scenario: Budget leaves material pending
- GIVEN relevant selected material exceeds the work feasible within the
  existing budget
- WHEN the issue reaches its bound
- THEN every pending unit MUST be present in the omission ledger with a stable
  identity and reason
- AND checked stories MUST remain publishable as an explicitly partial issue

### Requirement: Default to local Russian editorial processing
The default mode MUST use only the explicitly configured local model. No-AI
mode MAY provide labelled source-grounded excerpts and MUST say that editorial
synthesis/translation was not performed. Cloud inference requires explicit
per-radar configuration and consent and MUST NOT be an automatic fallback.

#### Scenario: Local inference is unavailable
- GIVEN the user has not enabled a cloud provider
- WHEN local inference fails or is unavailable
- THEN the issue MUST be partial or use clearly labelled no-AI excerpts
- AND MUST NOT send collected text to a cloud provider
- AND, when a frozen corpus exists but no story unit was checked, it MUST save
  source-linked excerpts from that exact frozen corpus and preserve each
  omission reason and stable story identity
- AND a repeated request for the same durable job MUST return the saved issue
  without another model verification or inference call

## ADDED Requirements

### Requirement: Use versioned structured work-unit contracts
Profile version 1 MUST keep the current production path in `src/radar/editions.py`.
Python MUST freeze and partition the corpus using stable fragment/evidence IDs.
Each story work unit MUST receive only its assigned fragments and return a
schema-validated dossier with: `claims[{text, kind, evidence_ids}]`,
`paragraphs[]`, `category`, `secondary_tags[]`, `limitations[]`, and
`unknowns[]`. Python MUST resolve source relations and URLs from the frozen
corpus; the model MUST NOT author relation metadata. The overview MUST receive
only checked story dossiers and return `claims[{text, kind, evidence_ids}]`;
Python MUST report the exact included story IDs. Python validates all IDs and
stores each attempt before another work unit starts. Claim kinds and category
values MUST use the enums in the editorial requirements. Schema/profile
changes MUST increment the profile version and invalidate incompatible cache
entries.

#### Scenario: One corpus fits multiple work units
- GIVEN frozen material partitions into multiple stable work units
- WHEN the edition is analyzed
- THEN every unit MUST be scheduled or explicitly accounted as pending,
  rejected, or excluded
- AND unit ordering and IDs MUST be stable across resume

#### Scenario: The display cap is seven stories
- GIVEN the corpus contains more than seven relevant story candidates
- WHEN analysis and display selection run
- THEN the display cap MUST apply only after all feasible work units have been
  considered
- AND candidates beyond the cap MUST have an accounted selection reason

#### Scenario: The overview is bounded
- GIVEN more checked dossiers exist than fit the current overview allowance
- WHEN overview generation runs
- THEN it MUST name the exact included checked story IDs
- AND the issue MUST disclose that the overview covers selected highlights,
  while preserving the checked story bodies

### Requirement: The production attempt, deadline, and persistence contract MUST be preserved
The production editor MUST preserve the current `editions.py` limits until an
explicitly versioned budget change is approved: at most 4 charged calls per
pass, 60 charged calls per job, two attempts per unit, the scheduled 60-second
pause between passes, and an absolute 60-minute issue deadline. A story unit's
structured dossier and prose MUST be produced within its existing bounded
attempt; orchestration MUST NOT silently add separate model calls per editorial
stage. Retries/resume MUST reuse the frozen evidence/profile identity and MUST
NOT reset attempts, source budgets, cache, or deadline. SQLite-only finalizing,
outbox behavior, cancellation serialization, and safe saved-issue
compatibility MUST remain intact.

#### Scenario: All stages fit one current unit attempt
- GIVEN the version-1 structured response contains extraction, relations,
  category, prose and limitations for one work unit
- WHEN the unit is processed
- THEN its charged-attempt count MUST increase by no more than one
- AND Python MUST persist and validate that response under the existing
  attempt rules

#### Scenario: A future design needs extra stage calls
- GIVEN a proposed profile uses more model calls per unit than the current
  contract permits
- WHEN that profile is introduced
- THEN it MUST use a new explicit profile/budget version with migration and
  cache-identity rules
- AND this change MUST NOT silently alter the current limits

#### Scenario: Deadline finalization occurs during worker activity
- GIVEN the deadline is reached while a separate worker remains busy
- WHEN the existing finalizer runs
- THEN it MUST perform no new collection or model work
- AND MUST save only checked work plus omission records in its bounded local
  transaction

### Requirement: Publish a readable evidence-led Russian newspaper
Each story MUST explain the supported development, practical significance,
technical mechanism, evidence, limitations and unknowns where supplied by the
corpus. Russian prose MUST preserve names, technical terms, numbers,
experimental conditions, caveats, counterarguments, negation and confidence.
Each story MUST link only to source publications actually used. Details and
diagnostics MUST be secondary to story text.

#### Scenario: Sources disagree
- GIVEN official claims, research and independent analysis disagree
- WHEN a story is composed
- THEN it MUST attribute each position and state the unresolved disagreement
- AND MUST NOT manufacture consensus

#### Scenario: No-AI excerpts are selected
- GIVEN no-AI mode is active
- WHEN a report is rendered
- THEN it MUST label the content as excerpts
- AND MUST NOT imply translation, comparison or editorial synthesis
