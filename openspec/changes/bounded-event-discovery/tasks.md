# Tasks

- [ ] Audit discovery resources, approved discovery plans, collected observation links, and individually approved article scopes.
- [ ] Define/version deterministic lead eligibility from evidence ID, date state, source provenance, active-preset relevance, and editorial exclusions.
- [ ] Define/version conservative event matching, its canonical identity/entity/action/time fields, ambiguity status, and persisted match explanation.
- [ ] Preserve common-origin/syndication lineage; ensure repeated copies do not count as independent corroboration.
- [ ] Define stable event evidence bundle and its interface to `story-centered-editions`, including contradictions and unresolved links.
- [ ] Implement/verify bounded follow-up only for explicitly approved URLs/scopes under current policy, governor, cache, cooldown, robots, request, page, size, and time limits.
- [ ] Persist duplicate/cyclic/denied/gated/unapproved/deferred links with machine-readable reason; ensure no request occurs when disallowed.
- [ ] Add offline fixtures for unfamiliar author, routine release/noise, exact match, near-match ambiguity, distinct event, common-origin copies, contradiction, denied link, duplicate/cycle, unapproved host, and budget exhaustion.
- [ ] Verify no candidate or discovered domain activates a source or changes request budgets.
- [ ] Verify single-source stories do not imply corroboration and all displayed citations resolve to collected evidence IDs.
