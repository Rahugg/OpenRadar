# Delta for qualified free coverage

## ADDED Requirements

### Requirement: Maintain one explicit source-admission state machine
Every source reference and exact collection plan MUST have a traceable state
from this ordered state machine:

1. `catalog_record`: descriptive preset record only; no collection plan implied.
2. `candidate`: research lead or proposed endpoint; no runtime request.
3. `eligible`: exact endpoint, adapter, scope, free-access basis, publisher
   policy and required evidence are documented, but live substantive
   collection evidence is not yet sufficient.
4. `qualified`: exact endpoint/adapter/scope fingerprint has a dated successful
   check returning substantive, dated, relevant publication content under
   bounded policy-compliant access.
5. `approved`: a qualified exact plan has local approval and is not manually
   excluded or blocked by a policy/health gate.
6. `fetched` / `cache_satisfied` / `checked_quiet` / `deferred` /
   `unavailable`: per-run outcomes, not permanent admission states.

Transitions MUST be explicit and auditable. `candidate` MUST NOT skip to
`approved`; discovery, catalog membership, source identity evidence, or a
single transient failure MUST NOT itself grant or revoke qualification.
Qualification MUST bind exact endpoint, adapter, content scope and plan
fingerprint. A changed fingerprint returns the plan to `eligible` pending
requalification; qualification receipts MUST record date, sample metadata,
content threshold, access/policy evidence and fingerprint. Permanent
restriction/gone status requires review and MUST retain prior evidence.

#### Scenario: Candidate advances through review
- GIVEN a research candidate has an exact public plan
- WHEN documentary policy and access evidence are reviewed
- THEN it MAY become `eligible` but MUST remain inactive
- WHEN a bounded check returns substantive dated publication content for the
  exact fingerprint
- THEN it MAY become `qualified`
- AND only a local approval transition may make it `approved`

#### Scenario: Exact plan changes
- GIVEN a qualified or approved plan's endpoint, adapter, scope, or relevant
  plan configuration changes
- WHEN normal selection evaluates it
- THEN it MUST fail closed as unqualified until the changed exact plan is
  requalified and approved
- AND its earlier receipt MUST remain available as historical evidence

#### Scenario: One transient request fails
- GIVEN a qualified approved channel times out during a collection pass
- WHEN the run completes
- THEN that pass MUST report the channel unavailable with a machine-readable
  reason
- AND qualification and approval MUST remain intact unless independent review
  changes them

### Requirement: Apply the documented local launch-approval exception
Ordinary CLI, preset import, discovery, and newly added/custom plans MUST
require their normal explicit local approval after qualification. On `./run`
or the equivalent `start` path, the bundled AI Engineering preset MAY use the
documented owner-authorized group approval exception only for the current,
reviewed, qualified public publication plans whose exact fingerprints match
the installed qualification manifest. The action MUST NOT approve all catalog
records, merely eligible/unqualified plans, discovery candidates, GitHub
activity/release plans excluded by the current editorial contract, or
linked-article scopes. Explicit manual channel exclusions MUST remain
excluded. Re-running launch approval MUST be idempotent. The approval result
MUST report the denominator examined, eligible candidates, qualified exact
plans, newly approved plans, retained approvals, manual exclusions, policy or
health blocks, and unqualified/unapproved plans separately. Approval is not a
reachability claim.

#### Scenario: Bundled preset starts
- GIVEN the installed AI Engineering qualification manifest contains exact
  qualified publication plans
- AND some plans are manually excluded or policy/health blocked
- WHEN the owner-authorized `./run` launch path applies group approval
- THEN only matching qualified plans not excluded or blocked MAY become
  locally approved
- AND discovery, article scopes, custom radars, and unqualified plans MUST
  remain inactive
- AND the result MUST expose all counts and exclusions without implying every
  catalog record is an active channel

#### Scenario: New or custom plan is introduced
- GIVEN a new candidate or custom-radar plan has no matching approved receipt
- WHEN a service starts
- THEN it MUST NOT inherit the bundled launch exception
- AND it MUST require the applicable exact-plan review and approval flow

### Requirement: Respect free public access and collection policy
Collection MUST use only policy-permitted public access. No source login,
personal account, cookies, paywall bypass, paid search API, automatic paid
fallback, or unapproved linked-page crawl is allowed. Existing source access
policy, persistent request budgets, spacing, cache, response limits, retries,
cooldowns, and fail-closed behavior are authoritative. Qualification is
evidence of a bounded successful check, not permission to exceed policy,
proof of future uptime, full publisher-history coverage, or proof that linked
article bodies are available.

#### Scenario: Endpoint evidence is missing or changed
- GIVEN an endpoint, access basis, or adapter plan lacks current matching
  evidence
- WHEN ordinary collection selects channels
- THEN the plan MUST fail closed and its state/reason MUST be visible

#### Scenario: A checked channel has no matching dated material
- GIVEN a channel responds successfully but has no relevant dated item in the
  requested reporting window
- WHEN coverage is rendered
- THEN it MUST be `checked_quiet`, distinct from unavailable, unchecked,
  deferred, or no-free-channel
