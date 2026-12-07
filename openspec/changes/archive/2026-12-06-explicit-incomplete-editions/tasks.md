# Tasks

## 1. Map and freeze completion semantics
- [x] 1.1 Trace collection outcomes, frozen corpus, analysis attempts, finalizer, report persistence, outbox, and Telegram terminal rendering. Evidence: `src/radar/collection_jobs.py`, `src/radar/editions.py`, `src/radar/articles.py`, `src/radar/article_delivery.py`.
- [x] 1.2 Reproduce the reported two-material preliminary issue with synthetic inputs; record which selected units were checked and why others were absent. Evidence: synthetic independent-state and omission fixtures in `tests/test_explicit_issue_statuses.py`; resume/deadline cases in `tests/test_digest_recovery_review.py`.
- [x] 1.3 Specify compatibility/migration semantics for current report `complete` and omission records before adding status dimensions. Evidence: conservative legacy backfill and migration fixtures in `src/radar/articles.py` and `tests/test_explicit_issue_statuses.py`.
- [x] 1.4 Define requested-channel terminal states and confirm cache reuse counts as checked, not newly fetched. Evidence: `_collection_status()` and complete checked-empty/cache fixture in `tests/test_explicit_issue_statuses.py`.

## 2. Implement and verify
- [x] 2.1 Persist independent collection/editorial/delivery status fields; do not derive one from another. Evidence: persisted status fields and outbox settlement in `src/radar/articles.py` and `src/radar/article_delivery.py`.
- [x] 2.2 Preserve stable omissions, source links, exact ranges, and known reasons through resume/restart. Evidence: deadline/resume recovery tests in `tests/test_digest_recovery_review.py` plus omission fixture in `tests/test_explicit_issue_statuses.py`.
- [x] 2.3 Verify deadline finalization remains SQLite-only and respects current 4/60/60-minute model bounds. Evidence: existing deadline/finalization coverage in `tests/test_digest_recovery_review.py`; full suite passes.
- [x] 2.4 Verify cancellation, outbox unknown-state/no-replay, and Telegram labels for all state combinations. Evidence: outbox and progress regression suites plus explicit unknown delivery-state fixture.
- [x] 2.5 Update `docs/telegram.md` and add offline fixtures for complete, partial, empty, failed, cancelled, resumed, and ambiguous-delivery issues. Evidence: `tests/test_explicit_issue_statuses.py` and existing delivery, recovery, and Telegram progress suites.

## Verification evidence

- Focused regression suites: 41 tests passed across
  `test_explicit_issue_statuses`, `test_digest_recovery_review`, and
  `test_partial_delivery_status`.
- Full unit/regression suite: 529 tests passed, 3 skipped on develop commit
  `11759675504abbb1d776b4e7e4f03f38fa64c382` (2026-12-06).
- The implementation landed in PR #10. Live Telegram delivery remains covered
  by deterministic outbox fixtures; this suite does not verify a live bot
  pairing or Telegram network handoff.
