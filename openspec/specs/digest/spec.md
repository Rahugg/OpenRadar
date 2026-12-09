# Digest requirements

## Purpose

Define durable collection, editorial, and delivery status for saved issues.

## Requirements

### Requirement: Prepare a source-linked period digest
Each saved issue MUST expose three independent terminal dimensions:
`collection_status` (`complete`, `partial`, `not_run`), `editorial_status`
(`complete`, `partial`, `failed`, `not_run`), and `delivery_status`
(`confirmed`, `unknown`, `failed`, `not_attempted`). These values describe,
respectively, the frozen requested collection-channel set, all selected
material units in the frozen corpus, and the outbox handoff to the paired
Telegram chat. One dimension MUST NOT be inferred from another.

`editorial_status=complete` means every selected material unit was either
validated and represented in a checked story or explicitly excluded by the
frozen editorial-selection policy with a recorded reason. It says nothing
about uncollected world events. `collection_status=complete` means every
requested channel reached a terminal checked outcome in this collection job;
cache reuse is a checked outcome. Any failed, deferred, or unchecked requested
channel makes collection partial. No status may imply exhaustive Internet or
world-event coverage.

If the 60-minute deadline or existing attempt budget prevents completion, the
system MUST save checked work when the existing SQLite-only finalizer allows,
mark editorial status partial, and retain stable material identity, exact
source-text ranges, source URL, and reason for every unchecked/rejected unit.
These states MUST be frozen with the issue and survive resume/restart.

#### Scenario: Editorial work is complete but collection is partial
- GIVEN every material selected from the frozen corpus passed editorial
  validation
- AND one approved channel failed or was deferred
- WHEN the issue is saved
- THEN `editorial_status` MUST be `complete`
- AND `collection_status` MUST be `partial`
- AND the reader-facing label MUST say editorially complete for available
  material with partial source coverage
- AND it MUST NOT claim full preset or world coverage

#### Scenario: Selected material remains unchecked at the deadline
- GIVEN the job reaches its deadline with a selected material unit unchecked
- WHEN the durable finalizer saves validated sections
- THEN `editorial_status` MUST be `partial`
- AND the omission MUST carry material identity, source link, text range, and
  terminal reason when known
- AND the checked sections MUST remain available

#### Scenario: Every requested channel is checked and no story is found
- GIVEN all requested channels were fetched or validly reused from cache
- AND no relevant dated publication exists in the selected window
- WHEN the issue is saved
- THEN `collection_status` MUST be `complete`
- AND the empty editorial result MUST be distinct from failed analysis

#### Scenario: Delivery outcome is ambiguous
- GIVEN Telegram may have accepted a message but the sender cannot confirm it
- WHEN delivery state is saved
- THEN `delivery_status` MUST be `unknown`
- AND the outbox MUST NOT automatically resend the issue
- AND collection/editorial status MUST remain unchanged
