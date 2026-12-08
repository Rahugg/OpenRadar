# Design: Staged editorial contracts within current production limits

## Production path and compatibility map

| Concern | Authoritative production path | Evidence |
| --- | --- | --- |
| Freeze selected materials and provenance | `editions.freeze` in `src/radar/editions.py` | `tests/test_editions.py` |
| Stable event/story grouping and bounded fragments | `_plan`, `_evidence`, `StoryUnit` in `editions.py` | `test_oversized_story_parts_keep_one_identity_and_render_once`, `test_duplicate_input_does_not_duplicate_evidence_or_story_identity` |
| Story and overview response validation | `_schema`, `_validate`, `_overview_evidence` in `editions.py`; `validate_story` in `src/radar/newspaper.py` is a validator, not the production orchestrator | `tests/test_editions.py` |
| Attempts, cache, deadlines, cancellation, finalization | `_reserve`, `_finish`, `_cache_key` in `editions.py`; `BackgroundCollection._finalize_at_deadline` in `src/radar/background.py` | `tests/test_editions.py`, `tests/test_digest_recovery_review.py` |
| Persisted issue status and delivery outbox | `src/radar/app.py`, `src/radar/background.py`, and `src/radar/articles.py` | `tests/test_explicit_issue_statuses.py`, `tests/test_digest_recovery_review.py` |

`src/radar/newspaper.py` contains legacy helpers that production still calls
for narrow validation and normalization. It is not a second analysis pipeline.
The active profile before this change is
`durable-edition-13-story-centered-editions`; the new structured response uses
`durable-edition-14-bounded-local-editorial-pipeline`. Profile-bound cache
entries therefore cannot cross versions. Unfinished v13 analysis jobs fail
closed on profile mismatch and must be restarted as a new frozen job; their
attempts are never reused as checked v14 work. Completed saved v13 issues remain
readable and partial status rendering remains covered by the issue-status
migration tests. No general in-place profile migration is performed.

Production is `src/radar/editions.py`; `newspaper.py` is legacy compatibility,
not a second release pipeline. Freeze selected corpus and provenance first.
Python performs deterministic reference grouping, stable fragment planning,
source/link resolution, validation, accounting, persistence and finalization.
The local model receives bounded untrusted text and evidence IDs only.

The persisted edition profile advances to v14 to invalidate older cache data.
Its work-unit contract v1 expresses editorial stages through a single
structured response per existing story work-unit attempt: evidence/claim
extraction, dossier and Russian composition. Python resolves source relations
from frozen metadata, applies deterministic comparisons, and validates all
returned IDs and schema. The bounded overview is a separate existing unit over
checked dossiers, capped at seven selected stories and 1800 characters as
architecture documents. No stage may silently add a charged call. All input
fragments are either represented, intentionally
excluded with reason, empty, rejected, or pending in the omission ledger; a
seven-story presentation cap happens only after feasible corpus analysis.

Work-unit contract v1 MUST preserve `editions.py` limits and recovery: 4 charged calls
per pass; 60 per job; at most 2 attempts per unit; 60-second inter-pass pause;
60-minute absolute deadline; frozen-evidence/model/profile cache identity;
per-attempt persistence; SQLite-only bounded finalizer; cancellation
serialization; durable outbox. A genuinely multi-call stage design requires a
separately versioned profile/budget and explicit migration/change; it is not
part of this change. No-AI is a labelled excerpt mode. Cloud inference is
explicit opt-in only.

Compatibility: v14 cache identity prevents paragraph-only cached results from
being reused as structured dossiers, and an older frozen job cannot resume
under the new profile. Saved article JSON is additive: legacy reports without
`fragment_accounting` remain readable and render their saved checked sections,
links, omission reasons and partial status. The existing `omitted_parts`
count remains available; `fragment_accounting` adds explicit checked,
excluded, rejected and pending counts. No existing saved report is rewritten.

Offline implementation behavior: configured no-AI mode uses deterministic,
source-linked excerpts and makes no model call. The durable editorial path
uses the explicitly configured local model; provider verification or attempt
failure does not fall back to cloud. Attempt failures retry within the fixed
budget, then retain checked stories and label unprocessed work in the partial
report. Cancellation/interruption and deadline attempts without checked
responses are pending in fragment accounting. A local-model verification
failure before any model identity is frozen finalizes as a partial edition
containing clearly labeled, source-linked excerpts from the frozen corpus. If bounded analysis ends with
no checked stories because of a failure, attempt limit, or deadline, the same
excerpt fallback is used. Existing omission reasons and deterministic story
IDs remain attached. These paths make zero inference/provider calls after the
failure and save idempotently; a request requiring an expected model identity
rejects a model-free saved excerpt issue. No-AI fallback does not apply when
the frozen corpus has no eligible materials.

## Quality claims remain gated

The proposed editorial score weights are evaluation hypotheses, not validated
quality measures or runtime ranking signals. Offline schema, grounding-ID and
accounting tests establish contract behavior only; they do not establish
semantic accuracy. Any model-quality claim is blocked until the separate
`editorial-acceptance-gates` process records an actual bounded local-model run,
independent human reviews and adjudication that meet its release thresholds.
