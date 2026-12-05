# Contributing to OpenRadar

Thank you for contributing! OpenRadar is a local-first, source-grounded intelligence CLI.

## Ground Rules

- **Never commit secrets, personal reports, SQLite databases, or model weights.**
- **Presets are declarative data, never executable code.**
- **No silent source activation:** newly added presets, people, and channels must default to disabled (`"enabled": false`).
- **No uncontrolled crawlers or paid fallbacks in tests or CI.**

## Gitflow and Commits

- `master` is the protected release branch. `develop` is the integration branch.
- Start feature work from `develop` on a named branch such as
  `feature/telegram-edition-status` or `feature/full-preset-coverage`.
- Run the local checks before opening a proposal pull request from the feature
  branch to `master`. Merge only after GitHub Actions passes. Make changes to
  long-lived branches through pull requests.
- After a merge to `master`, sync `master` back into `develop` before starting
  the next proposal branch.
- Use a clear subject and a body separated by a blank line. Prefer
  `<type>(<scope>): <imperative summary>` for the subject. Use the body to say
  why the change is needed, what changed, and which checks actually ran. Keep
  unrelated changes in separate commits; never claim checks that were not run.
- Coding agents may help implement and review changes, but they are development
  tools only. OpenRadar runtime must not depend on coding agents or Codex.

## Proposing People, Sources, or Presets

1. **People:** Provide primary identity evidence (cross-linked personal site/profile), dated original technical work, topical relevance, and a candidate publishing channel (RSS/Atom/JSON Feed/GitHub Releases).
2. **Sources:** Provide exact canonical HTTPS endpoint, policy/terms/robots evidence in `docs/source-access-matrix.json`, and expected format. Keep `policy_unknown` if access terms are unverified.
3. **Custom Presets:** Validate with `uv run --locked radar preset validate <dir>`.
4. Validate preset changes and keep one-time audit output outside the public tree:
   ```sh
   uv run --locked python scripts/validate_runtime.py
   PYTHONPATH=src python3 -m radar.inventory > /tmp/openradar-preset-coverage.json
   ```

## Code, Adapters, Providers, and Skills

- **Adapters & Network:** All public collection must route through `src/radar/governor.py` and `src/radar/net.py` (no direct `urllib`/`requests`/subprocesses bypassing rate limits, SSRF checks, or TLS pinning).
- **AI Providers:** Use separate bounded clients in `src/radar/inference.py` with explicit per-radar activation, privacy/cost notice acceptance, and extractive fallback.
- **Skills:** Keep canonical skills under `skills/<name>/SKILL.md` following the Agent Skills specification.
- **Extra Scrutiny:** Changes to `credentials.py`, `net.py`, `governor.py`, `inference.py`, `delivery.py`, `scripts/`, `pyproject.toml`/`uv.lock`, `Dockerfile`, `compose.yaml`, or `.github/workflows/` require explicit maintainer review.

## Local Checks Before Opening a PR

```sh
uv sync --locked --no-install-project --no-dev
PYTHONPATH=src:tests uv run --locked --no-sync --no-dev python -W error -m unittest discover -s tests -q
(
  RADAR_DATA_DIR=$(mktemp -d)
  export RADAR_DATA_DIR
  trap 'rm -rf -- "$RADAR_DATA_DIR"' EXIT
  PYTHONPATH=src uv run --locked --no-sync --no-dev python -m radar run ai-engineering --fixtures
)
PYTHONPATH=src uv run --locked --no-sync --no-dev python scripts/validate_runtime.py
PYTHONPATH=src uv run --locked --no-sync --no-dev python scripts/evaluate_reports.py
uv audit --locked
```

Report security vulnerabilities privately per [SECURITY.md](SECURITY.md).
