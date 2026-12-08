---
name: audit-radar
description: "Use when an existing radar may contain stale, duplicate, restricted or low-value entries."
---

# Audit Radar
Read ../../docs/collection-policy.md and ../../docs/research-methodology.md. Load only non-secret preset config. Validate syntax, IDs, duplicate URLs, provenance, status and user overrides offline. Sample high-priority sources with authorized access under budget; review cached evidence and recent original activity. Classify verified, pending, stale, inaccessible, rate-limited, restricted, duplicate and low signal with reasons. Distinguish no news from failed access. Audit directory sources weekly or on request, not continuous. Produce a proposed diff with keep/promote/defer/replace/remove recommendations; retain missing or inaccessible seeds unless user approves deletion. Suggest replacements with evidence via discovery skills. Report checked vs unchecked count and no mass probing. Do not silently change settings, enable sources or read credentials.

## Contract

Read [shared operating contract](../README.md#shared-operating-contract) before this workflow. It defines tool bounds, ordered steps, evidence levels, failure handling and examples.

- Prerequisites: Explicit non-secret preset paths, access matrix and override rules.
- Scope: Audit and propose a patch; preserve seeds and overrides, never infer inactivity from failed access.
- Permitted tools: Offline preset/evidence readers and bounded, authorized public-page search/read.
- Forbidden inputs/actions: Secrets, private reports, bulk probing, automatic activation, or deleting inaccessible seeds.
- Output: Finding IDs, evidence, severity, checked/unchecked counts, keep/defer recommendations, patch and regression checks.
- Known limits: A failed page check cannot establish inactivity; unobserved entries remain unchecked.
- Validation: Compare with the cited stale, malformed-preset, and incomplete-evidence cases; label unexecuted scenarios untested.
- Regression cases: stale, malformed-preset, incomplete-evidence in [evals/cases.json](../../evals/cases.json).

Apply the shared quality gate before returning. Missing tools/evidence produce pending records and explicit gaps, never invented validation.
