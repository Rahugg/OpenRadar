# Build the bounded local editorial pipeline

## Intent
Turn all relevant collected material into coherent, accurate and useful Russian stories through staged local editing rather than shallow single-prompt summaries.

## Scope
Evidence extraction, event/entity relationships, comparison, significance, categories, Russian composition/style, detail retention, source validation and bounded hierarchical analysis. Model profile evaluation remains local-first.

## Approach
Use `editions.py` as the sole production path; `newspaper.py` remains legacy.
Version structured work-unit outputs with evidence IDs and Python-resolved
URLs. In profile v1, express extraction, source relations, dossier and Russian
composition in one response per existing work unit; preserve 4 calls/pass, 60
calls/job, two attempts/unit, 60-second pause and 60-minute deadline. Any
multi-call expansion requires a separately versioned budget/profile migration.
