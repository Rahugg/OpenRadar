# Design: Traceable role, claim, score and category metadata

Keep source role separate from claim status, and both separate from story
significance. Python validates the finite enums and source/evidence IDs. Model
outputs may propose metadata only for supplied sources; they cannot create
sources or citations. Store raw ordinal signals and profile version with the
story so the exact integer-hundredths score and deterministic tie-break can be
recomputed. Editorial overrides are trusted planner inputs, default to none,
and are excluded from model schemas and reusable model cache payloads.

The scoring formula is an ordering policy, not a factuality guarantee. Use the
specified four 0–3 signals, cap evidence strength for unconfirmed items, and
record any allowed trusted override with one enumerated reason. An expert
opinion category requires both opinion language in evidence and the
practitioner-analysis source role. Primary
categories and secondary tags use one enum/label map shared with story grouping
and pipeline specs. Rendering omits unsupported sections and never duplicates
a story. Preserve default Russian output and source-supported uncertainty.

## Existing implementation audit

| Path | Existing behavior | Boundary |
| --- | --- | --- |
| `radar.editorial` | Word-pattern categories, localized labels and coarse category priority. | These legacy categories are not the six-category evidence profile. |
| `radar.editions` | Production durable editor; source kinds come from `radar.newspaper.source_kind`; integer significance favors government notices, research/evaluation, statements and security terms. | It has no four-signal story score or structured claim status. |
| `radar.newspaper` | Earlier hierarchy pipeline with heuristic `source_kind`, fixed additive `significance`, and related-source grouping. | Kept separate from the durable editor; do not treat its integer as the proposed score. |

The durable editor derives source roles from frozen source kinds and claim
statuses from validated claims and their cited fragments. It validates model
proposals for categories, tags, ordinal signals, and optional overrides; missing
signals use a bounded deterministic fallback. Combined stories receive a
weighted score and deterministic ordering key. The rendered issue uses that
order and shows localized categories, supported tags, claim uncertainty,
source attribution, and override explanations. Cache keys include
`EDITORIAL_PROFILE_VERSION` and cached story payloads retain the validated
metadata. Full live model acceptance checks remain unverified; offline fixtures
exercise the validation and rendering paths.

When deterministic story fragmentation produces multiple analyzed parts for
one story, aggregate each ranking signal independently using the maximum among
checked parts. This lets any checked part's strongest supported relevance,
impact, evidence, or novelty inform the single rendered story. Unchecked parts
remain listed by the edition omission ledger. The aggregation is part of the
durable edition profile so prior cached per-part results are recombined under
the current rule.
