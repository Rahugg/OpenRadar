# Current Telegram contract

Based on `docs/telegram.md`; re-check implementation before changing these
requirements.

## Purpose

Define the paired Telegram reader, delivery, diagnostics, and recovery contract.

## Requirements

### Requirement: Telegram exposes digest and diagnostic actions
The paired private `/start` menu MUST place daily issue, weekly issue, History
and Settings as primary actions. `/today`, `/weekly`, `/history`, `/latest`,
`/settings`, `/sources`, `/status`, `/doctor`, and `/demo` MUST follow the
meanings documented in `docs/telegram.md`. Source/model diagnostics MUST stay
secondary to the primary reading actions. Commands and callbacks MUST apply
the same private-chat pairing and authorization checks.

#### Scenario: Inspect configured versus working coverage
- GIVEN the user sends `/status`
- WHEN the bot replies
- THEN catalogue records, qualified working channels, and collected articles
  MUST be presented as distinct quantities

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

#### Scenario: Repeat a request while it is running
- GIVEN a digest job is active
- WHEN the user taps the same period action again
- THEN the bot MUST keep the existing job
- AND MUST explain that another job did not start

#### Scenario: Process restarts during a job
- GIVEN the accepted Telegram update and durable job state were committed
- WHEN the process restarts
- THEN the job MUST resume only from persisted state and original frozen inputs
- AND callback acknowledgement expiry MUST NOT erase an already accepted job
- AND no source, attempt or deadline budget may reset

#### Scenario: Delivery is ambiguous
- GIVEN Telegram may have accepted a message but the response was lost
- WHEN the sender records delivery state
- THEN it MUST show delivery as unconfirmed
- AND MUST NOT automatically resend in HTML or fallback format

### Requirement: Latest reads a saved issue without starting work
`/latest` MUST return the newest saved, non-demo digest issue containing
selected news for the paired radar. It MUST preserve the issue's story text
and original source links. It MUST NOT start collection or editorial inference.
Empty diagnostic runs and fictional demos remain accessible through History.

#### Scenario: A saved issue contains selected news
- GIVEN a non-demo digest issue with selected material is saved for the paired radar
- WHEN the user requests `/latest`
- THEN the newest such issue MUST be returned with its original source links
- AND no collection or inference job MUST be started

#### Scenario: No saved issue contains selected news
- GIVEN the paired radar has no saved non-demo issue containing selected news
- WHEN the user requests `/latest`
- THEN the bot MUST explain that no saved news issue is available
- AND MUST NOT create a report or start collection

### Requirement: Report collection and analysis limits honestly
Every user-visible quantity MUST map to a canonical counter definition with a
stable name, unit, scope, time window, source of truth, and persistence rule.
The same quantity MUST use the same label and definition in preflight,
progress, terminal reports, `/status`, `/sources`, and History. Article
materials, story units, source fragments, channels, catalogue records, network
requests, cache reuse, model attempts, and deferred work MUST remain distinct.
An attempt count MUST identify its durable job and MUST NOT be labelled as an
article count. Counts MUST derive from the frozen job snapshot or persisted
job ledger, not from UI-local increments.

#### Scenario: Four attempts are shown for a job
- GIVEN the durable analysis ledger records four charged model attempts for
  the issue
- WHEN any Telegram surface displays that value
- THEN it MUST say `model attempts for this issue: 4` (localized wording is
  allowed)
- AND it MUST separately report the material/article and analysis-unit
  quantities if those are shown

#### Scenario: A displayed integer has not been traced
- GIVEN an integer such as the reported `102` has no verified producer, unit,
  scope, and persistence definition
- WHEN the counter glossary is implemented
- THEN the value MUST be omitted or shown as unavailable until traced
- AND the specification, UI, and documentation MUST NOT guess what `102`
  means

#### Scenario: Coverage counters reconcile
- GIVEN a frozen collection job has outcomes for every requested channel
- WHEN the coverage block is rendered
- THEN channel outcomes MUST partition into disjoint named states whose sum
  equals the requested channel count
- AND fetched-from-cache, fetched-over-network, checked-with-no-relevant-item,
  failed, deferred, and not-yet-checked MUST not be double-counted
- AND selected materials, analysis units, source fragments, and attempts MUST
  be reported as separate quantities

#### Scenario: A run reuses cache
- GIVEN all usable responses are fresh in cache
- WHEN collection runs
- THEN zero new network requests MUST NOT be described as zero articles or
  zero sources checked

#### Scenario: Zero new requests use a fresh cache
- GIVEN all usable responses are served from fresh cache
- WHEN coverage is rendered
- THEN zero network requests MUST coexist with the actual cached-channel and
  selected-material counts
- AND MUST NOT be described as zero sources checked or zero articles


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

#### Scenario: Settings or diagnostic route is used
- GIVEN the user invokes `/settings`, `/sources`, `/doctor`, or `/demo`
- WHEN the bot responds
- THEN it MUST perform only that route's documented action
- AND MUST NOT create a daily or weekly collection job
