# Tasks

## 1. Audit production behavior
- [ ] 1.1 Inventory grouping and cache identity separately in `editions.py` and legacy `newspaper.py`.
- [ ] 1.2 Record canonical URL/reference normalization and current story-unit fragment limits.
- [ ] 1.3 Define material identity, provenance relation vocabulary, and deterministic stable ordering.

## 2. Implement evidence-backed grouping
- [ ] 2.1 Implement exact canonical/reference-edge grouping before any model proposal.
- [ ] 2.2 Validate optional merge proposals against two matching event attributes and evidence IDs from both items.
- [ ] 2.3 Store origin/common-origin/independent-analysis/unknown relationships; never treat syndicated copies as independent.
- [x] 2.4 Split oversized stories into deterministic indexed units within current budgets and preserve all omission ranges.
- [ ] 2.5 Enforce one story identity and primary category per issue; preserve secondary tags without duplicate rendering.

## 3. Verify deterministic outcomes
- [ ] 3.1 Add offline fixtures for explicit references, independently verified same event, common-origin copies, similar-title distinct events, conflicting event attributes, duplicate inputs, and retries.
- [ ] 3.2 Assert identity/order stability for the same frozen corpus and identity change when evidence/profile changes.
- [ ] 3.3 Verify grouping adds no model calls and stays within 4 calls/pass, 60/job, two attempts/unit, and 60-minute deadline.
- [ ] 3.4 Confirm saved issue compatibility and link/provenance rendering.

Evidence for 2.4: `tests/test_editions.py::EditionTests.test_omissions_name_unchecked_story_parts`
asserts that every range omitted from an unchecked oversized story part matches
that part's deterministic fragment spans exactly.

Evidence for merge-proposal input hardening: `tests/test_editions.py::EditionTests.test_merge_proposal_rejects_malformed_evidence_without_raising`
confirms non-object evidence maps, malformed evidence rows, and non-text evidence
are rejected without exceptions. Optional merge proposal generation/integration
remains unimplemented; task 2.2 stays open.

Evidence for saved-payload compatibility and reader rendering: `tests/test_telegram_newspaper.py::TelegramNewspaperTests.test_weekly_editorial_result_flows_into_reader_facing_article`
round-trips story sections through JSON, then verifies source links and
common-origin reference metadata survive into the rendered weekly article.
Full persisted History/upgrade compatibility remains to be verified, so task
3.4 stays open.

Additional persisted restart evidence: `tests/test_digest_product.py::DigestTests.test_weekly_story_provenance_survives_resume_and_history_reload`
pauses a weekly issue after one model call, resumes it after reopening the
application database, and verifies the exact story ID, origin/secondary-report
relations, channel provenance, saved JSON payload, and History rendering.
Upgrade/migration compatibility and human/model acceptance remain open.
