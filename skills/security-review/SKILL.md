---
name: security-review
description: "Use when repository, collector, credential, skill or release security needs review."
---

# Security Review
Read ../../SECURITY.md, ../../docs/threat-model.md, ../../docs/collection-policy.md and ../../docs/release-guide.md. Identify trust boundaries and inspect relevant code/config only; never reveal real secrets. Check keychain backend, env loading, logs, redirection, model input, SQLite, Telegram authorization, URL validation/SSRF, DNS binding, budgets/cache/cooldown, parser size limits and unsafe imports. Inspect skills and scripts for secret access, remote code, arbitrary execution, privilege escalation or instructions copied from untrusted pages. Review locked dependencies, licenses, CI SHA pinning and fork permissions; run available secret scan, dependency audit, static analysis and offline tests with synthetic canaries. Do not install unreviewed scanner or make live attack requests. Report findings with severity, file/line evidence, reproducible safe test, mitigation, unresolved risk and actual command output status. Critical/high exploitable issue blocks release; no claim of zero CVEs. If a real credential found, stop public publication and advise rotation without printing key. Do not publish or change branch protection without approval.

## Contract

Read [shared operating contract](../README.md#shared-operating-contract) before this workflow. It defines tool bounds, ordered steps, evidence levels, failure handling and examples.

- Prerequisites: Explicit repository paths and requirements; safe fixtures and available local checks only.
- Scope: Inspect code and synthetic failure paths; never open real secret stores, run attack traffic or certify zero vulnerabilities.
- Permitted tools: Offline source/config readers, already available local scanners and synthetic tests.
- Forbidden inputs/actions: Real credentials, Keychain contents, private reports, live attack requests, unreviewed scanner installs, or policy changes.
- Output: Finding ID/severity/path:line, trust boundary, reproducible safe check, impact, mitigation, status and residual risk; actual commands and failures.
- Known limits: Missing tools or live validation leave explicit residual risk; this review cannot certify no vulnerabilities.
- Validation: Compare with the cited injection, malformed-preset, and incomplete-evidence cases; label unexecuted scenarios untested.
- Regression cases: injection, malformed-preset, incomplete-evidence in [evals/cases.json](../../evals/cases.json).

Apply the shared quality gate before returning. Missing tools/evidence produce pending records and explicit gaps, never invented validation.
