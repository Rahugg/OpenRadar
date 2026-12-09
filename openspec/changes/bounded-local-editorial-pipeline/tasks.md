# Tasks

## 1. Align with production architecture
- [x] 1.1 Audit `editions.py` production path and `newspaper.py` legacy path; document which behavior is authoritative.
- [x] 1.2 Map frozen corpus, fragment planning, evidence IDs, work units, overview, retry/cache identity, deadline finalizer, cancellation and outbox.
- [x] 1.3 Confirm work-unit contract v1 keeps 4 calls/pass, 60 calls/job, two attempts/unit, 60-second pauses and 60-minute deadline; persisted edition profile advances to v14 for cache invalidation.
- [x] 1.4 Specify report/profile compatibility: v14 invalidates prior profile cache entries, unfinished older-profile jobs fail closed, and completed saved issues remain readable; offline coverage exercises profile mismatch and saved partial rendering.

## 2. Implement the versioned work-unit contract
- [x] 2.1 Define the bounded response schema for claims, kinds, evidence IDs, paragraphs, category/tags, limitations and unknowns; source relations remain Python-owned.
- [x] 2.2 Define deterministic grouping/chunk order and stable IDs over the entire frozen selected corpus.
- [x] 2.3 Keep extraction, comparison, dossier and composition within one existing charged response per story unit; overview remains the existing bounded overview unit.
- [x] 2.4 Ensure seven-story display cap applies after feasible analysis and all remaining candidates are accounted.
- [x] 2.5 Keep URL/source-relation resolution Python-authoritative and reject unknown dossier evidence IDs.
- [x] 2.6 Use deterministic labeled excerpts from the frozen corpus when local verification fails before a model identity is established, or when bounded analysis ends with no checked stories after failure/attempt/deadline exhaustion. Preserve omission reasons and IDs, make no provider fallback, and allow idempotent saved-issue reload; expected-model requests reject model-free fallback issues.
- [x] 2.7 Bind dossier cache payload to the existing corpus/evidence, model, language and profile-version identity; preserve claims, limitations and unknowns on reuse.

## 3. Verify all-corpus accounting and compatibility
- [x] 3.1 Add offline fixtures exceeding bounded fragment/context and display limits; verify every input unit is represented or has a stable omission reason.
- [x] 3.2 Verify checked stories survive another unit or overview failure in offline fixtures; `test_cancellation_after_checked_story_preserves_it_across_restart` confirms a checked story remains saved while the later cancelled unit remains pending after database restart.
- [x] 3.3 Verify resume preserves charged attempts; deadline finalization adds no attempts or inference calls; cancellation, interruption and deadline-without-result remain pending in fragment accounting.
- [x] 3.4 Verify a legacy saved partial issue loads through the status schema migration and renders checked content, omission reason, range, links and incomplete status.
- [x] 3.5 Treat score weights as evaluation hypotheses. Offline tests make no quality claim; any actual claim remains blocked until the separate `editorial-acceptance-gates` process passes its local-model and independent-review thresholds. Those empirical and human-review tasks remain open in that proposal.
