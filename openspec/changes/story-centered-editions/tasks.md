# Tasks

## 1. Audit production behavior
- [ ] 1.1 Inventory grouping and cache identity separately in `editions.py` and legacy `newspaper.py`.
- [ ] 1.2 Record canonical URL/reference normalization and current story-unit fragment limits.
- [ ] 1.3 Define material identity, provenance relation vocabulary, and deterministic stable ordering.

## 2. Implement evidence-backed grouping
- [x] 2.1 Implement exact canonical/reference-edge grouping before any model proposal. `src/radar/editions.py::_group_details` unions canonical `Item.url` identities and validated in-corpus references before story planning; `tests/test_editions.py::EditionTests.test_canonical_url_variants_group_before_model_proposal` and `test_explicit_publication_reference_produces_stable_story_identity` verify canonical variants/reference edges and stable ordering without a merge-proposal call.
- [ ] 2.2 Validate optional merge proposals against two matching event attributes and evidence IDs from both items.
- [x] 2.3 Store origin/common-origin/independent-analysis/unknown relationships; never treat syndicated copies as independent.
- [x] 2.4 Split oversized stories into deterministic indexed units within current budgets and preserve all omission ranges.
- [x] 2.5 Enforce one story identity and primary category per issue; preserve secondary tags without duplicate rendering.

## 3. Verify deterministic outcomes
- [ ] 3.1 Add offline fixtures for explicit references, independently verified same event, common-origin copies, similar-title distinct events, conflicting event attributes, duplicate inputs, and retries.
- [ ] 3.2 Assert identity/order stability for the same frozen corpus and identity change when evidence/profile changes.
- [ ] 3.3 Verify grouping adds no model calls and stays within 4 calls/pass, 60/job, two attempts/unit, and 60-minute deadline.
- [x] 3.4 Confirm saved issue compatibility and link/provenance rendering.

Evidence for 2.4: `tests/test_editions.py::EditionTests.test_omissions_name_unchecked_story_parts`
asserts that every range omitted from an unchecked oversized story part matches
that part's deterministic fragment spans exactly.

Evidence for 2.5: `tests/test_editions.py::EditionTests.test_story_parts_keep_one_primary_category_and_union_supported_tags`
combines two synthetic checked parts under one story ID, keeps the first
primary category, unions secondary tags without duplicates, and renders one
story heading, category label, and topic line to Markdown. This verifies
deterministic aggregation/rendering, not semantic editorial quality.

Evidence for 2.3: `tests/test_editions.py::EditionTests.test_common_origin_is_not_independent_confirmation`,
`test_identical_syndicated_text_is_grouped_without_claiming_an_origin`,
`test_explicit_independent_evaluation_metadata_is_not_common_origin`, and
`test_same_event_without_supported_independence_stays_unknown` cover source
references, repeated text, explicit independent-analysis metadata, and unknown
lineage. The last case also verifies shared event facts alone do not set
`common_origin`; these are synthetic metadata rules, not claims about any live
publisher's actual lineage.

Evidence for merge-proposal input hardening: `tests/test_editions.py::EditionTests.test_merge_proposal_rejects_malformed_evidence_without_raising`
confirms non-object evidence maps, malformed evidence rows, and non-text evidence
are rejected without exceptions. `tests/test_editions.py::EditionTests.test_merge_proposal_requires_two_attributes_grounded_in_both_materials`
accepts two distinct evidence-backed attributes from each item, while
`tests/test_editions.py::EditionTests.test_merge_proposal_rejects_evidence_ids_from_only_one_material`
rejects reusing only the left item's evidence IDs for both sides. This verifies
the pure proposal validator; proposal generation/integration remains
unimplemented, so task 2.2 stays open.

Evidence for saved-payload compatibility and reader rendering:
`tests/test_telegram_newspaper.py::TelegramNewspaperTests.test_weekly_editorial_result_flows_into_reader_facing_article`
round-trips story sections through JSON, then verifies source links and
common-origin reference metadata survive into the rendered weekly article.
`tests/test_digest_product.py::DigestTests.test_weekly_story_provenance_survives_resume_and_history_reload`
pauses a weekly issue after one model call, resumes it after reopening the
application database, and verifies the exact story ID, origin/secondary-report
relations, channel provenance, saved JSON payload, and History rendering.
`tests/test_editions.py::EditionTests.test_legacy_profile_story_cache_is_ignored_after_database_reopen`
loads a persisted story-cache payload tagged with the previous edition profile,
proves current-profile analysis calls the model instead of reusing it, and
verifies the old key/profile/payload remain unchanged. These synthetic offline
checks cover persisted application payloads and safe legacy-cache invalidation.
They do not verify compatibility of a live saved issue across a real upgrade;
task 3.4 remains open for that evidence. Schema migration coverage and
human/model acceptance also remain open.

Exact grouping fixtures also distinguish explicit links from title similarity
and duplicates: `tests/test_editions.py::EditionTests.test_similar_titles_without_reference_remain_separate`,
`test_conflicting_event_facts_keep_same_title_publications_separate`, and
`test_duplicate_input_does_not_duplicate_evidence_or_story_identity`. The
broader fixture matrix remains open while independently verified same-event
merge behavior and all retry combinations are not yet fully covered.

The frozen-input integration path is covered by
`tests/test_editions.py::EditionTests.test_frozen_reference_edges_group_before_analysis_without_extra_calls`:
the existing exact-reference event edge groups before any model call, keeps the
explicit origin/secondary-report relations, leaves same-title distinct-city
events separate, and yields the same story-ID set when the frozen item order is
reversed. The complete fixture matrix and bounded multi-pass budget matrix
remain open.

The canonical-URL regression exposed order-sensitive hashing when multiple
materials tied on URL, identity, version, and source. Story identity now sorts
the complete frozen material record, and edition profile 15 prevents old cache
or job identities from being reused under the new ordering contract.

Additional offline schema-upgrade evidence: `tests/test_core.py::CoreTests.test_version_one_upgrade_preserves_saved_weekly_edition_history`
opens a synthetic version-1 database, upgrades it to version 3, and verifies
the saved report, serialized weekly edition, story identity, and origin
provenance remain intact. This verifies local SQLite upgrade compatibility;
it does not substitute for inspecting a user's real database or editorial
acceptance.
