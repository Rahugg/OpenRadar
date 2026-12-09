# Tasks

## 1. Audit production behavior
- [x] 1.1 Inventory grouping and cache identity separately in `editions.py` and legacy `newspaper.py`.
- [x] 1.2 Record canonical URL/reference normalization and current story-unit fragment limits.
- [x] 1.3 Define material identity, provenance relation vocabulary, and deterministic stable ordering.

## 2. Implement evidence-backed grouping
- [x] 2.1 Implement exact canonical/reference-edge grouping before any model proposal.
- [x] 2.2 Validate optional merge proposals against two matching event attributes and evidence IDs from both items.
- [x] 2.3 Store origin/common-origin/independent-analysis/unknown relationships; never treat syndicated copies as independent.
- [x] 2.4 Split oversized stories into deterministic indexed units within current budgets and preserve all omission ranges.
- [x] 2.5 Enforce one story identity and primary category per issue; preserve secondary tags without duplicate rendering.

## 3. Verify deterministic outcomes
- [x] 3.1 Add offline fixtures for explicit references, independently verified same event, common-origin copies, similar-title distinct events, conflicting event attributes, duplicate inputs, and retries.
- [x] 3.2 Assert identity/order stability for the same frozen corpus and identity change when evidence/profile changes.
- [x] 3.3 Verify grouping adds no model calls and stays within 4 calls/pass, 60/job, two attempts/unit, and 60-minute deadline.
- [x] 3.4 Confirm saved issue compatibility and link/provenance rendering.

## Evidence and remaining scope

- Production grouping/cache audit: `src/radar/editions.py` owns frozen-corpus
  grouping and cache identity; `src/radar/newspaper.py` supplies reference
  extraction and legacy compatibility. `radar.core.canonical_url` provides
  canonical publication URL normalization. Current limits are 700 characters
  per evidence fragment and three fragments per story unit.
- Stable story IDs hash sorted material identities with their frozen source
  metadata/evidence digest. Units sort by part, significance, canonical URL,
  then stable item identity. Cache keys also include profile, model and
  language.
- Verified tasks: 1.1–1.3, 2.1–2.5, and 3.1–3.4. Evidence is the production code and
  offline tests in `tests/test_editions.py`; full suite results are recorded
  in the implementation PR.
- 2.2 validation is implemented by the pure `_validate_merge_proposal` helper
  and offline accepted/rejected fixtures. It requires two distinct attributes
  whose values appear in cited frozen evidence from both material identities;
  title-only, missing-ID, cross-material-ID, and unsupported-value proposals
  fail. No model proposal producer was added, per the design constraint
  against new model calls; inferred event links remain unavailable at runtime.
- 2.3 records `independent_analysis` only for the existing explicit
  `independent_evaluation` source classification. Exact copied text is marked
  common-origin with `unknown` origin; `independent_confirmation` remains
  unknown because frozen source metadata cannot prove it.
- 2.5 gives the earliest stable unit one primary category, unions valid
  secondary tags across checked parts, and removes the primary category from
  secondary tags. Current model output contains no secondary tags, so tests
  exercise preservation at the part-aggregation boundary.
- 3.1 covers explicit links, two-evidence merge proposal validation, exact
  copied text, conflicting and similar-title events, duplicate inputs, and
  resume/retry. The data model cannot prove independent confirmation; those
  publications remain separate with `unknown` relationship. Merge proposals
  are validated but not generated at runtime, per the no-extra-call design.
- 3.2 is covered by reorder/evidence-change tests and a profile-sensitive cache
  identity test. 3.3 is covered by bounded-call and resource-bound tests; the
  planner itself makes no model call. 3.4 is covered by issue resume/cache and
  source provenance output tests.


Additional offline schema-upgrade evidence: `tests/test_core.py::CoreTests.test_version_one_upgrade_preserves_saved_weekly_edition_history` opens a synthetic version-1 database, upgrades it to version 3, and verifies the saved report, serialized weekly edition, story identity, and origin provenance remain intact. This verifies local SQLite upgrade compatibility; it does not substitute for inspecting a user's real database or editorial acceptance.
