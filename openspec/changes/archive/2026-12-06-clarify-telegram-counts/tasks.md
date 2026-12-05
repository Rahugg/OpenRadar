# Tasks

## 1. Trace the counters
- [x] 1.1 Inventory counters in preflight, progress, issue coverage, `/status`, `/sources`, History and docs; identify surfaces with no count output.
- [x] 1.2 Record producer, unit, scope, persistence/reset, and source-of-truth in the counter glossary in `docs/telegram.md`.
- [x] 1.3 The reported `102` has no exact output; marked unresolved and omitted as a numeric claim.
- [x] 1.4 Distinguish materials, analysis units, source fragments, channel plans, requests, model attempts, cache reuse and deferrals.

## 2. Implement the glossary
- [x] 2.1 Add canonical definitions and align progress and issue labels.
- [x] 2.2 Partition channel plan outcomes disjointly; assert totals equal the frozen requested set.
- [x] 2.3 Preserve attempt budgets and persisted values; requests are explicitly separate from materials and attempts.
- [x] 2.4 Add deterministic fixtures for fresh-cache/304 outcome labels, no relevant publication, partial failure, unknown ledger state, and a wait→resume job whose reserved attempt count persists cumulatively.
- [x] 2.5 Update `docs/telegram.md` with verified definitions; the Telegram detail uses short plain text and existing delivery chunking.

## Verification evidence
- [x] Product implementation merged by [PR #8](https://github.com/Rahugg/OpenRadar/pull/8).
- [x] GitHub Actions [run 14](https://github.com/Rahugg/OpenRadar/actions/runs/47563602894) passed all test gates.
- [x] 499 tests passed, 3 skipped; runtime validation, report evaluation, dependency audit, and diff check passed.
