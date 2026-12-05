# Tasks

## 1. Map and freeze completion semantics
- [ ] 1.1 Trace collection outcomes, frozen corpus, analysis attempts, finalizer, report persistence, outbox, and Telegram terminal rendering.
- [ ] 1.2 Reproduce the reported two-material preliminary issue with synthetic inputs; record which selected units were checked and why others were absent.
- [ ] 1.3 Specify compatibility/migration semantics for current report `complete` and omission records before adding status dimensions.
- [ ] 1.4 Define requested-channel terminal states and confirm cache reuse counts as checked, not newly fetched.

## 2. Implement and verify
- [ ] 2.1 Persist independent collection/editorial/delivery status fields; do not derive one from another.
- [ ] 2.2 Preserve stable omissions, source links, exact ranges, and known reasons through resume/restart.
- [ ] 2.3 Verify deadline finalization remains SQLite-only and respects current 4/60/60-minute model bounds.
- [ ] 2.4 Verify cancellation, outbox unknown-state/no-replay, and Telegram labels for all state combinations.
- [ ] 2.5 Update `docs/telegram.md` and add offline fixtures for complete, partial, empty, failed, cancelled, resumed, and ambiguous-delivery issues.
