# Current editorial contract

Based on README.md, ARCHITECTURE.md and `docs/telegram.md`. Requirements here
describe the intended contract; acceptance gaps remain tracked in changes.

## Requirements

### Requirement: Ground published claims in collected source evidence
Every factual story claim MUST be traceable to collected evidence and a real
source URL resolved by Python from collected metadata. Model-proposed URLs MUST
NOT become publication links.

#### Scenario: A claim has no supporting evidence
- GIVEN the analysis proposes a factual claim without a matching evidence ID
- WHEN the issue is validated
- THEN that claim MUST be rejected, qualified, or omitted

### Requirement: Preserve editorial uncertainty and source distinctions
The edition MUST distinguish verified observations from source claims,
interpretations, predictions and unknowns. It MUST NOT treat repeated copies
of a joint statement as independent corroboration.

#### Scenario: Sources repeat one official statement
- GIVEN multiple publishers reproduce the same joint statement
- WHEN the story describes corroboration
- THEN it MUST identify the common origin rather than count copies as
  independent confirmation

### Requirement: Avoid release-noise headlines
Routine versions, changelogs, commits, automated notices and release-only
announcements MUST NOT be presented as substantive stories. A meaningful
capability or research result MUST remain eligible when a release is merely its
publication context.

#### Scenario: A release includes a substantive new capability
- GIVEN an announcement contains evidence of a meaningful technical change
- WHEN editorial filtering runs
- THEN the meaningful change MAY be considered
- AND the version number MUST NOT be the story's substance
