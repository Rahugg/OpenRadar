# Current product contract

This baseline records the behavior promised by the maintained project docs.
It is not a claim that every path has passed live end-to-end verification.

## Requirements

### Requirement: Prepare a source-linked period digest
The application MUST allow the user to request a digest for the last 24 hours
or last 7 days and MUST retain links to the collected publications.

#### Scenario: Request a daily digest
- GIVEN the application is running and a private Telegram chat is paired
- WHEN the user requests `/today`
- THEN the application prepares an issue for the selected 24-hour window
- AND the issue links to the publications used

#### Scenario: Request a weekly digest
- GIVEN the application is running and a private Telegram chat is paired
- WHEN the user requests `/weekly`
- THEN the application prepares an issue for the selected 7-day window

### Requirement: Keep the issue bounded by available evidence
The application MUST include only relevant, dated material available to the
selected workflow. A catalogue entry MUST NOT be counted as an article or as a
working collection channel. A maximum article count MUST be described as a cap,
not a promised minimum.

#### Scenario: No relevant publication exists in the window
- GIVEN approved channels were checked or their eligible cache was used
- AND no relevant dated publication was found in the period
- WHEN the issue is prepared
- THEN the application MUST NOT invent a story to fill the issue
- AND it MUST distinguish a quiet checked channel from a failed channel

### Requirement: Respect free public access and collection policy
Normal AI Engineering collection MUST use only exact reviewed free-public
channel plans admitted by the qualification policy. The application MUST NOT
bypass paywalls, require publisher accounts, silently activate discoveries, or
fall back automatically to paid search or AI services.

#### Scenario: A candidate endpoint is not qualified
- GIVEN a source appears in the catalogue but has no matching qualification
  evidence for its current plan
- WHEN the normal daily collector selects channels
- THEN the candidate MUST remain outside normal collection
- AND the catalogue record MUST remain distinguishable from a working channel

### Requirement: Keep local data and Telegram delivery private by default
Collection state, reports, database, pairing state and credentials MUST remain
in local application storage outside the source checkout. Telegram MUST be used
only for the paired private chat unless a future approved spec changes scope.

#### Scenario: A report is delivered
- GIVEN the recipient is the locally paired private chat
- WHEN an issue is sent
- THEN the delivery MUST contain the selected issue and its source links
- AND ambiguous delivery MUST NOT trigger an automatic duplicate send
