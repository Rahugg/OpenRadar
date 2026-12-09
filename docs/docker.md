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
- Compose's default bridge still allows outbound connections; this configuration does not enforce an egress allowlist. Apply host firewall policy if deployment requires outbound restrictions.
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
- OpenRadar accepts an explicitly selected secret file only when it is a regular file owned by the process UID (`10001` in this image) with mode `0600` or stricter. A Compose secret backed by a host file is a read-only bind mount; Docker Compose ignores its `uid`, `gid`, and `mode` settings for file sources. Prepare and verify the source file's owner and mode on the host before mounting it. If the host cannot provide those properties, use no-AI mode or another documented credential backend; do not loosen the file check.
- To pair from a host-mounted token file on Linux, keep the file outside the repository, set its owner/mode, then pass only its path to Compose:
  ```sh
  export TELEGRAM_SECRET_FILE="$HOME/private/telegram-token"
  sudo chown 10001:10001 "$TELEGRAM_SECRET_FILE"
  chmod 0600 "$TELEGRAM_SECRET_FILE"
  docker compose run --rm \
    --volume "$TELEGRAM_SECRET_FILE:/run/secrets/telegram-token:ro" \
    radar start --no-ai --secret-file /run/secrets/telegram-token
  ```
  Pairing still requires a private chat and confirmation. The token is then saved as a `0600` file in the persistent volume so the opt-in background `bot` service can use the confirmed pairing. CI accepts a process-owned `0600` mounted file up to the no-pairing boundary, rejects a `0644` mount, and confirms neither output exposes the synthetic token; it does not call Telegram.
- Compose secrets sourced from an environment variable support an explicit container owner/mode, but the source value still exists in the host process environment. Do not treat this as protection from other host users or Docker administrators.
- Pairing writes the Telegram token as a plaintext `0600` file in the persistent data volume, separate from SQLite backups. Keep the data volume private and revoke/rotate the token with BotFather if exposed. Optional AI secrets are read only when a secret file or `--from-env` is explicitly selected.
- A Docker daemon administrator can inspect or replace containers, enter their namespaces, read mounted files and the data volume, and inspect process memory. The container's non-root user, read-only root filesystem, and secret mount do not protect credentials from a host administrator with Docker access.

## Local AI (Ollama)

The default container mode is deterministic (no AI). Native macOS Ollama is recommended for local AI. The optional `ollama-linux` profile is retained as experimental infrastructure, not a tested integrated inference path; do not start it unless needed. Docker-to-host local inference is not enabled by this update because the existing no-cloud proof requires an owned isolated Ollama server. Do not expose Ollama publicly or bypass its safety checks. Cloud providers can be used via explicit configuration but the persistent bot service defaults to no paid inference.

## Verification Status

On December 9, 2026, `docker compose --env-file /dev/null config --quiet` passed with Docker Compose v5.1.0 on a Darwin 25.6.0 arm64 host. GitHub Actions run [48248074724](https://github.com/Rahugg/OpenRadar/actions/runs/48248074724) passed all 668 unit/regression tests (3 skipped), offline CLI/runtime/report/dependency checks, and native Docker smoke on AMD64 and ARM64. Each architecture built the pinned `uv`, builder, and runtime stages; scanned saved layers for synthetic `.env`, database, report, private-config, model-weight, token, and key canaries; checked runtime UID, read-only root, resource limits, capabilities, network mode, ports, and volume ownership; and exercised fixture persistence/deduplication, budget/cooldown persistence, a v2-to-v3 SQLite upgrade, backup/restore, and duplicate-poller locking.

The Python stages pin the multi-platform Docker Hub index digest `sha256:4f5e968fa5626f4e8cd05b669f930d985d25643c98017d71e4a013f42c5debe0`. Final runtime image IDs were AMD64 `sha256:17ec0b14a6bfc5a881303644b7b9bf9c1ada4a6f967ee3a453925deef7847b0c` and ARM64 `sha256:7fbea8656224fcd1aada83da400caa34288537bc7a558808d7a11d0b95f31278`. Trivy v0.77.0 reported 47 HIGH Debian findings and 0 CRITICAL findings on each architecture. Its `--ignore-unfixed` HIGH/CRITICAL gate passed on both; the report keeps the upstream findings visible. The locked dependency audit passed, and CI confirmed no remaining setuptools finding after removing unused system `pip` and its vendored `pkg_resources` from the runtime image. This is not a vulnerability-free image claim.

GitHub Actions run [48253040248](https://github.com/Rahugg/OpenRadar/actions/runs/48253040248) passed the unit/regression and offline product gates plus native AMD64 and ARM64 Docker smoke. On both architectures it checked owner-only runtime secret mounts and redaction, native/container `bot.lock` exclusion before polling, and synthetic pairing/token/poll-cursor persistence across fresh container runs. These checks use synthetic credentials and a mocked Telegram API; live pairing, delivery, and a real paired bot restart remain unverified. The local Docker daemon was unavailable, so local verification covers Compose configuration only; hosted CI supplies the architecture-specific runtime evidence. No public image is published. The static artifact checks remain fast policy regressions and do not replace the image-layer scan.

## Official deployment research

Research checked on 2026-12-09. The official pages listed below did not display a publication or last-updated date when inspected, so their retrieval date is recorded without treating crawl dates as publication dates.

| Official source | Relevant guidance and limit for this project |
| --- | --- |
| [Docker Engine rootless mode](https://docs.docker.com/engine/security/rootless/) | Rootless mode runs both daemon and containers without root, but Linux setup needs subordinate UID/GID ranges and helper tools. This requirement does not establish support on every Linux host. |
| [Docker Compose overview](https://docs.docker.com/compose/) and [service reference](https://docs.docker.com/reference/compose-file/services/) | Compose defines and manages multi-container services; individual service attributes and optional spec support depend on the implementation. Our static Compose check does not prove runtime enforcement. |
| [Compose profiles](https://docs.docker.com/compose/how-tos/profiles/) | Profiled services are disabled unless their profile is enabled. This supports the opt-in design for bot/Ollama services; it does not prove correct restart behavior or prevent duplicate pollers at runtime. |
| [Compose secrets](https://docs.docker.com/reference/compose-file/container-spec/#secrets) and [Compose trust model](https://docs.docker.com/compose/trust-model/) | A file-backed Compose secret is implemented as a host bind mount, so `uid`, `gid`, and `mode` are ignored. Docker administrators can access mounts and container state. OpenRadar therefore requires the host file itself to meet the runtime UID/mode checks; container hardening does not defend against Docker administrators. |
| [Official Python 3.14.11 slim Trixie image](https://hub.docker.com/layers/library/python/3.14.11-slim-trixie/images/sha256-fdf871d39d588d384e803adde1436664fd3edef1edee65e75385d6336ab6f55b) and [Python 3.14 slim Trixie Dockerfile](https://github.com/docker-library/python/blob/master/3.14/slim-trixie/Dockerfile) | Docker Hub reports multi-platform index digest `sha256:4f5e968fa5626f4e8cd05b669f930d985d25643c98017d71e4a013f42c5debe0`; this is the digest pinned for both Python stages. The project must still pass its own per-architecture runtime and vulnerability checks. |
| [Docker multi-platform builds](https://docs.docker.com/build/building/multi-platform/) and [build best practices](https://docs.docker.com/build/building/best-practices/) | Buildx can produce platform-specific images and Docker recommends controlled build contexts and multi-stage builds. Documentation alone does not verify our image layers, SBOM, secret exclusion, or ARM64/AMD64 runtime. |
| [uv installation](https://docs.astral.sh/uv/getting-started/installation/), [uv lock and sync](https://docs.astral.sh/uv/concepts/projects/sync/), and [uv in Docker](https://docs.astral.sh/uv/guides/integration/docker/) | uv documents supported installation methods, lockfile checks/sync, and Docker patterns. This supports using the repository's lockfile; it does not establish that our image builds or works on each architecture. |
| [Ollama Docker guide](https://docs.ollama.com/docker) | The guide documents CPU and GPU container setup, including device access and a published 11434 port in its examples. OpenRadar's Linux Ollama profile remains experimental; the upstream guide does not establish our app's inference isolation or safe host routing. |

This research informed no Docker runtime or image change. It records upstream guidance and its limits; platform builds, layer inspection, vulnerability scans, volume recovery, bot recreation, and integrated Ollama remain separate verification tasks.
