# Installation and operation

OpenRadar runs locally and exposes its main workflow through a private Telegram bot. Native macOS/Linux launch is the primary path. The application requires Python 3.12 or newer and `uv`; RSS/Atom collection also requires a patched Expat version accepted by `radar doctor`.

## Install

Install `uv` from its official instructions, then clone the public repository:

```sh
git clone https://github.com/Rahugg/OpenRadar.git
cd OpenRadar
./run
```

The launcher synchronizes the checked-in lockfile, then starts the application from this checkout. If executable permissions were lost during download, run `sh run`.

## First launch

In a terminal, choose local Ollama or no AI. Create a Telegram bot through [@BotFather](https://t.me/BotFather), enter the token at the hidden prompt, send the one-time pairing command to that bot in a private chat, and confirm the chat in the terminal. Pairing and token files are written with owner-only permissions outside the checkout. They are plain local files, not an encrypted vault.

`./run --no-ai` skips model setup. Collection and excerpt-based issues remain available. To use Russian AI summaries, select local Ollama. If the default model is missing, OpenRadar asks before downloading it. Cloud providers are optional and separately activated. Before activation, OpenRadar names the exact HTTPS endpoint and shows that selected source titles, excerpts, URLs, publication/author metadata, and configured report instructions will be sent. Requests may incur provider charges; local request and estimated-spend limits do not cap the provider's bill. Local inference failure never selects a cloud provider automatically.

Keep the process and computer running for scheduled collection and Telegram polling. `Ctrl+C` stops OpenRadar and its own Ollama process. It does not stop unrelated Ollama instances. After downtime, the next start performs one governed collection pass; missed days are not replayed as separate jobs.

## Use

The Telegram day/week actions collect due approved channels and prepare an issue from dated material in the selected 24-hour or 7-day period. `/latest` and `/history` display saved issues without collection or model calls. `/sources` shows endpoint states; `/status` shows preset record totals, working channels and approvals. A free-source check can still yield an empty issue if publishers had no relevant material in the selected period.

The default AI Engineering bundle contains 234 catalog records, not 234 articles. The current daily working set has 29 channels with exact-plan free-access qualification receipts. Five sources were reported as unavailable in one December 5, 2026 run; a single failed run is not proof of permanent failure. The [source coverage guide](source-coverage.md) separates the directory from working channels and dated reachability evidence.

Run a synthetic offline demonstration without network or model access:

```sh
PYTHONPATH=src uv run --locked --no-sync --no-dev python -m radar run ai-engineering --fixtures
```

To inspect the installed runtime and preset:

```sh
uv run --locked radar doctor
uv run --locked radar preset validate presets/ai-engineering
```

For the preset bundle file contract and import behavior, see [presets.md](presets.md).

For operational Telegram details, see [telegram.md](telegram.md). For Docker instructions, see [docker.md](docker.md); its live hosting path is less verified than native launch.

## Local data

Default data directory:

- macOS: `~/Library/Application Support/radar`
- Linux: `~/.local/share/radar`

Use `--data-dir PATH` for explicit CLI commands. Keep this directory private and outside the repository. It contains the SQLite database, source approvals, cache, local history, bot pairing and reports. SQLite data is not encrypted by the application. Back up with `radar backup`; restore into a new directory with `radar restore`.

Uninstalling OpenRadar leaves this directory in place. To remove local history, stop OpenRadar, revoke any Telegram token with BotFather and provider keys with their providers, then remove the data directory and any backups you made. Removing files does not guarantee secure erasure from SSD wear-leveling, filesystem snapshots, cloud backups, or other copies. The app does not securely wipe them.

Never place real tokens, personal reports, SQLite files, local model weights or `.env` files in a public checkout. The runtime does not auto-load repository `.env` files. Advanced users can explicitly provide a private owner-only token file with `./run --env-file PATH`; only its `TELEGRAM_BOT_TOKEN` assignment is parsed, without shell execution.
