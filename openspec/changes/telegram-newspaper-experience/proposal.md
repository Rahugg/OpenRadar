# Improve the Telegram newspaper experience

## Intent
Make Telegram the simple reader-facing control panel: choose a period, see meaningful progress, receive an issue, browse history and change advanced settings without navigating operational logs.

## Scope
Daily/weekly behavior, weekly synthesis, one-job interaction, progress, private pairing, history, concise coverage, settings and recovery.

## Approach
Specify each documented command and callback from authorization through
durable update/job, persisted progress, save and outbox delivery. Keep primary
menu simple, preserve restart/idempotency/no-blind-retry behavior, and define
weekly synthesis for chronology, changes, common-origin repetition, separate
events and unsupported trends. Use offline route fixtures; live Telegram
verification remains a separate gate.
