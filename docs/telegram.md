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
- **Последние новости** / `/latest`: read the latest saved article; no collection is started.
- `/sources`: inspect source availability, cooldowns and errors.
- `/status` or `/doctor`: show preset and working-channel counts, bot state and AI mode.
- `/settings`: select preset, display language, report language, AI and article format.
- `/demo`: send a clearly labeled fictional example; it is not current news.

The day/week buttons are digest jobs: they use the governed collector for due approved channels, then select dated materials from the fixed reporting window. They honor shared request budgets, cache, provider spacing and cooldowns. If feeds are still fresh in cache, the issue can show zero new network requests. A period button does not force a request past cache TTL or a provider cooldown.

## Coverage and counts

The AI Engineering preset has **234 catalog records**: 101 people, 92 publishers/sources, 32 projects and 9 discovery resources. These are records in the preset, not a count of articles. The current daily working set has **29 channels** with exact-plan, free-access qualification receipts. A source is not counted as a working channel merely because it appears in the preset.

Each issue reports:

- **Materials in this issue:** relevant dated publications selected for this 24-hour or 7-day window. Duplicates and routine release noise are filtered.
- **Working channels / approved:** collection-channel counts. They do not mean every channel returned data in this pass.
- **Data fetched or reused from cache:** channels whose bounded response was available for selection.
- **Newly updated over network:** channels fetched in this pass. Zero can be normal when data came from a fresh cache.
- **No relevant publication:** a checked channel had no suitable item in the period; this does not mean the publisher has no news elsewhere.
- **Unavailable:** channels that failed this pass, with source IDs and error codes below. Temporary network failure is not proof of permanent unavailability.
- **Preset catalog records:** directory entries. They are not articles and are not all enabled for collection.
- **Model attempts:** analysis attempts charged to this issue. They persist through pauses/restarts and are not article counts; interrupted attempts can still consume budget.
- **Analysis units:** persisted bounded story tasks in the editorial plan. One unit can contain several source fragments and is not one article.
- **Source fragments:** bounded text chunks supplied to analysis. These may split one publication across multiple tasks.

Each saved issue stores independent `collection_status`, `editorial_status`, and `delivery_status` values. Collection is `complete`, `partial`, or `not_run`; editorial analysis is `complete`, `partial`, `failed`, or `not_run`; delivery is `confirmed`, `unknown`, `failed`, `cancelled`, or `not_attempted`. A complete editorial status refers only to the frozen selected material; it does not mean full preset or world coverage. An unknown delivery is never resent automatically.

`Предварительный выпуск` means source coverage was incomplete or based on saved material without a new source check. `Неполный выпуск` means editorial analysis left selected material unchecked or rejected; the report lists omissions and reasons. Both can apply at once. Check the coverage section and original links before relying on either. The bot must never call a partial result complete.

`/status` and `/sources` use the same counter glossary as progress and saved issues: catalogue records are preset entries; working channels are eligible collection plans; approved means collection permission, not a completed check; materials are relevant dated publications selected for the period; analysis units and source fragments are separate; model attempts are charged calls for one durable issue. Counts with unknown producers are omitted until their unit and scope are verified.

On December 5, 2026, one governed qualification checked 39 eligible channels using 64 of the authorized 100 requests. Twenty-nine returned substantive dated text. A later observed run can still have outages; reachability changes. Five requested publishers lacked a verified working path in the recorded research. See [source coverage](source-coverage.md) and the dated [qualification manifest](publication-qualifications.json). These numbers are not a promise of current uptime or exhaustive coverage.

No X/Twitter or Reddit scraping, publisher logins, paywall bypass, paid search API or automatic paid AI fallback is used by the verified daily set. Public feed access remains subject to source terms and the collection policy. Telegram itself requires a bot token and account for delivery; source access does not use your personal social accounts.

## Progress and delivery

The bot edits one progress message. It acknowledges callbacks promptly and keeps polling while a job runs. Duplicate taps do not start duplicate jobs. If a task is already finalizing and cannot accept a new job, the bot says that the digest did not start.

Articles are sent as private Telegram Rich HTML, with a compatible HTML fallback after an explicit API rejection. If Telegram accepts content but delivery status is ambiguous, OpenRadar does not blindly resend it. Saved articles remain in local history. Full reports are stored locally; Telegram sends the selected article text and source links to the paired chat.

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
