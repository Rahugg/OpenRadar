# Tasks

- [x] Audit discovery eligibility, publication selection, and bounded linked-article scopes. Existing policy path remains in `src/radar/articles.py`, `src/radar/publications.py`, and `src/radar/app.py`; event analysis receives only the already-selected, collected corpus.
- [x] Define deterministic event lead eligibility and stable evidence IDs. `src/radar/events.py` retains unfamiliar authors, explicit undated state, provenance, and candidate uncertainty; routine releases, bots, and low-content notices are excluded.
- [x] Version conservative event matching and persist exact relationship reasons. `event-links-entity-action-time-2` records explicit references or shared named entity/action/event-term/time matches; ambiguous items remain separate with `possible_related` reasons.
- [x] Preserve duplicate, common-origin, source, date, and channel provenance without claiming independent corroboration.
- [x] Freeze event bundles with the edition and pass matching evidence context into the story-centered composer; retain unresolved link outcomes and contradiction assessment status.
- [x] Preserve lead and explicitly linked-original evidence IDs plus source/channel provenance rows in the prompt; only local model evidence IDs are citable.
- [x] Select the referring item as lead for one-way exact references; use and label deterministic display fallbacks for mutual/non-reference groups, with linked-original IDs following the reference direction.
- [x] Keep successful fetched/cached/unchanged links in `resolved_links`; reserve `unresolved_links` for incomplete or blocked outcomes.
- [x] Reuse existing individually approved article-scope, cache, robots, cooldown, page and request-budget controls. Event discovery adds no fetch path or approval state.
- [x] Add offline fixtures for unknown authors, undated leads, routine/substantive releases, exact references, entity/action/time matches, distinct and ambiguous events, copied text, duplicate inputs, bounded windows, and provenance-preserving prompt handoff.
- [x] Add fixtures for denied, gated, unapproved, duplicate, cyclic, deferred, and over-budget links; verify freezing candidates neither activates sources nor spends outbound attempts.
- [x] Require structured contradiction proposals to cite two exact quotations from distinct URLs in the same deterministic event; validate IDs, quotes, and event identity. Store findings only as `model_proposed_unverified`.
- [x] Verify empty and missing contradiction output remain distinguishable and invalid/cross-event findings are rejected.
- [x] Verify event IDs, relationships, and story handoff against the frozen corpus; story citations remain restricted to provided evidence IDs.

## Verification evidence

- `PYTHONPATH=src:tests python3 -W error -m unittest test_event_discovery test_editions test_linked_publications -q` — 70 passed.
- `PYTHONPATH=src:tests python3 -W error -m unittest discover -s tests -q` — 555 passed, 3 skipped.
- `git diff --check` — clean.

## Acceptance boundary

The matcher and validator do not assert facts or contradictions. Contradiction findings are model proposals and remain unverified until human editorial review. No live model generation or live source/Telegram check was performed. Offline success does not prove real-world event recall or editorial quality.
