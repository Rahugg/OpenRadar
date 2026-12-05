# Create story-centered editions

## Intent

The product vision asks for a newspaper that explains important developments,
not a list of unrelated article summaries. Related primary statements,
research, advisories and expert analysis should form one traceable story.

## Scope

In scope: deterministic grouping inputs, story identity, evidence membership,
one primary category, secondary tags, source relationships, and duplicate
suppression in an issue.

Out of scope: unrestricted link crawling, model-invented sources, forced
sections, social-media scraping, or grouping based only on title similarity.

## Approach

Treat `editions.py` as production and `newspaper.py` as legacy compatibility.
Group exact canonical/reference edges deterministically; allow other merges
only with two evidence-backed matching event attributes. Persist stable story
identity and common-origin/independent provenance, split oversized units
deterministically, and keep grouping within existing budgets.
