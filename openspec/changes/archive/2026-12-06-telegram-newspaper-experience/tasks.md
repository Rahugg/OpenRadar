# Tasks

## 1. Trace every route and lifecycle
- [x] 1.1 Inventory documented routes and callbacks against `src/radar/delivery.py`; route and menu regression coverage is in `tests/test_telegram_bot.py` and `tests/test_digest_product.py`.
- [x] 1.2 Trace pairing, update idempotency, busy rejection, restart recovery, cancellation, save and outbox paths in `src/radar/delivery.py`, `src/radar/telegram_progress.py`, and existing Telegram regression tests.
- [x] 1.3 Compare documented commands to their routes; the `/latest` behavior gap is fixed and documented below.

## 2. Implement the reading flow
- [x] 2.1 Keep daily/weekly/History/Settings primary; verified by `test_menu_has_exactly_four_primary_actions_and_separate_settings`.
- [x] 2.2 Render persisted collection/editorial/delivery statuses and truthful progress; covered by `tests/test_telegram_progress.py` and `tests/test_explicit_issue_statuses.py`.
- [x] 2.3 Implement weekly chronology, changed/new/contradictory/common-origin claims, separate events, and no-trend handling. Verified by `test_weekly_editorial_result_flows_into_reader_facing_article` with dated initial/reprint/follow-up evidence and a separate story; weekly prompt directs chronology, changed views, source distinction, and trend restraint. Shared stable story identity/common-origin fields come from `story-centered-editions`.
- [x] 2.4 Preserve links and safe chunk boundaries; covered by `html_chunks` and `chunk_message` regression tests in `tests/test_digest_product.py` and `tests/test_inference_credentials_delivery.py`.
- [x] 2.5 Ensure reader/settings/diagnostic/demo routes do not unexpectedly collect; `/latest` now reads saved digest issues and is covered by `tests/test_telegram_newspaper.py`.

## 3. Verify route/state scenarios
- [x] 3.1 Offline coverage includes documented command mapping and daily/weekly job selection in `tests/test_telegram_newspaper.py`, pairing and callbacks in `tests/test_telegram_bot.py`, and quiet-window, busy, stale, restart, cancellation, failure and deferment cases across `tests/test_background_telegram.py`, `tests/test_digest_product.py`, and `tests/test_digest_recovery_review.py`.
- [x] 3.2 Saved issue and delivery behavior is covered by Telegram, explicit-status, HTML and ambiguous-send regression tests; `/latest` has two focused regression cases.
- [x] 3.3 Seven-day editorial scenarios verified by `test_weekly_editorial_result_flows_into_reader_facing_article`: saved editorial result carries story/common-origin metadata into a reader article, preserves chronology and links, separates unrelated story sections, and retains the no-trend finding.
- [x] 3.4 Updated `docs/telegram.md` to state that Telegram route, pairing, API and mobile behavior have not been live verified; offline fixtures do not claim live proof.

## Verification evidence

- Focused Telegram newspaper suite: 7 tests passed.
- Full unit/regression suite on the implementation branch: 536 passed, 3 skipped.
- `git diff --check` passed.
- Live Telegram API and mobile-client behavior remain unverified; see `docs/telegram.md`.
