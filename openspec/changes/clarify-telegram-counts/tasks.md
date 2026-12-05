# Tasks

## 1. Trace the counters
- [ ] 1.1 Inventory every number in menu, preflight, progress, terminal issue, `/status`, `/sources`, and History.
- [ ] 1.2 For each number record producer, unit, job/window scope, persistence/reset rule, and source-of-truth field.
- [ ] 1.3 Trace the reported `102` from an exact output to its producer; if unavailable, mark it unresolved and omit it from UI/documentation rather than guessing.
- [ ] 1.4 Reconcile meanings of material, story unit, fragment, channel, request, attempt, cache hit, and deferred unit against `editions.py` and collection job state.

## 2. Implement the glossary
- [ ] 2.1 Add one canonical counter glossary and use its labels in every Telegram surface.
- [ ] 2.2 Ensure channel outcome counts are disjoint and sum to the requested set.
- [ ] 2.3 Preserve attempt budgets and persisted values; never relabel attempts as articles.
- [ ] 2.4 Add deterministic fixtures for fresh cache, partial collection, zero results, resumed attempts, and unknown counter provenance.
- [ ] 2.5 Update `docs/telegram.md` with verified definitions only; verify Telegram formatting and length handling.
