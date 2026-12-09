# syntax=docker/dockerfile:1@sha256:572cebbc2b15e6f84c077742952674889cb63cd5e9b80abdffcbe587b6f19183

# --- Build stage ---
FROM ghcr.io/astral-sh/uv:0.13.12@sha256:9a080616fc96583cc7014041433121eec66b0e00d255a25b4d9ba81397716fbb AS uv
FROM python:3.14.11-slim-trixie@sha256:4f5e968fa5626f4e8cd05b669f930d985d25643c98017d71e4a013f42c5debe0 AS builder

COPY --from=uv /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=0

WORKDIR /app

RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-install-project --no-dev

COPY pyproject.toml uv.lock README.md LICENSE ./
COPY src ./src
COPY presets ./presets
COPY schemas ./schemas
COPY docs/source-access-matrix.json ./docs/source-access-matrix.json

RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev

# --- Runtime stage ---
FROM python:3.14.11-slim-trixie@sha256:4f5e968fa5626f4e8cd05b669f930d985d25643c98017d71e4a013f42c5debe0

RUN python -m pip uninstall --yes setuptools && \
    python -c 'from pathlib import Path; import ensurepip; [wheel.unlink() for wheel in (Path(ensurepip.__file__).parent / "_bundled").glob("setuptools-*.whl")]' && \
    groupadd --system --gid 10001 radar && \
    useradd --system --gid radar --uid 10001 --create-home radar && \
    mkdir -p /data && \
    chown radar:radar /data && \
    chmod 0700 /data

WORKDIR /app

COPY --from=builder --chown=radar:radar /app/.venv /app/.venv
COPY --from=builder --chown=radar:radar /app/src /app/src
COPY --from=builder --chown=radar:radar /app/presets /app/presets
COPY --from=builder --chown=radar:radar /app/schemas /app/schemas
COPY --from=builder --chown=radar:radar /app/docs /app/docs
COPY --from=builder --chown=radar:radar /app/pyproject.toml /app/pyproject.toml

ENV PATH="/app/.venv/bin:$PATH" \
    RADAR_DATA_DIR="/data" \
    PYTHONDONTWRITEBYTECODE="1"

VOLUME ["/data"]
USER 10001:10001

ENTRYPOINT ["/app/.venv/bin/radar"]
CMD ["--help"]
