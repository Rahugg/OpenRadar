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
## Implementation trace

The existing `collection_jobs.manifest` and `collection_jobs.outcomes` form the durable channel-plan ledger. Counts are computed per frozen manifest ID; reserved request-attempt rows remain a separate durable job-wide count and can precede DNS/TLS, so do not call them completed HTTP requests. `unchanged` is a successful HTTP 304 revalidation. Successful outcomes with no in-window eligible material belong to the no-relevant-publication bucket regardless of fetch/cache path; fetched/cache labels count only successful outcomes with relevant material. Unknown or missing outcome states remain `not checked`. No schema changes or budget changes are needed. The reported `102` has no exact source output and remains unresolved.
