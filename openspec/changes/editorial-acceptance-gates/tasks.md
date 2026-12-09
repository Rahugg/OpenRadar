# Tasks

## 1. Define the evaluation artifact
- [x] 1.1 Create at least 12 publication-safe annotated cases covering every required scenario in the editorial acceptance spec.
- [x] 1.2 Add scoring guidance with 0–4 anchors for all six dimensions and material-failure examples in `evals/editorial_acceptance_rubric.md`.
- [x] 1.3 Define the required per-case outcomes for claim-to-evidence, citation membership, omission accounting, Russian/format validity and output bounds in the record contract and rubric.
- [ ] 1.4 Record actual independent reviewer scores and third-reviewer adjudication for >1-point differences; only the record format and review protocol exist.

## 2. Implement and record gates
- [x] 2.1 Add deterministic offline corpus/reviewer-record validation; reject duplicate evidence IDs, malformed annotations, and invalid/timeless run timestamps; report exactly which claims each check supports.
- [x] 2.2 Verify the opt-in local-model evaluation procedure against an actual bounded run; evidence below records the run and its limits.
- [ ] 2.3 Complete an actual model-run record with reviewer rubric scores, disagreement and decision; a bounded generation run now exists, but no human review scores or adjudication exist.
- [x] 2.4 Enforce hard failures and numerical thresholds from the spec; incomplete cases cannot pass.
- [x] 2.5 Document that synthetic success cannot establish semantic quality and no actual accepted model run means model quality remains unverified.
- [x] 2.6 Add offline regression tests proving the local evaluator does not start a model without explicit opt-in, and rejects missing run inputs or out-of-range case bounds before model startup.

## Verification evidence

- `evals/editorial_acceptance.json`: 12 synthetic annotated cases covering all required scenarios.
- `scripts/accept_editorial.py`: offline corpus and reviewer-record gate; no model/network calls.
- Malformed reviewer and adjudicator score mappings fail closed with validation errors instead of exceptions; adjudication must contain exactly the six defined score dimensions, and all reviewers must bind scores to the same output SHA-256 (`tests.test_editorial_acceptance`). The local comparison runner records each generated output digest (`tests.test_evaluate_newspaper_local`).
- Offline edge cases now require source labels for corpus evidence, account for every case in attempt counts, require zero-attempt cases to be explicitly incomplete, reject duplicate incomplete IDs, and reject blank/reused adjudicator IDs after whitespace trimming (`tests.test_editorial_acceptance`).
- Corpus schema v2 maps every meaning-critical gold detail to case-local evidence IDs; the validator rejects missing details, unknown or repeated IDs, and evidence-free details outside the empty-period case (`tests.test_editorial_acceptance`). This verifies traceability only, not semantic entailment.
- The offline validator checks the rubric's six dimension weights, shared 0–4 anchors, seven required material-failure examples, release thresholds, and run bounds; removing a required example or changing the scoring gate fails closed (`tests.test_editorial_acceptance`).
- `evals/editorial_acceptance_rubric.md`: anchors, hard gates, reviewer protocol and bounded evaluation procedure.
- `tests/test_evaluate_newspaper_local.py`: default inventory mode starts no model; actual evaluation requires explicit model-store/output arguments; invalid case bounds fail before server startup.
- On 2026-12-09, the explicit local opt-in procedure ran against the existing `qwen3.5:4b` model (digest `3b6225ff07117608fdd54a729806671494c57980272eab2b7e7dd2b972423c1c`, 3,973,456,016 bytes) with `--max-cases 2`. It made four generations (baseline and editorial profile for two held-out synthetic cases) using corpus `evals/newspaper_heldout.json` (SHA-256 `d7c93c0e515513d4e2db8546baf7485585239e15633d54fcefd1d8f84d44e374`): two outputs passed grounding/language validation and two baseline outputs failed it. Per-call durations were 7.854s, 5.987s, 3.918s, and 6.530s. The detailed output (SHA-256 `5e51ef7718378d565b7fb48c10dc57a421b42f56502a0fe6fa213798079fb7a1`, 12,224 bytes) is retained outside Git; raw generations are not committed. No weights were downloaded and no cloud provider was used. This small run verifies the opt-in procedure only; it does not establish newspaper quality or semantic entailment.
- No complete accepted model-quality record or independent reviewer scoring was supplied; proposal remains active and model quality remains unverified.
