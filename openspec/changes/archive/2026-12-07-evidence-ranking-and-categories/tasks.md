# Tasks

## 1. Audit and lock the profile contract
- [x] 1.1 Map existing source-kind and significance metadata in the production editor; distinguish legacy `newspaper.py` behavior. Evidence: audit table in `design.md`.
- [x] 1.2 Review and validate source-role, claim-status, score-signal, category and override enums. Evidence: `radar.editorial` contract validators and offline contract tests. Applying overrides to issue planning remains for implementation tasks.
- [x] 1.3 Version signal definitions, category labels, formula and durable story-cache identity in the editorial profile. Evidence: version constants, `_cache_key`, and cache-version regression test.

## 2. Implement and render
- [x] 2.1 Validate source role, claim status, and provenance using only frozen source metadata/evidence IDs.
- [x] 2.2 Store four ordinal score signals and compute the defined weighted score and deterministic tie-break.
- [x] 2.3 Enforce one primary category, supported secondary tags, and no duplicate story rendering.
- [x] 2.4 Render attributions, uncertainty, localized dynamic categories, and Russian default prose.

## 3. Verify
- [x] 3.1 Add offline fixtures for unsupported claims, experimental conditions, copied statements, independent corroboration, unconfirmed high-engagement rumors, tie scores, override reasons, empty categories, and release noise. Evidence: ranking fixtures cover experimental conditions, unsupported categories, weighted ties, override validation, high-engagement unconfirmed claims, and independent sources vs shared origin; `test_editions.py` covers unsupported numbers/IDs, syndicated text, source independence, and empty input; `test_personal_digest.py` and `test_digest_product.py` cover release noise. Offline fixtures do not establish live model quality.
- [x] 3.2 Assert same inputs/profile yield identical scores/order/categories.
- [x] 3.3 Confirm name, date, number, uncertainty, limitation, and citation preservation together in one Russian rendered-story fixture. Evidence: `test_russian_rendering_preserves_name_date_number_uncertainty_limit_and_citation` checks all six elements and the Russian experimental-result label. This establishes renderer preservation for the fixture; live model/editorial quality remains unverified.
- [x] 3.4 Resolve independent review findings: model output cannot set overrides; trusted non-model overrides default to none and are excluded from model caches; explicit opinion language plus practitioner role supports `expert_opinion`; weighted scores use exact integer hundredths. Evidence: `test_model_cannot_set_editorial_override_but_trusted_input_can`, `test_trusted_override_is_applied_and_never_saved_as_model_cache_metadata`, `test_expert_opinion_requires_opinion_text_and_practitioner_source`, and `test_mathematically_equal_scores_use_time_before_identity_without_float_drift`.
- [x] 3.5 Expose trusted overrides through `Application.digest`, freeze and validate them for resumable local jobs, and render their reader-facing explanation. Evidence: `test_digest_trusted_override_renders_and_remains_fixed_across_resume` checks default-none, rejection of model-set values, rendered trusted explanation, same-map resume, and changed-map rejection.
