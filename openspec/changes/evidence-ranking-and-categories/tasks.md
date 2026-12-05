# Tasks

## 1. Audit and lock the profile contract
- [ ] 1.1 Map existing source-kind and significance metadata in the production editor; distinguish legacy `newspaper.py` behavior.
- [ ] 1.2 Review the source-role, claim-status, score-signal, category, and override enums against current editorial requirements.
- [ ] 1.3 Version signal definitions, category labels, formula, and cache identity in the editorial profile.

## 2. Implement and render
- [ ] 2.1 Validate source role, claim status, and provenance using only frozen source metadata/evidence IDs.
- [ ] 2.2 Store four ordinal score signals and compute the defined weighted score and deterministic tie-break.
- [ ] 2.3 Enforce one primary category, supported secondary tags, and no duplicate story rendering.
- [ ] 2.4 Render attributions, uncertainty, localized dynamic categories, and Russian default prose.

## 3. Verify
- [ ] 3.1 Add offline fixtures for unsupported claims, experimental conditions, copied statements, independent corroboration, unconfirmed high-engagement rumors, tie scores, override reasons, empty categories, and release noise.
- [ ] 3.2 Assert same inputs/profile yield identical scores/order/categories.
- [ ] 3.3 Confirm name, date, number, uncertainty, limitation, and citation preservation in Russian fixtures.
