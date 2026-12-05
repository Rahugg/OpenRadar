# OpenRadar

OpenRadar collects public AI and engineering publications and sends a short, source-linked digest to your private Telegram chat. Python handles collection and filtering. Optional local Ollama handles Russian summaries. No paid search API, login to publishers, or coding agent is required.

**Status: experimental.** A daily digest is limited to publications found in the selected 24-hour window and to channels that currently work. The last recorded source qualification admitted 29 free public channels; it is a dated check, not an uptime promise. Failed channels and gaps appear in the issue. See [source coverage](docs/source-coverage.md) and [known limits](docs/telegram.md#coverage-and-counts).

## Quick start

Requirements: macOS or Linux, Python 3.12+, `uv`, a Telegram account, and an internet connection. Native setup is the supported path; Docker is optional and less verified.

```sh
git clone https://github.com/Rahugg/OpenRadar.git
cd OpenRadar
./run
```

On first launch, OpenRadar asks for a local AI choice. To start without downloading a model, use `./run --no-ai`. Create a Telegram bot with [@BotFather](https://t.me/BotFather), enter its token in the hidden local prompt, then send the one-time pairing command to the new bot and confirm the private chat. Keep the terminal and computer running while the bot collects and prepares issues. Pairing and data stay outside the repository in a private local directory.

Choose **За последний день** or **За последнюю неделю** in Telegram. These buttons collect due approved sources, select dated material in that period, prepare the article and send it to the paired chat. The latest verified channel set is approved on `./run`; manually disabled channels stay disabled. Collection uses public RSS/Atom feeds and unauthenticated public APIs, with cache, rate limits and error handling. The report links to original publications.

Without local AI, the bot can still return source excerpts. To get Russian summaries, choose local Ollama during setup. A missing model download requires consent and disk space. Cloud AI is off by default and is not needed for collection.

## Read the counts in an issue

The preset contains **234 catalog records**: 101 people, 92 sources, 32 projects and 9 discovery resources. These are directory entries, not articles. The daily working set has 29 collection-verified channels. A given issue can contain fewer articles: only dated, relevant publications inside the chosen 24-hour or 7-day window are selected.

`Data fetched or reused from cache` includes cached feeds. `Newly updated over network: 0` and `New network requests: 0` means the collector reused fresh cache. `Unavailable` lists sources that failed this pass. `Model attempts` count analysis work for this issue and persist across pauses/restarts; they are not article counts. `/status` shows preset and channel totals.

## Telegram commands

- `/start` — open the private menu.
- `/today`, `/weekly` — prepare a 24-hour or 7-day issue.
- `/latest`, `/history` — read saved issues; these do not recollect sources.
- `/sources`, `/status` — inspect source access and preset/channel counts.
- `/settings` — choose radar, language, AI mode and delivery format.
- `/demo` — send a clearly labeled fictional presentation example.

See the [Telegram guide](docs/telegram.md) for pairing, delivery and troubleshooting.

## Offline check

This synthetic fixture command makes no source or model requests:

```sh
uv sync --locked --no-install-project --no-dev
PYTHONPATH=src uv run --locked --no-sync --no-dev python -m radar run ai-engineering --fixtures
```

Run the offline suite and bundled preset validator:

```sh
PYTHONPATH=src:tests python3 -W error -m unittest discover -s tests -q
PYTHONPATH=src python3 scripts/validate_runtime.py
```

## Data and security

Local database, approvals, caches, reports and pairing files are stored outside the checkout. The default macOS location is `~/Library/Application Support/radar`; Linux uses `~/.local/share/radar`. Do not put the data directory, `.env`, Telegram token, reports or database in Git. See [`.gitignore`](.gitignore), [security policy](SECURITY.md), [collection policy](docs/collection-policy.md) and [threat model](docs/threat-model.md).

## Preset and design

The engine loads the full declarative `presets/ai-engineering/` bundle. Its catalog includes people, publishers, projects and discovery references; only exact reviewed collection channels enter normal collection. Discovery and unavailable candidates are not silently activated. The runner is Python-only and independent of Codex and other coding agents.

- [Architecture](ARCHITECTURE.md)
- [Installation and operation](docs/installation.md)
- [Verified source coverage](docs/source-coverage.md)
- [Contributing](CONTRIBUTING.md)
- [MIT license](LICENSE)

OpenRadar does not promise exhaustive news coverage, uninterrupted source availability, or perfect AI summaries. Check the original links and coverage section in each issue.
