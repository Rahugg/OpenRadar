---
name: discover-sources
description: "Use when people, projects or watchlists need authorized feeds, APIs or publishing channels."
---

# Discover Sources
Read ../../docs/collection-policy.md and ../../docs/research-methodology.md. For each selected person/project, find original official site, advertised RSS/Atom, documented public API, repository releases and newsletters. Check current terms, auth, cost, limits, pagination, format, timestamps, conditional requests and robots requirements where applicable. Prefer API/feed; do not infer endpoint from landing page or scrape login-protected social platforms. Use small bounded checks only; no bulk registry validation or retry after rate-limit. Record canonical URL and exact endpoint only if verified, evidence/date, access matrix entry, collection interval, priority, status, missing prerequisites. If unavailable, propose authorized secondary publication but label its role; do not claim direct coverage. Return source patch disabled pending approval, tests to implement with fixtures, and coverage summary. Never read actual keys or authorize paid access. No generic crawler generation.

## Contract

Read [shared operating contract](../README.md#shared-operating-contract) before this workflow. It defines tool bounds, ordered steps, evidence levels, failure handling and examples.

- Prerequisites: Selected stable IDs, existing evidence and source access policy; public access tools if available.
- Scope: Plan collection mechanisms; do not implement a crawler, enable sources or inspect credentials.
- Permitted tools: Bounded public documentation/search/read and small policy-compliant endpoint checks.
- Forbidden inputs/actions: Secret values, paid access, bulk probing, login bypass, or inferred/guessed endpoints.
- Output: Per-source access matrix plus disabled patch: exact endpoint or null, method, scope, auth/cost, limits, timestamps, cache, evidence, failure and missing prerequisites.
- Known limits: A verified public endpoint still needs policy, receipt, schema and explicit approval before activation.
- Validation: Compare with the cited no-social and incomplete-evidence cases; label unexecuted scenarios untested.
- Regression cases: no-social, incomplete-evidence in [evals/cases.json](../../evals/cases.json).

Apply the shared quality gate before returning. Missing tools/evidence produce pending records and explicit gaps, never invented validation.
