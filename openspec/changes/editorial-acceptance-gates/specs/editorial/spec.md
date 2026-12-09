# Delta for editorial acceptance

## ADDED Requirements

### Requirement: Separate deterministic contract checks from quality evidence
Every release/evaluation claim MUST identify the evidence class: synthetic
fixture, deterministic offline validation, actual local-model generation, or
human-reviewed generation. Synthetic/offline results MUST NOT claim semantic
truth, complete news coverage, translation quality, or model quality. The
record MUST identify the exact code revision, profile/schema version, model
name and digest when applicable, corpus digest, reporting language, date,
attempt count, failures, and reviewer outcome. Public evaluation corpora MUST
be synthetic or explicitly cleared for publication; private user reports,
credentials, databases and model weights MUST NOT be copied to the repository.

#### Scenario: Offline checks pass
- GIVEN all deterministic checks pass on synthetic fixtures
- WHEN the result is reported
- THEN it MUST state that only the named contracts were verified
- AND MUST NOT say editorial quality is accepted

#### Scenario: A model run is recorded
- GIVEN a user explicitly starts a bounded local-model evaluation
- WHEN results are recorded
- THEN the record MUST include the model/profile/corpus identities, actual
  charged attempts, time bound, failures and review decision
- AND MUST contain no credentials or private report text

### Requirement: Evaluate a fixed representative corpus with a defined rubric
The acceptance corpus MUST contain at least 12 publication-safe cases with
source text and gold evidence annotations. Every meaning-critical gold detail
MUST map to one or more stable evidence IDs from that case; empty-period details
MUST explicitly map to an empty list. The offline validator checks annotation
completeness and membership, not whether a source semantically entails a detail.
Cases MUST cover: direct factual claim,
contradictory sources, shared-origin duplicates, independent corroboration,
experimental conditions, negation/limitation, technical mechanism, numerical
result, English-to-Russian translation, low-relevance release noise, empty
period, and analysis-budget truncation. A reviewer MUST score each generated
case on a 0–4 scale for factual accuracy, technical meaning, important-detail
retention, Russian naturalness, source use, and structure. Default weighted
score uses the brief's proposed weights (25/25/20/15/10/5) and MUST be labelled
an evaluation policy, not an objective truth measure.
Each review MUST record a SHA-256 digest of the exact candidate output scored;
the two independent reviewers and any required adjudicator MUST refer to the
same digest for that case. Raw output remains outside the review record.

For release acceptance, every factual claim MUST have valid evidence/source
membership, there MUST be zero materially false or reversed claims, zero
fabricated citations, and zero unaccounted relevant inputs. Mean weighted score
MUST be at least 3.5/4, each dimension mean MUST be at least 3/4, and no case
may score below 2/4 in factual accuracy or technical meaning. Two reviewers
MUST score independently; disagreement greater than one point on any dimension
MUST be adjudicated and recorded. A failed gate blocks a quality claim and
requires a new bounded run after the profile is changed.

#### Scenario: The model omits an important limitation
- GIVEN a gold annotation marks a limitation as meaning-critical
- WHEN the generated issue omits it or reverses its effect
- THEN factual accuracy or technical meaning MUST fail the case
- AND the release gate MUST fail regardless of the weighted average

#### Scenario: Reviewers disagree
- GIVEN two reviewers differ by more than one point on a dimension
- WHEN acceptance is decided
- THEN a third reviewer MUST adjudicate the item
- AND the final score and rationale MUST be retained

#### Scenario: Evaluation corpus does not fit the global run bound
- GIVEN completing the fixed corpus needs more than 60 charged attempts or 60
  minutes in total
- WHEN the evaluation is planned or reaches that bound
- THEN the evaluation MUST stop and mark unfinished cases incomplete
- AND it MUST NOT split the corpus into jobs to evade the global 60-attempt or
  60-minute evaluation bound
- AND it MUST preserve the per-pass limit of 4 calls and two attempts per unit

### Requirement: Require explicit bounded local-model evaluation
Actual model-quality evaluation MUST be opt-in, local-only by default, and
bounded to one issue job under the production limit of at most 4 calls per
pass, 60 charged calls, two attempts per unit and 60 minutes. Cloud evaluation
requires separate explicit user configuration and consent and MUST never be a
fallback. Evaluation MUST record incomplete/failed cases, not silently discard
them. Fine-tuning MUST NOT be required for ordinary installation or acceptance.

#### Scenario: Local model fails midway
- GIVEN the model run reaches a deadline or attempt limit before all corpus
  cases finish
- WHEN results are reviewed
- THEN unfinished cases MUST count as unscored/incomplete, not pass
- AND the report MUST make no complete acceptance claim

#### Scenario: No model run is authorized
- GIVEN only offline verification is authorized or available
- WHEN release readiness is reported
- THEN the project MAY report offline contract status
- AND MUST state that actual model quality remains unverified
