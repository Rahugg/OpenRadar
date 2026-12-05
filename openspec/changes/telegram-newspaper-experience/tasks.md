# Tasks

## 1. Trace every route and lifecycle
- [ ] 1.1 Inventory `/start`, `/today`, `/weekly`, `/history`, `/latest`, `/settings`, `/sources`, `/status`, `/doctor`, `/demo`, buttons and callbacks.
- [ ] 1.2 Map paired-chat checks, accepted update IDs, busy rejection, durable job states, restart behavior, cancellation, save and outbox delivery.
- [ ] 1.3 Compare UI wording and route effects against `docs/telegram.md`; identify only required deltas.

## 2. Implement the reading flow
- [ ] 2.1 Keep daily/weekly/History/Settings primary and diagnostic actions secondary.
- [ ] 2.2 Render persisted collection/editorial/delivery statuses and truthful stage/terminal progress.
- [ ] 2.3 Implement weekly chronology, changed/new/contradictory/common-origin claims, separate events, and no-trend case.
- [ ] 2.4 Preserve source links while escaping and chunking at safe paragraph/story boundaries.
- [ ] 2.5 Ensure `/latest`, settings, diagnostics and demo do not start collection/inference outside their documented behavior.

## 3. Verify route/state scenarios
- [ ] 3.1 Add offline fixtures for paired/unpaired `/start`, all documented commands, daily/weekly success, quiet period, source failure/deferment, duplicate/stale/busy callback, cancellation and restart.
- [ ] 3.2 Add fixtures for saved complete/partial History, `/latest` without collection, HTML escaping, explicit rejection fallback, overlength chunking and ambiguous send without replay.
- [ ] 3.3 Verify seven-day chronology, repeated common-origin report, unrelated same-week stories, contradiction/change and unsupported trend.
- [ ] 3.4 Update `docs/telegram.md`; separately record actual Telegram/mobile verification status without presenting offline fixtures as live proof.
