# Design: Staged editorial contracts within current production limits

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
