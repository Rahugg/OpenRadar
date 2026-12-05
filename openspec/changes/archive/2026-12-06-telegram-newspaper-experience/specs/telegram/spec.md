# Delta for Telegram newspaper UX

## MODIFIED Requirements

### Requirement: Telegram exposes digest and diagnostic actions
The paired private `/start` menu MUST place daily issue, weekly issue, History
and Settings as primary actions. `/today`, `/weekly`, `/history`, `/latest`,
`/settings`, `/sources`, `/status`, `/doctor`, and `/demo` MUST follow the
meanings documented in `docs/telegram.md`. Source/model diagnostics MUST stay
secondary to the primary reading actions. Commands and callbacks MUST apply
the same private-chat pairing and authorization checks.

#### Scenario: Open the private menu
- GIVEN the paired user sends `/start` in the private chat
- WHEN the bot replies
- THEN daily, weekly, History and Settings MUST be visible as primary choices
- AND a non-paired chat MUST receive no report, source details, or settings

#### Scenario: Inspect source and article counts
- GIVEN the user sends `/status` or `/sources`
- WHEN counts are shown
- THEN catalogue records, approved working channels, checked channel outcomes,
  selected materials and model attempts MUST have distinct labels and scopes

#### Scenario: Read the latest saved issue
- GIVEN a saved non-demo issue exists
- WHEN `/latest` is used
- THEN the bot MUST send it without starting collection or inference
- AND an empty technical issue MUST remain distinguishable from no saved issue

## ADDED Requirements

### Requirement: Run period requests as one durable Telegram job
Each daily/weekly button and matching command MUST create at most one durable
job for the accepted update ID and period. The polling thread MUST own Telegram
API calls; worker work MUST use its isolated database connection. Progress
MUST reflect persisted collection, analysis, composition, save, delivery,
partial, failed, cancelled or not-started state; no percentage may be invented.
Duplicate/stale updates MUST be idempotent. Busy-time rejected actions MUST
remain rejected after restart. The saved issue and outbox MUST be committed
before progress says the issue is ready. Ambiguous delivery MUST never be
automatically replayed.

#### Scenario: Daily request succeeds
- GIVEN a paired user chooses “За последний день” or `/today`
- WHEN the job runs
- THEN the frozen window MUST be the requested 24-hour period
- AND progress MUST show real collection, analysis, save and delivery stages
- AND the delivered article MUST link to sources actually used

#### Scenario: Duplicate or busy callback arrives
- GIVEN one period job is active or finalizing
- WHEN the user repeats that or another period action
- THEN the original job MUST remain the only active job
- AND the bot MUST say the new request did not start
- AND the decision MUST NOT be replayed after restart

#### Scenario: Process restarts during a job
- GIVEN the accepted Telegram update and durable job state were committed
- WHEN the process restarts
- THEN the job MUST resume only from persisted state and original frozen inputs
- AND callback acknowledgement expiry MUST NOT erase an already accepted job
- AND no source, attempt or deadline budget may reset

#### Scenario: No relevant item or all collection fails
- GIVEN collection found no relevant dated material, or all requested channels
  failed/deferred
- WHEN the terminal message is rendered
- THEN quiet checked coverage MUST be distinguished from failure/deferment
- AND no-news MUST NOT be inferred from failed or unchecked sources
- AND empty/partial output MUST be labelled honestly

#### Scenario: Delivery is ambiguous
- GIVEN Telegram may have accepted the message but the response was lost
- WHEN the sender records delivery state
- THEN it MUST show delivery as unconfirmed
- AND MUST NOT automatically resend in HTML or fallback format

### Requirement: Synthesize a seven-day newspaper rather than concatenate days
The weekly issue MUST analyze the frozen seven-day corpus and group repeated
coverage under stable story identities. For each multi-day story, the issue
MUST identify chronology and distinguish new evidence, changed claims,
contradictions, repeated/common-origin reporting and unresolved status. A
single-day story MAY appear without a trend claim. The issue MUST say that no
trend is established when the available evidence does not support one; it MUST
NOT infer trends from publication volume alone or concatenate daily reports.

#### Scenario: A story develops across the week
- GIVEN validated evidence shows a sequence of events or a changed result
- WHEN `/weekly` completes
- THEN the story MUST describe dated development in order
- AND MUST link each material claim to the source(s) used

#### Scenario: Repeated reports add no new evidence
- GIVEN several reports repeat one original statement during the week
- WHEN weekly synthesis runs
- THEN they MUST be grouped as common-origin coverage
- AND MUST NOT be described as corroboration or a trend

#### Scenario: Separate stories occur on separate days
- GIVEN events have no supported shared identity or causal relationship
- WHEN the weekly issue is composed
- THEN they MUST remain separate stories
- AND chronological proximity alone MUST NOT merge them

#### Scenario: Evidence does not establish a trend
- GIVEN only one observation exists or the seven-day corpus lacks comparable
  evidence
- WHEN the weekly issue is composed
- THEN it MUST say that no trend can be established from available material
- AND MUST NOT invent a weekly direction

### Requirement: Deliver readable private articles with intact citations
Issue delivery MUST use the paired private chat, preserve escaped Rich HTML or
documented fallback semantics, and split overlong content only at safe
paragraph/article boundaries. Every source link MUST remain attached to its
story; no claim may lose its citation during chunking. Coverage and diagnostics
MUST remain secondary to stories. History MUST expose saved issue date/period
and its completion/coverage labels. `/settings`, `/sources`, `/doctor`, and
`/demo` MUST not silently start a period collection job.

#### Scenario: Telegram message limit is exceeded
- GIVEN a valid saved issue exceeds one Telegram message limit
- WHEN it is sent
- THEN it MUST be split at a paragraph or story boundary
- AND each chunk MUST preserve its story heading and applicable source links
- AND no HTML tag or link may be split into malformed fragments

#### Scenario: Telegram explicitly rejects rich HTML
- GIVEN Telegram explicitly rejects an HTML-formatted send
- WHEN the documented compatible fallback is attempted
- THEN the fallback MUST preserve text and links
- AND it MUST occur only after an explicit rejection, not an ambiguous send

#### Scenario: History contains partial and complete issues
- GIVEN History has issues with different collection/editorial states
- WHEN a saved issue is opened
- THEN its period, date, collection state, editorial state and delivery state
  MUST remain visible

#### Scenario: Settings or diagnostic route is used
- GIVEN the user invokes `/settings`, `/sources`, `/doctor`, or `/demo`
- WHEN the bot responds
- THEN it MUST perform only that route's documented action
- AND MUST NOT create a daily or weekly collection job
