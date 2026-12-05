# Set editorial acceptance gates

## Intent

The project has substantial synthetic tests, but those do not establish that a
real model produces a complete, useful, accurate Russian newspaper. Define
honest release gates and a repeatable evaluation path without spending
unbounded inference or network budgets.

## Scope

In scope: fixed evaluation corpus, claim/source checks, omission accounting,
language/format checks, manual review record, model/profile identity, and clear
separation of synthetic verification from actual generation evidence.

Out of scope: a claim of perfect summaries, unrestricted model calls, telemetry,
uploading private reports, or mandatory cloud AI.

## Approach

Use a versioned set of at least 12 publication-safe annotated cases, a six-
dimension 0–4 reviewer rubric, hard factual/citation/omission gates, fixed
score thresholds, two independent reviewers and recorded adjudication. Offline
checks stay separate from opt-in actual local-model runs. Bound each run by
production budgets and retain only safe identities, counts, scores and results.
