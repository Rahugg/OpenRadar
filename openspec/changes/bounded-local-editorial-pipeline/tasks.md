# Tasks

## 1. Align with production architecture
- [ ] 1.1 Audit `editions.py` production path and `newspaper.py` legacy path; document which behavior is authoritative.
- [ ] 1.2 Map frozen corpus, fragment planning, evidence IDs, work units, overview, retry/cache identity, deadline finalizer, cancellation and outbox.
- [ ] 1.3 Confirm that profile v1 keeps 4 calls/pass, 60 calls/job, two attempts/unit, 60-second pauses and 60-minute deadline.
- [ ] 1.4 Specify report/profile compatibility for structured schema and status-ledger additions before migration.

## 2. Implement the versioned work-unit contract
- [ ] 2.1 Define schema validation for claims, kinds, evidence IDs, paragraphs, category/tags, source relations, limitations and unknowns.
- [ ] 2.2 Define deterministic grouping/chunk order and stable IDs over the entire frozen selected corpus.
- [ ] 2.3 Keep extraction, comparison, dossier and composition within one existing charged response per story unit; overview remains the existing bounded overview unit.
- [ ] 2.4 Ensure seven-story display cap applies after feasible analysis and all remaining candidates are accounted.
- [ ] 2.5 Resolve URLs/metadata in Python only and reject unknown evidence/source IDs.
- [ ] 2.6 Define explicit no-AI excerpt output, local-model failure, cancellation, retry and partial behavior; prohibit implicit cloud fallback.
- [ ] 2.7 Bind cache identity to corpus/evidence digest, model digest, language and editorial profile version.

## 3. Verify all-corpus accounting and compatibility
- [ ] 3.1 Add offline fixtures exceeding context, story-fragment and display limits; verify every input unit is represented or has a stable omission reason.
- [ ] 3.2 Verify checked stories survive another unit or overview failure.
- [ ] 3.3 Verify resume/cancel/deadline finalization does not reset limits or perform new model/network work.
- [ ] 3.4 Verify saved-issue compatibility and partial-state rendering.
- [ ] 3.5 Treat model-quality weights as evaluation hypotheses; connect actual claims only to the separate acceptance gate.
