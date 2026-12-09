# OpenRadar OpenSpec backlog

This directory uses OpenSpec's spec-driven change format: each proposed unit
of work has a `proposal.md`, delta `specs/`, `design.md`, and `tasks.md`.
`openspec/specs/` records the documented current contract. `openspec/changes/`
contains proposals, not promises that the behavior is already implemented.
When a change is implemented and verified, archive it and apply its deltas to
the current specs.

## Order

| Priority | Change | Goal | Status |
| --- | --- | --- | --- |
| P0 | [CI test gates](changes/archive/2026-12-06-ci-test-gates/proposal.md) | Run locked unit/regression tests and offline end-to-end checks before merge. | Implemented and verified; [GitHub Actions run 6](https://github.com/Rahugg/OpenRadar/actions/runs/47557952100) passed |
| P0 | [Clarify Telegram counts](changes/archive/2026-12-06-clarify-telegram-counts/proposal.md) | Explain article totals, source totals, and model attempts without ambiguous numbers. | Implemented and verified; see archived evidence |
| P0 | [Make incomplete editions explicit](changes/archive/2026-12-06-explicit-incomplete-editions/proposal.md) | Never label a partial collection or analysis as complete; preserve useful partial output and reasons. | Implemented and verified (PR #10; local suite 529 passed, 3 skipped) |
| P0 | [Cover the entire active preset](changes/archive/2026-12-06-full-active-preset-collection/proposal.md) | Consider all due approved channels under existing budgets and explain gaps. | Implemented and verified; see archived evidence |
| P0 | [Improve Telegram newspaper UX](changes/archive/2026-12-06-telegram-newspaper-experience/proposal.md) | One-tap daily/weekly flow, useful progress, history and quieter advanced settings. | Implemented and offline verified; live Telegram/mobile verification remains open |
| P1 | [Create story-centered editions](changes/archive/2026-12-06-story-centered-editions/proposal.md) | Group related publications into one evidence-backed story and avoid duplicate headlines. | Implemented and verified; see archived evidence |
| P1 | [Bounded event discovery](changes/archive/2026-12-07-bounded-event-discovery/proposal.md) | Discover related primary sources beyond preset people without unrestricted crawling. | Offline implementation verified; live recall and editorial quality remain unverified |
| P1 | [Rank and classify evidence](changes/archive/2026-12-07-evidence-ranking-and-categories/proposal.md) | Distinguish source types, claims, uncertainty, significance, and dynamic sections. | Implemented and offline verified; live model/editorial quality remains open |
| P1 | [Build the local editorial pipeline](changes/bounded-local-editorial-pipeline/proposal.md) | Analyze relevant material in stages and write grounded Russian stories. | Proposed; audit first |
| P2 | [Expand qualified free coverage](changes/qualified-free-coverage/proposal.md) | Improve useful free-source coverage without activating unverified endpoints or bypassing access controls. | In progress; launch counts implemented, per-plan qualification failure evidence incomplete |
| P2 | [Set editorial acceptance gates](changes/editorial-acceptance-gates/proposal.md) | Define reproducible, evidence-grounded release criteria beyond synthetic happy paths. | Offline corpus and record gate implemented; actual model run and human review remain open |
| P1 | [Secure runtime boundaries](changes/privacy-secure-runtime/proposal.md) | Protect local data, credentials and network access from untrusted content. | Proposed; policy-gated |
| P1 | [Prepare first run and deployments](changes/first-run-and-deployment/proposal.md) | Specify `./run`, private bot pairing, Native, Docker and AI modes. | Proposed |
| P2 | [Generalize radar presets](changes/archive/2026-12-08-reusable-radar-presets/proposal.md) | Make the engine consume complete declarative presets beyond AI-specific assumptions. | Implemented and verified; [PR #33](https://github.com/Rahugg/OpenRadar/pull/33) |
| P2 | [Improve people and source coverage](changes/people-and-source-coverage/proposal.md) | Preserve seed people and qualify legitimate free author/organization channels. | Proposed; evidence-gated |
| P2 | [Keep runtime independent of agent tools](changes/runtime-independence-and-skills/proposal.md) | Keep coding agents and Agent Skills in development-time workflows only. | Proposed; audit first |

The full brief-to-spec map and Definition of Done are in
[`vision-coverage.md`](vision-coverage.md). The target product is described in
[`../PRODUCT_VISION.md`](../PRODUCT_VISION.md).

## Rules for implementation

1. Pick one proposal. Review its existing-code audit and delta before coding.
2. Resolve spec/design questions in that proposal; do not implement another
   proposal as an incidental change.
3. Implement only after the requirements are agreed. Check tasks only when
   completed and verified; record actual evidence and limitations.
4. Archive only after its acceptance criteria pass and its delta is merged into
   `openspec/specs/`.

These proposals derive from the product scope in README.md, ARCHITECTURE.md,
docs/telegram.md, docs/source-coverage.md and the dated product specifications
under `docs/superpowers/specs/`. Their first implementation task is to compare
each requirement with current runtime behavior. Some proposed capabilities may
already be partially or substantially implemented.

Format reference: [OpenSpec concepts](https://github.com/Fission-AI/OpenSpec/blob/main/docs/concepts.md)
and [glossary](https://github.com/Fission-AI/OpenSpec/blob/main/docs/glossary.md).
