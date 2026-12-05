# Design: Bounded, reviewable editorial acceptance

Maintain two evidence layers: deterministic offline contract checks and
optional actual local-model quality evaluation. Use a versioned, publication-
safe corpus of at least 12 annotated cases spanning claim support,
contradiction/common origin, experimental conditions, negation/limitations,
technical/numeric detail, Russian translation, release noise, empty period,
and budget truncation. Preserve the source snippets and gold evidence mapping
needed to score claims without copying private reports.

Two reviewers independently score six dimensions from 0–4 with explicit
anchors (0 absent/false, 1 materially deficient, 2 partial with material
gaps, 3 meets requirement, 4 strong and complete). Resolve >1-point
disagreements through a third reviewer. The weighted mean uses the product
brief's 25/25/20/15/10/5 proposal, but is a review metric, not a semantic
truth oracle. Release quality claim thresholds are in the spec; any fabricated
citation, materially false/reversed claim, unaccounted relevant item, low
dimension score or missing review blocks acceptance.

Actual runs are opt-in, local-first and bounded as one evaluation: at most 4
calls per pass, 60 charged calls total, two attempts per unit and 60 minutes
wall-clock. Do not split a corpus across jobs to evade the aggregate limit.
Record identifiers, digests, counts, failures and review only. No credentials,
private reports or weights enter Git. No actual run means actual model quality
remains unverified.
