# Design: Staged editorial contracts within current production limits

Production is `src/radar/editions.py`; `newspaper.py` is legacy compatibility,
not a second release pipeline. Freeze selected corpus and provenance first.
Python performs deterministic reference grouping, stable fragment planning,
source/link resolution, validation, accounting, persistence and finalization.
The local model receives bounded untrusted text and evidence IDs only.

Profile v1 expresses the editorial stages through a single structured response
per existing story work-unit attempt: evidence/claim extraction, source
relations, dossier and Russian composition. Python applies deterministic
comparisons and validates all returned IDs and schema. The bounded overview is
a separate existing unit over checked dossiers, capped at seven selected
stories and 1800 characters as architecture documents. No stage may silently
add a charged call. All input fragments are either represented, intentionally
excluded with reason, empty, rejected, or pending in the omission ledger; a
seven-story presentation cap happens only after feasible corpus analysis.

Profile v1 MUST preserve `editions.py` limits and recovery: 4 charged calls
per pass; 60 per job; at most 2 attempts per unit; 60-second inter-pass pause;
60-minute absolute deadline; frozen-evidence/model/profile cache identity;
per-attempt persistence; SQLite-only bounded finalizer; cancellation
serialization; durable outbox. A genuinely multi-call stage design requires a
separately versioned profile/budget and explicit migration/change; it is not
part of this change. No-AI is a labelled excerpt mode. Cloud inference is
explicit opt-in only.
