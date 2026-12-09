---
name: create-radar
description: "Use when a new topic radar, watchlist or declarative preset is requested."
---

# Create Radar
Read ../../docs/research-methodology.md, ../../docs/collection-policy.md, ../../ARCHITECTURE.md and the AI Engineering example. Define scope, audience, languages, timeliness and exclusions. Run discover-curated-lists first, then discover-people, discover-sources and discover-alternatives as appropriate; share one research budget across subskills. Map coverage gaps to query families. Verify identity and evidence, separate discovery-only sources from authorized feeds. Assemble a versioned preset directory with radar.yaml, people.yaml, sources.yaml, projects.yaml, discovery.yaml, report.md and README; use schema contract and stable IDs. Include rationale and verification status, no secrets/executable instructions. Do not activate sources without access matrix and user approval. Show diff if replacing existing config. Run offline validator (or runtime validator once implemented). Return top directories, highest-value candidates, report scope and unavailable sources, plus config path. No invented evidence or mandatory cloud API. If web access unavailable, generate pending seed config and explicit research gaps only.

## Contract

Read [shared operating contract](../README.md#shared-operating-contract) before this workflow. It defines tool bounds, ordered steps, evidence levels, failure handling and examples.

- Prerequisites: A topic, audience, languages and exclusions; an existing preset only when explicitly selected.
- Scope: Research and propose configuration; runtime collection and source activation are separate.
- Permitted tools: Bounded public search/read, local schema validators, and non-secret repository configuration readers.
- Forbidden inputs/actions: Credentials, private reports, executable preset content, unreviewed installs, or source activation.
- Output: Versioned preset paths, scope, source matrix, gaps, validation command/result and reviewable diff.
- Known limits: Missing research access allows only pending seed configuration; it does not count as verified coverage.
- Validation: Compare with the cited unfamiliar-topic, malformed-preset, and incomplete-evidence cases; label unexecuted scenarios untested.
- Regression cases: unfamiliar-topic, malformed-preset, incomplete-evidence in [evals/cases.json](../../evals/cases.json).

Apply the shared quality gate before returning. Missing tools/evidence produce pending records and explicit gaps, never invented validation.
