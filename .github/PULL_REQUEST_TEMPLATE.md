## Summary

Describe the change and why it is needed.

## Checklist

- [ ] No secrets, `.env` files, personal reports, SQLite databases, or model weights included.
- [ ] All tests pass (`uv run --locked python -W error -m unittest discover -s tests -q`).
- [ ] Runtime validator passes (`uv run --locked python scripts/validate_runtime.py`).
- [ ] If adding/updating people or sources in `presets/ai-engineering/`:
  - [ ] Primary identity and dated work evidence URLs are included in `docs/source-access-matrix.json`.
  - [ ] All new seed entries remain disabled (`"enabled": false`) by default.
  - [ ] `docs/review/preset-coverage.json` and `docs/review/PRESET-AUDIT.md` are regenerated.
- [ ] Extra maintainer review requested if touching credentials, network governor, executable scripts, dependencies, Docker, or `.github/workflows/`.
