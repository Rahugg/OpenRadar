# OpenSpec backlog implementation and CI gates

Implement the proposed OpenSpec backlog in OpenRadar with evidence for each completed change and reviewable Gitflow pull requests. Establish clear test gates first. Follow repository scope, security, collection policy, and OpenSpec rules.

## In scope

- First, add an OpenSpec change and CI workflow that runs the unit/regression suite, deterministic offline end-to-end smoke, runtime validation, synthetic report evaluation, and locked dependency audit on pushes and pull requests to `develop` and `master`.
- Then review and implement all 15 product proposals in `openspec/README.md`, one at a time. Audit current behavior and settle each proposal’s requirements before coding.
- Land one proposal per PR. Start in the backlog’s listed priority order after the CI gate; respect dependencies and evidence gates found during each proposal audit.
- Use OpenSpec artifacts throughout: proposal, design, delta specs, tasks, verification evidence, and archive/current-spec updates only after acceptance criteria pass.
- Use subagents for bounded, independent audits or review. Keep implementation sequential and review all agent output and edits.
- Keep changes small and follow `README.md`, `ARCHITECTURE.md`, `SECURITY.md`, and `docs/collection-policy.md`.
- CI scope is test and quality checks; deployment automation is not requested.

## Decisions

- **PR scope:** One proposal per PR. This matches `openspec/README.md`, which says to pick one proposal, review its audit and delta before coding, and archive only after its acceptance criteria pass.
- **CI baseline:** Neither `develop` nor `master` contains `.github/workflows/ci.yml`. Add locked unit/regression checks, the documented offline `--fixtures` end-to-end flow, runtime validation, synthetic report evaluation, and locked dependency audit. Never use live source collection or Telegram in CI.
- **Execution order:** Use the listed backlog priorities as the starting order after CI, then apply dependencies. Qualified source coverage coordinates with full preset collection and people coverage; event discovery provides evidence to story-centered editions; deployment work gates Docker on native completion; editorial acceptance gates depend on real pipeline outputs.
- **Evidence:** The mapped Definition of Done in `openspec/vision-coverage.md` is target coverage, not proof of implementation. Record actual evidence and limitations in each proposal; do not check tasks or archive based on synthetic happy paths alone.
- **Branch source:** Start working branches from `develop`. Open proposal PRs into `master` after local checks pass. Merge after the GitHub Actions check passes, then sync merged `master` back into `develop`.

## Done

Each PR implements one agreed proposal, passes its offline fixture and applicable bounded verification steps, records actual evidence and limitations, and updates OpenSpec current specs/archive only when acceptance criteria pass. Required CI gates pass before promotion to `master`. The full backlog is complete when the CI change and all 15 proposals have landed through that process.

## Open questions

- None. The confirmed remote is `Rahugg/OpenRadar`; working branches start from `develop`, and PRs target `master`.

## Task 1: Add the CI gate

- Land the OpenSpec foundation and the CI test gate in the first PR. Implement each of the 15 product proposals in a subsequent PR.
- Use the exact offline CLI smoke documented in `README.md`: `PYTHONPATH=src uv run --locked --no-sync --no-dev python -m radar run ai-engineering --fixtures` with a temporary CI data directory.
- Sync with `uv sync --locked --no-install-project --no-dev`.
- Run `PYTHONPATH=src:tests uv run --locked --no-sync --no-dev python -W error -m unittest discover -s tests -q`, `PYTHONPATH=src uv run --locked --no-sync --no-dev python scripts/validate_runtime.py`, `PYTHONPATH=src uv run --locked --no-sync --no-dev python scripts/evaluate_reports.py`, and `uv audit --locked`.
- Keep CI source collection and Telegram interactions offline. Use read-only GitHub Actions permissions and pin third-party actions to reviewed commit SHAs.
- Record actual local test outcomes. Leave the GitHub-check task open until a pull-request workflow run passes.
