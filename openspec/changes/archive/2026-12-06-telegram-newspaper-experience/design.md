# Design: Route-level Telegram newspaper contract

Treat `docs/telegram.md` as the current operating contract and implement only
documented changes. Keep the primary menu simple; map each command and callback
to one documented action. The polling thread owns Telegram APIs, accepted
updates/jobs/outbox are durable, workers use isolated SQLite connections, and
busy-time rejections remain final across restart. Progress reads persisted
state; collection/editorial/delivery labels come from their independent issue
status dimensions. Preserve private pairing, prompt acknowledgement, update
idempotency, explicit-rejection-only HTML fallback and no replay after
ambiguous delivery.

Daily and weekly jobs use their frozen windows and existing collection and
analysis limits. Weekly composition groups by stable story identity, shows
supported chronology/changes, and explicitly reports when a trend cannot be
established. Chunk output at paragraph/story boundaries with citations
attached. `/latest` reads saved non-demo reports; diagnostics, settings and
demo do not start collection. Offline fixtures cover every route and terminal
state; real Telegram/mobile verification remains a separate release gate.
