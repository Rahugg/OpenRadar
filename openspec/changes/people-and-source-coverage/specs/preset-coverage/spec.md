# Delta for people and source coverage

## ADDED Requirements

### Requirement: Give every seed person an auditable terminal coverage state
The AI Engineering preset MUST retain all 92 seed people and record a
person-level research status for each. At minimum, terminal status MUST
distinguish `verified_publication_channels`, `no_verified_free_channel`,
`inconclusive`, and `not_researched`. A person MUST NOT be called covered by a
profile link, GitHub commits/activity, or an unverified account alone. Each
research result MUST record the evidence URL, evidence type, observation date,
publication scope, access class, and linked channel/plan identity when one
exists. The report MUST include the denominator (92 seed people plus additions
reported separately) and counts by status. Unknown, failed, or stale research
MUST NOT be silently counted as verified coverage.

#### Scenario: Original seed audit is complete
- GIVEN the 92 seed people have been reviewed
- WHEN person coverage is rendered
- THEN exactly 92 seed identities MUST each have one current terminal research
  status and dated evidence or an explicit reason evidence is unavailable
- AND added people MUST be reported outside the seed denominator
- AND missing or duplicate seed identities MUST fail the audit

#### Scenario: Person has several public channels
- GIVEN one person publishes distinct substantive material on multiple
  permitted channels
- WHEN channels are researched and qualified
- THEN each channel MAY be represented with verified identity and publication
  scope
- AND each collected publication MUST preserve its own channel and author
  attribution
- AND a channel found during research MUST NOT be called active until it
  passes the shared source state machine and approval rules

#### Scenario: A profile exists without publication evidence
- GIVEN a person has a public profile or GitHub activity but no verified
  substantive publication channel
- WHEN coverage is reported
- THEN the person MUST remain in the catalog
- AND MUST have `no_verified_free_channel` or `inconclusive` status with the
  evidence and reason
- AND MUST NOT count as a covered author

### Requirement: Evaluate authority by evidence, not popularity alone
Source role and authority MUST be based on documented expertise, originality,
evidence and provenance. Popularity or repeated syndication MUST NOT alone
count as independent confirmation. The catalog MUST distinguish firsthand
source claims, primary research, official statements, independent evaluation,
practitioner interpretation, journalism, discovery leads, and community
discussion.

#### Scenario: Community post points to a primary paper
- GIVEN an approved community source links to original research
- WHEN both are collected under their own approved scopes
- THEN the community post MAY provide discovery context
- AND the paper MUST retain its primary-research role and attribution
- AND shared-origin copies MUST NOT count as independent corroboration

### Requirement: Keep research gaps separate from source admission
Research MUST retain negative and inconclusive evidence and MUST NOT activate a
candidate without the exact-plan qualification and approval defined by
`qualified-free-coverage`. This change owns people/source coverage evidence;
the shared source-state machine owns eligibility, qualification, approval,
runtime admission, and revocation. An alternative channel MUST pass its own
identity, access, substantive-content, policy, and review evidence; it MUST
NOT be called equivalent solely because it covers a similar topic.

#### Scenario: A platform requires login or payment
- GIVEN public access requires credentials, payment, or circumvention
- WHEN the channel is evaluated
- THEN it MUST remain inactive and the person's gap MUST remain visible
- AND any proposed alternative MUST be independently evidenced and reviewed

#### Scenario: Research cannot establish a working channel
- GIVEN evidence is missing, stale, inaccessible, or contradictory
- WHEN person coverage is reported
- THEN status MUST be `inconclusive` or `no_verified_free_channel`, as
  applicable
- AND the report MUST preserve the evidence date, reason, and next review
  state without claiming a working channel
