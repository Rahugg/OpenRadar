# Current product contract

This baseline records the behavior promised by the maintained project docs.
It is not a claim that every path has passed live end-to-end verification.

## Purpose

Define the maintained application behavior and its product-level limits.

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

### Requirement: Freeze the due publication plans for each period job
Before collection begins, a period job MUST persist its radar and preset
version, reporting-window bounds, approved eligible plan IDs and fingerprints,
per-plan eligibility decisions, cache evidence, rotation tier, and schedule
timestamps. Only approved publication plans due under the recorded schedule
enter the coverage denominator. Removed, unqualified, manually excluded,
blocked, unapproved, no-free-channel, and not-due plans MUST remain visible as
separate catalog outcomes. The frozen expected set MUST NOT change when the
radar configuration changes or the job resumes.

#### Scenario: A secondary plan is not due yet
- GIVEN a secondary plan succeeded within its 48-hour minimum rotation
- WHEN a new period job freezes its expected set
- THEN the plan MUST be counted as not due with its next schedule time
- AND it MUST NOT be counted as checked or quiet

#### Scenario: A plan is removed after a prior job
- GIVEN a previous job snapshot contains a plan no longer in the active preset
- WHEN a new job freezes its catalog view
- THEN the removed plan MUST remain visible as a removed-plan gap
- AND it MUST NOT enter the new due denominator

### Requirement: Reconcile due-plan outcomes across retries and restarts
Each due plan MUST retain one current primary outcome and append-only attempt
history with the plan fingerprint, timestamp, safe reason or error class,
next eligible time, cache age, and rotation tier where known. A due plan deferred
by a request, time, provider, byte, or cooldown limit MUST remain in the due
denominator. Resumption MUST reuse the same job identity and existing request
governor reservations.

#### Scenario: A bounded pass defers a due plan
- GIVEN a due plan cannot be reached before an existing budget is exhausted
- WHEN the job resumes later
- THEN the earlier deferral MUST remain in attempt history
- AND the due denominator, frozen window, and request reservations MUST persist

### Requirement: Report coverage against the frozen due denominator
Collection coverage MUST persist per-plan outcomes and expose the due
denominator separately from not-due plans, blocked plans, exclusions, plans
awaiting approval, and plans without a verified free channel. Coverage MAY be
complete only when every due plan was fetched, satisfied by usable cache, or
successfully checked with no in-window publication. Any due plan still pending,
deferred, failed, or unavailable MUST make the edition partial while allowing
available material to be published.

#### Scenario: Some due plans remain unresolved at publication time
- GIVEN a deadline arrives with due plans still pending, deferred, or failed
- WHEN an edition is saved
- THEN it MUST identify the unresolved plan outcomes and due denominator
- AND it MUST NOT describe unresolved plans as quiet or imply full coverage

### Requirement: Use one bounded planner for background and requested collection
Background collection MUST use the same frozen jobs, rotation schedule, cache,
request governor, and outcome ledger as requested period collection. It MUST
NOT create a new job identity to reset reservations or collect a plan before
its recorded due time.

#### Scenario: Background collection resumes after restart
- GIVEN a job has due work deferred by a budget or cooldown
- WHEN background collection resumes
- THEN it MUST continue the same job at the permitted time
- AND its frozen due set and request history MUST remain intact
