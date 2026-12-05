# Rank and classify evidence

## Intent

Help the reader understand why a development matters while distinguishing
official statements, original research, independent evaluations, journalism,
expert opinion and community discussion.

## Scope

In scope: source-role labels, claim/uncertainty distinctions, evidence-based
significance ordering, dynamic Russian section names, and routine-release
filtering independent of source type.

Out of scope: urgency alerts, ranking by engagement alone, presenting forecasts
as facts, or forcing every category into every issue.

## Approach

Use versioned source-role and claim-status enums, four ordinal ranking signals
with a reproducible weighted formula and deterministic tie-breaks, and one
primary category plus optional tags. Keep source authority separate from
corroboration and do not use engagement as a ranking signal. Proposed quality
weights remain for acceptance evaluation, not story ranking.
