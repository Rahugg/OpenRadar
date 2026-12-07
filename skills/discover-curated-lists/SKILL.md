---
name: discover-curated-lists
description: "Use when a topic needs credible directories, expert lists, blogrolls or conference discovery roots."
---

# Discover Curated Lists
Read ../../docs/research-methodology.md. Define niche and adjacent terminology. Search independently for awesome lists, practitioner-maintained resources, forum recommendations, conference speakers, public X lists if accessible and repository collections. Prioritize original curated collections over generic SEO pages. Open relevant pages; record maintainer, URL, visible date, evidence of relevant entries, editorial or automated ranking method, coverage limits and maintenance. Compare overlap; trace original references, avoid circular copies. Return 3–8 strong directories when available, not a quota; explain why each helps discover new people, include exact links and dates. Record page_checked vs pending/rate_limited; page accessible is not automation authorization. Follow only relevant references within 2 bounded rounds and shared budget. Return candidate entries in discovery.yaml contract, disabled by default. If only old lists found, label archive. Do not invent list, publication date or rank; disclose access failures. Example success: find and inspect a maintained agentic coding list like Barnaby Robson or Tom Rochette and explain how to derive candidates from it, not just repeat names.

## Contract

Read [shared operating contract](../README.md#shared-operating-contract) before this workflow. It defines tool bounds, ordered steps, evidence levels, failure handling and examples.

- Prerequisites: A niche, terminology and exclusions; optional non-secret directory seeds.
- Scope: Discover candidate sources of sources; directories are not scheduled news feeds.
- Permitted tools: Bounded public search/read and offline candidate-list comparison.
- Forbidden inputs/actions: Credentials, private reports, bulk probing, or treating a directory as an authorized feed.
- Output: Directory table: stable ID, maintainer, canonical URL, dates, ranking method, useful entries, limits; disabled discovery patch.
- Known limits: Page access and list inclusion do not verify candidate identity, current activity, or collection permission.
- Validation: Compare with the cited curated-first and incomplete-evidence cases; label unexecuted scenarios untested.
- Regression cases: curated-first, incomplete-evidence in [evals/cases.json](../../evals/cases.json).

Apply the shared quality gate before returning. Missing tools/evidence produce pending records and explicit gaps, never invented validation.
