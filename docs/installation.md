# Installation and operation

OpenRadar runs locally and exposes its main workflow through a private Telegram bot. Clean Git checkout and versioned source archive launcher smokes pass on macOS arm64 and Ubuntu x86_64; other OS/architecture combinations and full native release certification remain unverified. CI's source-archive privacy scan checks private member names, symbolic and hard-link targets, and caller-supplied canaries. The application requires Python 3.12 or newer and `uv`; RSS/Atom collection also requires a patched Expat version accepted by `radar doctor`.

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

`./run --no-ai` skips model setup. Collection and excerpt-based issues remain available as source excerpts; OpenRadar does not synthesize or translate them. To use Russian AI summaries, select local Ollama. The default is `qwen3.5:4b`; reviewed downloads are limited to `qwen3.5:4b` and `qwen3.5:9b`, require a free-space check and explicit consent, and are stored under `~/.ollama/models` unless `--ollama-models-dir` is supplied. OpenRadar starts its owned Ollama server on loopback with cloud disabled and verifies the selected model before use. Cloud providers are optional, require separate setup and explicit consent, and are never an automatic fallback; see [credential management](credential-management.md).

On a non-interactive host, setup never prompts or starts an unpaired bot. Pair once from an interactive terminal with `uv run --locked radar bot-setup`. A non-interactive start can reuse that pairing. Without saved pairing files, supply the private IDs and token source explicitly:

```sh
uv run --locked radar start --no-ai \
  --chat-id PRIVATE_CHAT_ID --user-id PRIVATE_USER_ID \
  --secret-file /run/secrets/telegram-token
```

The secret file must be an owner-only regular file with mode `0600` or stricter and contain only the bot token. `--from-env` is another explicit token source. Without saved pairing or explicit private IDs, startup exits with the setup command instead of polling.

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

## Verification limits

| Target | Recorded evidence | Status |
| --- | --- | --- |
| macOS 26.6.2 arm64 (Darwin 25.6.0, Python 3.14.7, uv 0.12.7) | Clean Git checkout and versioned source release archive `OpenRadar-0.1.0.tar.gz`; `./run start --help` passed in isolated temporary uv environments. | Launcher smoke check only. Archive was not published. No full native release certification. |
| Ubuntu 24.04.5 x86_64 | CI clean Git clone and versioned source release archive `OpenRadar-0.1.0.tar.gz`; `./run start --help` passed with uv 0.12.7 and uv-managed CPython 3.14.7 (system Python 3.12.3). | CI launcher smoke only. Archive was not published. No full native release certification. |
| Other Linux and macOS/architecture combinations | No clean-install or runtime evidence recorded. | Unverified. |
| Published release archive | No published archive was tested; the generated Git archive check does not establish release packaging. | Unverified. |

CI runs unit/regression tests, a clean Linux Git checkout and versioned source release-archive launcher smoke, an offline fixture CLI flow, runtime validation, report evaluation and a dependency audit. The generated archive is tested but not published as a GitHub release. These checks do not verify live Ollama model download, real Telegram pairing/delivery, or native support across untested OS versions and architectures. Do not infer full platform support from either launcher smoke check.

## Local data

Default data directory:

- macOS: `~/Library/Application Support/radar`
- Linux: `~/.local/share/radar`

Use `--data-dir PATH` for explicit CLI commands. Keep this directory private and outside the repository. It contains the SQLite database, source approvals, cache, local history, bot pairing and reports. SQLite data is not encrypted by the application. Back up with `radar backup`; restore into a new directory with `radar restore`.

For unattended or isolated installs, set `RADAR_DATA_DIR` to an explicit private path before running `./run`. The application creates a new data directory with owner-only permissions and refuses an existing data directory or database with unsafe permissions; it does not change permissions on an existing directory.

Before upgrading, stop OpenRadar and make a database backup:

```sh
uv run --locked radar backup "$HOME/radar-backup.sqlite3"
uv run --locked radar restore "$HOME/radar-backup.sqlite3" "$HOME/radar-restored"
```

To update an existing Git checkout, keep it on its intended release branch, check that `git status --short` is empty, then run `git pull --ff-only` and `./run`. The launcher synchronizes the locked dependencies; opening the data directory applies schema migrations. Keep the pre-update backup until the updated application starts and the data checks succeed. Do not force-reset a checkout when Git reports local changes or a divergent branch; preserve those changes and resolve the checkout first.

Restore validates SQLite integrity and refuses to overwrite an existing database. It restores the SQLite database only; Telegram token/pairing files and credentials in the OS keychain or environment are not part of the backup. Re-pair Telegram if its local pairing files are unavailable. Database schema upgrades run when the application opens the data directory; keep a pre-upgrade backup so recovery can restore into a new directory. OpenRadar does not offer a per-report retention setting or report deletion command. To delete local state, stop OpenRadar and remove the private data directory; separately clear OS-keychain credentials and revoke provider/bot keys at their providers.

## Troubleshooting and recovery

- If startup reports a Python, `uv`, dependency, or Expat prerequisite problem, run `uv --version`, then `uv sync --locked` and `uv run --locked radar doctor`. Fix the reported prerequisite before starting collection.
- If SQLite will not open after an update, stop every OpenRadar process and keep the pre-update backup unchanged. Restore it into a new private directory, point `RADAR_DATA_DIR` or `--data-dir` at that directory, and check the restored issue history before deleting the old data. Do not copy only the main database while SQLite is running; the backup command uses SQLite's online backup API.
- If Telegram startup or pairing fails, run `uv run --locked radar bot-setup` interactively. `uv run --locked radar bot-reset` removes only local pairing/token files; revoke or rotate an exposed bot token with BotFather. Pairing files and provider credentials are not included in a database backup.
- If collection is empty, inspect `uv run --locked radar source list` and `uv run --locked radar doctor`. Empty results can mean no relevant publication in the selected window, an unapproved or blocked source, or an unavailable endpoint; do not treat an empty issue as proof that a publisher has stopped publishing.

Keep both the original backup and old data directory until the restored or upgraded installation opens successfully and its saved issues are readable. Application-managed backups contain the SQLite database only; local model weights, token files, keychain values, environment variables, and external Telegram/provider state require separate recovery or rotation.

To remove only the local Telegram pairing and token, run `uv run --locked radar bot-reset` in a terminal and confirm the prompt. On a non-interactive host, the destructive local reset requires `--yes`. This does not revoke the token; revoke or rotate it separately with BotFather.

Never place real tokens, personal reports, SQLite files, local model weights or `.env` files in a public checkout. The runtime does not auto-load repository `.env` files. Advanced users can explicitly provide a private owner-only token file with `./run --env-file PATH`; only its `TELEGRAM_BOT_TOKEN` assignment is parsed, without shell execution.
