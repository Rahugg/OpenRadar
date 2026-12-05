# Current Telegram contract

Based on `docs/telegram.md`; re-check implementation before changing these
requirements.

## Requirements

### Requirement: Telegram exposes digest and diagnostic actions
The bot MUST expose daily and weekly issue requests, saved-issue access,
settings, source status, and an operational status command.

#### Scenario: Inspect configured versus working coverage
- GIVEN the user sends `/status`
- WHEN the bot replies
- THEN catalogue records, qualified working channels, and collected articles
  MUST be presented as distinct quantities

### Requirement: A period request is one durable job
Duplicate button taps MUST NOT start duplicate jobs for the same active request.
Progress MUST communicate the current stage and terminal outcome.

#### Scenario: Repeat a request while it is running
- GIVEN a digest job is active
- WHEN the user taps the same period action again
- THEN the bot MUST keep the existing job
- AND MUST explain that another job did not start

### Requirement: Report collection and analysis limits honestly
The bot MUST distinguish new network requests from data served from cache and
MUST distinguish analysis attempts from article counts. Partial source or
editorial coverage MUST be labelled as partial.

#### Scenario: A run reuses cache
- GIVEN all usable responses are fresh in cache
- WHEN collection runs
- THEN zero new network requests MUST NOT be described as zero articles or
  zero sources checked
