# Make incomplete editions explicit

## Intent

The Telegram user reported receiving a preliminary issue with only two
materials and unclear coverage. Preserve useful results without letting a
preliminary or editorially incomplete issue look like a complete newspaper.

## Scope

In scope: completion states, reasons for omissions, resumability messaging, and
the final Telegram handoff contract for partial collection or analysis.

Out of scope: guaranteeing every world event is found, bypassing source
cooldowns/budgets, waiting forever for unavailable publishers, or suppressing a
useful partial report at the absolute deadline.

## Approach

Persist independent collection, editorial, and delivery terminal states.
Define complete editorial work only relative to the frozen selected corpus;
partial source coverage must never imply exhaustive coverage. Preserve current
`editions.py` deadline finalizer, omission identity/ranges/reasons, resume,
cancellation and no-replay outbox behavior. Resolve compatibility for the
current `complete` field before schema migration.
