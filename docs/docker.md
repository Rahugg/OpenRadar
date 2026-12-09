# Docker and Compose deployment guide

Docker is an **optional** deployment path alongside the primary native `git clone` + `uv run --locked radar` workflow. Both paths build from the exact same Python source (`src/`), `pyproject.toml`, and `uv.lock`.

## Prerequisites

- Docker Engine / Docker Desktop with Compose v2 (`docker compose`).
- The Dockerfile frontend, uv toolchain, Python base image and optional Ollama image are pinned to immutable digests. Update these only with reviewed publisher metadata, a recorded digest, and rebuilt/scanned images.

## Quickstart

```bash
docker compose build
docker compose run --rm radar doctor
docker compose run --rm radar setup --non-interactive
docker compose run --rm radar run ai-engineering --fixtures --format markdown
```

## Host the Telegram bot

```sh
docker compose build radar
docker compose run --rm --build radar start --no-ai
# Optional after pairing: stop foreground polling before starting the background service.
docker compose up -d --build bot
docker compose ps bot
docker compose logs --tail 50 bot
```

Follow the one-time private pairing instructions. The bot and CLI use the same `radar_data` volume. The bot is a separate opt-in profile service; `up -d bot` explicitly enables it. Stop it with `docker compose stop bot` before re-pairing. Restart with `docker compose up -d bot` after host reboot. No public ports are needed. The service has at most three automatic restart attempts on failure; inspect logs rather than repeatedly launching invalid credentials. The host must remain online. Do not run a native bot with the same Telegram token concurrently.

## Security & Least-Privilege Defaults

- Runs as non-root UID/GID `10001:10001` (`radar`).
- `read_only: true` root filesystem with `tmpfs` `/tmp` (`noexec,nosuid,size=64m`).
- `cap_drop: [ALL]` and `security_opt: [no-new-privileges:true]`.
- Bounded `mem_limit: 512m` and `cpus: "1.0"`.
- No Docker socket mount, no `--privileged`, no host network, no exposed ports.
- `.dockerignore` excludes `.git`, `.venv`, `.env*` (except `.env.example`), databases, reports, model weights, and keys.

## Persistence, Backup, and Restore

- Persistent SQLite database, WAL state, request budgets, cooldowns, delivery ledger, and reports live in the named volume `radar_data` mounted at `/data` (`RADAR_DATA_DIR=/data`, `0700`).
- **Never** run native and container instances simultaneously against the same SQLite database file.
- Backup using SQLite's online backup API:
  ```bash
  docker compose run --rm radar backup /data/backup-$(date +%Y%m%d).sqlite3
  ```
- Restore to a new data directory (never overwrites an existing DB):
  ```bash
  docker compose run --rm radar restore /data/backup-20261201.sqlite3 /data/restored
  ```

## Credentials and Secrets

- macOS Keychain is not available inside a Linux container.
- Do not put secrets in `compose.yaml`, `Dockerfile`, CLI arguments, or `.env`.
- Pass optional credentials via a `0600` mounted secret file (`--secret-file /run/secrets/...`) or explicitly opted-in environment variables (`--from-env`).

## Local AI (Ollama)

The default container mode is deterministic (no AI). Native macOS Ollama is recommended for local AI. The optional `ollama-linux` profile is retained as experimental infrastructure, not a tested integrated inference path; do not start it unless needed. Docker-to-host local inference is not enabled by this update because the existing no-cloud proof requires an owned isolated Ollama server. Do not expose Ollama publicly or bypass its safety checks. Cloud providers can be used via explicit configuration but the persistent bot service defaults to no paid inference.

## Verification Status

On December 9, 2026, `docker compose --env-file /dev/null config --quiet` passed with Docker Compose v5.1.0 on a Darwin 25.6.0 arm64 host. Offline artifact tests require digest-pinned image references, exclude private build-context canaries, allowlist Dockerfile copy sources, and check the Compose least-privilege defaults. These static checks do not inspect built layers or verify an image build or runtime. Native clean install, container build/runtime, persistent-volume recovery, bot recreation, image/dependency scanning, and AMD64 build/runtime remain unverified. Docker support must not be inferred from native or configuration-only checks.
