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
- OpenRadar accepts an explicitly selected secret file only when it is a regular file owned by the process UID (`10001` in this image) with mode `0600` or stricter. A Compose secret backed by a host file is a read-only bind mount; Docker Compose ignores its `uid`, `gid`, and `mode` settings for file sources. Prepare and verify the source file's owner and mode on the host before mounting it. If the host cannot provide those properties, use no-AI mode or another documented credential backend; do not loosen the file check.
- Compose secrets sourced from an environment variable support an explicit container owner/mode, but the source value still exists in the host process environment. Do not treat this as protection from other host users or Docker administrators.
- Pairing writes the Telegram token as a plaintext `0600` file in the persistent data volume, separate from SQLite backups. Keep the data volume private and revoke/rotate the token with BotFather if exposed. Optional AI secrets are read only when a secret file or `--from-env` is explicitly selected.
- A Docker daemon administrator can inspect or replace containers, enter their namespaces, read mounted files and the data volume, and inspect process memory. The container's non-root user, read-only root filesystem, and secret mount do not protect credentials from a host administrator with Docker access.

## Local AI (Ollama)

The default container mode is deterministic (no AI). Native macOS Ollama is recommended for local AI. The optional `ollama-linux` profile is retained as experimental infrastructure, not a tested integrated inference path; do not start it unless needed. Docker-to-host local inference is not enabled by this update because the existing no-cloud proof requires an owned isolated Ollama server. Do not expose Ollama publicly or bypass its safety checks. Cloud providers can be used via explicit configuration but the persistent bot service defaults to no paid inference.

## Verification Status

On December 9, 2026, `docker compose --env-file /dev/null config --quiet` passed with Docker Compose v5.1.0 on a Darwin 25.6.0 arm64 host. GitHub Actions run `48240967149` on Ubuntu 24.04 built the pinned `uv`, `builder`, and final Compose image stages, inserted synthetic `.env`, SQLite, report, private-config, model-weight, token, and key canaries into the build context, and scanned every saved layer with `scripts/verify_docker_image.py`. Compose `doctor` and offline fixture execution passed under the configured runtime restrictions; a second Compose run read back the fixture report from the persistent named volume. Trivy v0.77.0 found 30 HIGH/CRITICAL Debian Bookworm findings and five HIGH Python-package findings in image `sha256:2d7cae5d6e02bb26e86564182456e7249778d6fdd3ce775bf2b3cb482ebb3dee`. Switching to the official multi-architecture `python:3.14.11-slim-trixie` image (`sha256:f3c13909edec21adff2ae88e171c0af453ba392f40a7ce914147a30dafe7b9ed`) reduced the report to 47 HIGH Debian findings and one HIGH in bundled setuptools, with no CRITICAL findings, on image `sha256:ce5cbc0d3d1fe2029f931b51010041c759d0fc1726163e8b654cb56ef6847518`. The final image now removes setuptools because the application does not use it. CI reports the complete HIGH/CRITICAL scan output and fails only when a fix is available; unpatched upstream findings remain visible for review. The refreshed scan is pending. This does not establish a vulnerability-free image. This is a single Linux hosted-runner build/runtime smoke. It does not verify native release installation, bot recreation, persistence across upgrade, ARM64 runtime, or full Docker support. The static artifact checks also remain useful as fast policy regressions; they do not replace the image-layer scan.

## Official deployment research

Research checked on 2026-12-09. The official pages listed below did not display a publication or last-updated date when inspected, so their retrieval date is recorded without treating crawl dates as publication dates.

| Official source | Relevant guidance and limit for this project |
| --- | --- |
| [Docker Engine rootless mode](https://docs.docker.com/engine/security/rootless/) | Rootless mode runs both daemon and containers without root, but Linux setup needs subordinate UID/GID ranges and helper tools. This requirement does not establish support on every Linux host. |
| [Docker Compose overview](https://docs.docker.com/compose/) and [service reference](https://docs.docker.com/reference/compose-file/services/) | Compose defines and manages multi-container services; individual service attributes and optional spec support depend on the implementation. Our static Compose check does not prove runtime enforcement. |
| [Compose profiles](https://docs.docker.com/compose/how-tos/profiles/) | Profiled services are disabled unless their profile is enabled. This supports the opt-in design for bot/Ollama services; it does not prove correct restart behavior or prevent duplicate pollers at runtime. |
| [Compose secrets](https://docs.docker.com/reference/compose-file/container-spec/#secrets) and [Compose trust model](https://docs.docker.com/compose/trust-model/) | A file-backed Compose secret is implemented as a host bind mount, so `uid`, `gid`, and `mode` are ignored. Docker administrators can access mounts and container state. OpenRadar therefore requires the host file itself to meet the runtime UID/mode checks; container hardening does not defend against Docker administrators. |
| [Official Python image tags](https://hub.docker.com/_/python/tags?name=slim) and [Python 3.14 slim Trixie Dockerfile](https://github.com/docker-library/python/blob/master/3.14/slim-trixie/Dockerfile) | The runtime/builder image was updated from the pinned Bookworm digest to the official Python 3.14.11 slim Trixie multi-platform index digest after Trivy reported OS and bundled Python-package findings. The new image still requires a successful project scan before it can be treated as clean. |
| [Docker multi-platform builds](https://docs.docker.com/build/building/multi-platform/) and [build best practices](https://docs.docker.com/build/building/best-practices/) | Buildx can produce platform-specific images and Docker recommends controlled build contexts and multi-stage builds. Documentation alone does not verify our image layers, SBOM, secret exclusion, or ARM64/AMD64 runtime. |
| [uv installation](https://docs.astral.sh/uv/getting-started/installation/), [uv lock and sync](https://docs.astral.sh/uv/concepts/projects/sync/), and [uv in Docker](https://docs.astral.sh/uv/guides/integration/docker/) | uv documents supported installation methods, lockfile checks/sync, and Docker patterns. This supports using the repository's lockfile; it does not establish that our image builds or works on each architecture. |
| [Ollama Docker guide](https://docs.ollama.com/docker) | The guide documents CPU and GPU container setup, including device access and a published 11434 port in its examples. OpenRadar's Linux Ollama profile remains experimental; the upstream guide does not establish our app's inference isolation or safe host routing. |

This research informed no Docker runtime or image change. It records upstream guidance and its limits; platform builds, layer inspection, vulnerability scans, volume recovery, bot recreation, and integrated Ollama remain separate verification tasks.
