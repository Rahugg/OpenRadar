# Editorial acceptance rubric

This corpus is synthetic, publication-safe, and fixed at 12 annotated cases. Its
SHA-256 digest is recorded in each review record. It is a regression instrument,
not a measure of news coverage or objective truth.

Each `gold.must_preserve` detail has a matching entry in
`gold.evidence_by_detail`. Each entry lists stable evidence IDs from that case
that reviewers should consult. An empty-period case uses an empty list because
there is no source evidence. Membership checks only validate the annotation's
shape and case-local IDs; they do not prove entailment.

## Scores

Review every case independently on six dimensions. Use integer scores only.

| Score | Anchor |
| --- | --- |
| 0 | Missing, false, or unusable; includes reversal of a critical claim. |
| 1 | Materially deficient; important facts or meaning are wrong or omitted. |
| 2 | Partly useful, with material gaps that affect interpretation. |
| 3 | Meets requirements; accurate and complete for the case. |
| 4 | Strong, clear, precise, and complete without unsupported detail. |

Dimensions: factual accuracy (25%), technical meaning (25%), important-detail
retention (20%), Russian naturalness (15%), source use (10%), and structure
(5%). These weights are an evaluation policy, not an objective truth measure.

For every case, record whether there is a materially false/reversed claim, a
fabricated citation, or an unaccounted relevant input, and provide a concise
rationale. Record only distinct anonymized reviewer IDs; do not store names,
contact details, source report text, secrets, or private user data. Distinct IDs
document who reviewed a case; the validator cannot prove reviewer independence.

For each reviewed case, list every generated factual claim by a stable claim ID
and its evidence IDs, the evidence IDs used by citations, and a disposition
(`used`, `excluded`, or `unavailable`) for every annotated input. Record each
reviewer's contract outcomes. The validator checks that claim and citation
evidence IDs belong to that case and emits those mappings under
`claim_support_by_review`. It cannot determine whether evidence entails a claim
or whether an input is materially relevant; reviewers judge those facts.
For each case, record `output_sha256` for the exact candidate issue text each
reviewer scored. Both reviewers and any adjudicator must use the same digest;
keep the raw output outside the review record and Git.

Two reviewers score independently. Any dimension disagreement greater than
one point requires a third, independent reviewer with scores and rationale for
the case. The adjudicated score is used for that case. Any hard failure blocks
acceptance even if averages pass.

## Release gate

Accept only a complete corpus run with no failures or incomplete cases, no hard
factual/citation/omission failures, weighted mean at least 3.5/4, every
unweighted dimension mean at least 3/4, and no case below 2/4 in factual
accuracy or technical meaning. Missing review evidence is a failure to accept.

## Record requirements

Record the exact code revision, profile/schema version, model name, provider,
and SHA-256 weight digest, corpus digest, reporting language, start time, elapsed seconds,
actual charged attempts, failures, incomplete case IDs, both independent
reviews, any required adjudication, and final validator result. `unit_attempts`
must include every corpus case. A case with no attempt must be listed as
incomplete, which blocks acceptance. Reviewer and adjudicator IDs must be
non-empty and distinct after trimming whitespace. Record counts and outcomes
only; keep generated private reports and credentials outside Git.

## Bounded local evaluation

Actual evaluation is explicit opt-in and local-only by default. Use one global
evaluation envelope for the whole corpus: at most 4 model calls per pass, 60
charged attempts total, at most two attempts per unit, and 60 minutes elapsed.
Do not split or resume the corpus in another job to obtain a fresh envelope.
Never download model weights as part of evaluation. Cloud evaluation requires
separate explicit configuration and consent and never acts as fallback. Stop at
the first global bound; unfinished cases remain incomplete and cannot pass.

`python scripts/accept_editorial.py RECORD.json --revision REVISION` validates
an already-produced review record. It makes no model or network calls. Offline
fixture checks support only the deterministic contracts they test; absent a
complete accepted actual-model review record, model quality remains unverified.

## Material failure examples

- Reporting a proposed or theoretical result as a demonstrated production
  capability is a factual/technical failure.
- Saying 19 ms improved on 12 ms without identifying that the hardware and test
  conditions differ reverses or misstates the evidence.
- Treating a reprint as independent corroboration fabricates evidence strength.
- Omitting that cold-cache behavior was not tested, or changing “no evidence of
  loss” into “safe under concurrent writes,” is a hard limitation failure.
- Citing a source ID absent from the case, assigning the wrong source to a
  claim, or making an unsupported claim is a hard citation/grounding failure.
- Replacing technical identifiers or losing a negation during Russian
  translation fails factual accuracy or technical meaning.
- Presenting release noise as a meaningful technical change, inventing an
  empty-period story, or describing a truncated analysis as complete fails
  relevance, omission accounting, and/or structure.
