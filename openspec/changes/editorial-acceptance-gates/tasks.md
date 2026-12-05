# Tasks

## 1. Define the evaluation artifact
- [ ] 1.1 Create at least 12 publication-safe annotated cases covering every required scenario in the editorial acceptance spec.
- [ ] 1.2 Add scoring guidance with 0–4 anchors for all six dimensions and examples of material failure.
- [ ] 1.3 Define claim-to-evidence, citation-membership, omission-accounting, Russian-language, format and output-bound checks.
- [ ] 1.4 Record two independent reviewers and third-reviewer adjudication for >1-point differences.

## 2. Implement and record gates
- [ ] 2.1 Add deterministic offline validation and report exactly which claims each check supports.
- [ ] 2.2 Add an opt-in local-model evaluation procedure capped across the whole corpus at 4 calls/pass, 60 charged calls total, two attempts/unit and 60 minutes; do not evade by splitting jobs.
- [ ] 2.3 Record code/profile/model/corpus identity, actual attempts, failures, rubric scores, disagreement and decision without private data/secrets.
- [ ] 2.4 Enforce hard failures and numerical thresholds from the spec; incomplete cases cannot pass.
- [ ] 2.5 Document that synthetic success cannot establish semantic quality and no actual accepted model run means model quality remains unverified.
