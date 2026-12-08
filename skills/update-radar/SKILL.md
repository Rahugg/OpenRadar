---
name: update-radar
description: "Use when an existing radar needs new evidence or candidates while retaining user customization."
---

# Update Radar
Read ../../docs/research-methodology.md and ../../docs/collection-policy.md. Run offline audit first, identify taxonomy gaps and stale sources, use discover-curated-lists and targeted discovery under a single shared budget. Verify new entries as candidates, deduplicate by canonical identity and stable IDs. Preserve user exclusions, enabled flags, priority overrides, report settings, credentials references and history. Never import secret values. Produce a before/after patch with additions, replacements and evidence dates; do not overwrite automatically. Validate new config offline, require explicit approval to enable new sources, and note inaccessible sources. For changed endpoints review access matrix, use fixture tests before live integration. Return summary and proposed patch; no blind refresh or deleting inactive candidates based on access failure.

## Contract

Read [shared operating contract](../README.md#shared-operating-contract) before this workflow. It defines tool bounds, ordered steps, evidence levels, failure handling and examples.

- Prerequisites: Existing non-secret preset, stable IDs and recorded user overrides; audit result first.
- Scope: Prepare a reviewable merge proposal; no automatic overwrite, activation or secret import.
- Permitted tools: Offline config/schema readers, bounded public search/read and local validators.
- Forbidden inputs/actions: Credential values, private reports, automatic overwrite/activation, or deleting entries from failed access.
- Output: Before/after diff, conflicts, preserved overrides, evidence dates, matrix changes and validation result; unresolved conflicts stay pending.
- Known limits: Unavailable evidence or validator support means the affected changes remain pending and disabled.
- Validation: Compare with the cited update, update-conflict, and malformed-preset cases; label unexecuted scenarios untested.
- Regression cases: update, update-conflict, malformed-preset in [evals/cases.json](../../evals/cases.json).

Apply the shared quality gate before returning. Missing tools/evidence produce pending records and explicit gaps, never invented validation.
