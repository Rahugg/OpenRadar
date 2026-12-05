# Delta for Telegram counters

## MODIFIED Requirements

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

#### Scenario: Zero new requests use a fresh cache
- GIVEN all usable responses are served from fresh cache
- WHEN coverage is rendered
- THEN zero network requests MUST coexist with the actual cached-channel and
  selected-material counts
- AND MUST NOT be described as zero sources checked or zero articles
