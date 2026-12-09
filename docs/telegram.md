# Telegram bot

Telegram is the private control panel. OpenRadar, the SQLite database and source collector run on your computer. Long polling needs an awake, online host. No webhook, public IP, inbound port or cloud service is required. Run exactly one poller per bot token.

## Pair and start

1. Install `uv` and clone the repository. Run `./run` in a terminal.
2. Choose local AI or no AI. No-AI mode does not download a model.
3. Create a bot with [@BotFather](https://t.me/BotFather). Enter the token into the hidden prompt.
4. Send the one-time pairing command printed by OpenRadar in the bot's private chat. Confirm the private chat in the terminal.
5. Leave OpenRadar running and choose **За последний день** or **За последнюю неделю**.

Token and pairing metadata are stored in owner-only files outside the repository. Storage is local plaintext, not an encrypted vault. Never paste the token into chat, command-line arguments, issues or logs. To change bots, stop OpenRadar, run `uv run --locked radar bot-reset`, revoke the old token with BotFather if needed, then pair again.

## Buttons and commands

- **За последний день** / `/today`: collect due approved sources and prepare a 24-hour article.
- **За последнюю неделю** / `/weekly`: collect due approved sources and prepare a 7-day article.
- **История** / `/history`: open saved articles.
- **Последние новости** / `/latest`: read the latest saved, non-demo issue with selected news; no collection is started. Empty diagnostic runs remain in History.
- `/sources`: inspect source availability, cooldowns and errors.
- `/status` or `/doctor`: show preset and working-channel counts, bot state and AI mode.
- `/settings`: select preset, display language, report language, AI and article format.
- `/demo`: send a clearly labeled fictional example; it is not current news.

The day/week buttons are digest jobs: they use the governed collector for due approved channels, then select dated materials from the fixed reporting window. They honor shared request budgets, cache, provider spacing and cooldowns. If feeds are still fresh in cache, the issue can show zero new network requests. A period button does not force a request past cache TTL or a provider cooldown.

## Coverage and counts

The AI Engineering preset has **237 catalog records**: 101 people, 95 publishers/sources, 32 projects and 9 discovery resources. These are records in the preset, not a count of articles. The current daily working set has **29 channels** with exact-plan, free-access qualification receipts. A source is not counted as a working channel merely because it appears in the preset.

Counts use distinct units and scopes:

- **Channel plan:** one approved publication-channel ID in the job's frozen manifest. Requested plans partition into network updated, cache reused, no relevant publication, failed, deferred, or not checked. These outcomes are disjoint and sum to requested plans; endpoints shared by multiple plans do not merge plan counts.
- **Fetched with relevant in-window material:** plan with a successful fetched response and at least one eligible publication. **Cache reused with relevant in-window material** is the same result backed by fresh cache or HTTP 304 revalidation. These labels exclude successful checks with zero eligible publications; those belong to **No relevant publication** regardless of fetch/cache path. A 304 still reserves a request attempt.
- **Failed / deferred / not checked:** requested plans with a recorded failure, a recorded wait/budget deferral, or no recognized completed outcome, respectively. Failure does not prove permanent unavailability.
- **Reserved network request attempts for this job:** persisted attempt-reservation rows for the durable issue job, cumulative across pauses and resumes. Reservations happen before DNS/TLS and do not prove an HTTP request reached the server. Cache reuse can need no reservation; a 304 requires one. Attempt count is not channel count.
- **Materials in this issue:** relevant dated publications selected for the fixed 24-hour or 7-day window. Duplicates and routine release noise are filtered.
- **Model attempts:** persisted analysis attempts charged to this issue. They persist through pauses/restarts; interrupted attempts can consume budget. Attempts are not materials or articles. Limits remain 4 attempts per pass, 60 per job, and 60 minutes.
- **Preset catalog records:** directory entries, not articles and not all enabled for collection. The 237-record figure is a dated preset snapshot, not a live total.

Counts come from the frozen issue manifest, its durable outcome ledger, request-attempt rows, selected material records, and persisted analysis attempts. Job values reset only when a new issue job is created. Progress counts source endpoint groups in the current collector pass; they are transient and do not equal channel plans. `/status` shows preset snapshot/working-set channel plans; `/sources` lists approved state, not fetched coverage; History lists saved report IDs and dates. The reported `102` has no exact output or traceable producer available and remains unresolved; it is not documented as a verified metric.

Each saved issue records three independent states: `collection_status` (`complete`, `partial`, `not_run`) describes the frozen requested channel plans; `editorial_status` (`complete`, `partial`, `failed`, `not_run`) describes only the selected saved corpus; `delivery_status` (`confirmed`, `unknown`, `failed`, `not_attempted`) describes the one-shot Telegram handoff. A reused cache or HTTP 304 counts as a checked channel. No status claims exhaustive Internet or world-event coverage. An empty result after a complete check is distinct from failed analysis.

`Предварительный выпуск` means source coverage was incomplete or source freshness was not checked. `Неполный выпуск` means editorial analysis did not validate every selected part; the report lists omissions and reasons. Editorial completion means every selected unit was validated or explicitly excluded under the frozen policy; it does not claim that every event was found. An ambiguous Telegram response is recorded as `unknown` and is never resent automatically. Check the coverage section and original links before relying on either label. The bot must never call a partial result complete.

On December 5, 2026, one governed qualification checked 39 eligible channels using 64 of the authorized 100 requests. Twenty-nine returned substantive dated text. A later observed run can still have outages; reachability changes. Five requested publishers lacked a verified working path in the recorded research. See [source coverage](source-coverage.md) and the dated [qualification manifest](publication-qualifications.json). These numbers are not a promise of current uptime or exhaustive coverage.

No X/Twitter or Reddit scraping, publisher logins, paywall bypass, paid search API or automatic paid AI fallback is used by the verified daily set. Public feed access remains subject to source terms and the collection policy. Telegram itself requires a bot token and account for delivery; source access does not use your personal social accounts.

## Progress and delivery

The bot edits one progress message. It acknowledges callbacks promptly and keeps polling while a job runs. Duplicate taps do not start duplicate jobs. If a task is already finalizing and cannot accept a new job, the bot says that the digest did not start.

Articles are sent as private Telegram Rich HTML, with a compatible HTML fallback after an explicit API rejection. If Telegram accepts content but delivery status is ambiguous, OpenRadar does not blindly resend it. Saved articles remain in local history. Full reports are stored locally; Telegram sends the selected article text and source links to the paired chat.

Telegram route and delivery checks use offline fixtures. Live bot pairing, Telegram API behavior and mobile-client rendering have not been verified for this release.

## Troubleshooting

- **No response:** check that the terminal still runs OpenRadar, the host is online, and you are in the paired private chat. `/start` opens the menu.
- **No new article:** check whether the requested period contains relevant dated material. A healthy feed can publish nothing in one day.
- **`0` network requests:** inspect cache and source state. The collector may have reused fresh responses; it does not bypass TTL for a button tap.
- **Unavailable channels:** open `/sources` and read the error code and next eligible time. Respect backoff; do not repeatedly probe or bypass denial.
- **Digest did not start:** another task may be running or at its final save. Wait for its status, then choose the period again.
- **Telegram 401/403:** check your own bot token and pairing locally. Never send the token to support.
- **Telegram 409:** stop any other process polling the same token. OpenRadar does not silently remove a webhook.
- **RSS/Atom parsing disabled:** run `uv run --locked radar doctor`; use a Python build with a patched Expat version accepted by the runtime.
- **Docker service exits:** inspect `docker compose ps bot` and `docker compose logs --tail 50 bot`. Native hosting has the stronger verification record.

## Docker

Docker is optional. After native pairing is understood, `docker compose run --rm --build radar start --no-ai` starts a foreground bot. The Docker and native data directories are separate. Do not run both with one token at the same time. The bot requires the Docker host to remain online. See [docker.md](docker.md) for persistence limits and verification status.
