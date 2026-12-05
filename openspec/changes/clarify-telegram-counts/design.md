# Design: Canonical Telegram counter ledger

Trace each UI value to its producer and persisted source before changing its
label. The glossary records name, unit, scope, time window, source of truth,
and reset/persistence rule. Counts read from the frozen job snapshot and
durable attempt/outbox ledgers. Do not guess the reported `102`: first capture
the exact screen/output, locate its producer, then reproduce it from a safe
fixture. If that trace cannot be proven, remove the number or show unavailable.

Keep collection outcomes disjoint and reconcilable against requested channels.
Keep materials, story units, source fragments, cached/network channel results,
and charged attempts separate. Preserve existing 4-per-pass, 60-per-job and
60-minute limits. Update `docs/telegram.md` only after the glossary agrees with
all user-facing surfaces.
