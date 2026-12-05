# Clarify Telegram counts

## Intent

Users reported confusing issue counters, including an unexplained `102` and a
number `4` interpreted as the number of articles. Make each displayed quantity
understandable from its label and explanation.

## Scope

In scope: status/issue counter names, definitions, grouping, and concise help
for Telegram output. Preserve machine-readable metrics where they are useful.

Out of scope: changing collection limits, retry budgets, article selection,
model-call budgets, preset contents, or source approvals.

## Approach

Trace each displayed quantity to persisted source data and a canonical unit,
scope, time window, and reset rule before changing its label. The reported
`102` remains unresolved until that trace is proven; never guess. Keep the
production attempt limits (4 per pass, 60 per job, 60 minutes) unchanged.
Require disjoint/reconcilable channel outcomes and distinct material, story
unit, fragment, request, cache, and attempt counts across all Telegram routes.
