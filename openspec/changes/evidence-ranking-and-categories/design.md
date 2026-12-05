# Design: Traceable role, claim, score and category metadata

Keep source role separate from claim status, and both separate from story
significance. Python validates the finite enums and source/evidence IDs. Model
outputs may propose metadata only for supplied sources; they cannot create
sources or citations. Store raw ordinal signals and profile version with the
story so the weighted score and deterministic tie-break can be recomputed.

The scoring formula is an ordering policy, not a factuality guarantee. Use the
specified four 0–3 signals, cap evidence strength for unconfirmed items, and
record any allowed editorial override with one enumerated reason. Primary
categories and secondary tags use one enum/label map shared with story grouping
and pipeline specs. Rendering omits unsupported sections and never duplicates
a story. Preserve default Russian output and source-supported uncertainty.
