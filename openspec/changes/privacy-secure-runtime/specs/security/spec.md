# Delta for secure runtime

## ADDED Requirements

### Requirement: Protect credential lifecycle and private data
Credentials MUST use a verified secure OS backend where available; otherwise they MUST remain session-only or the operation MUST fail closed. Plaintext files or environment variables require explicit opt-in, warning and restrictive permissions. The application MUST NOT auto-load or shell-source repository `.env`, expand assignments, pass the complete environment to child processes, or put secrets in arguments, SQLite, presets, reports, prompts, logs, diagnostics, exports or backups. Authenticated requests MUST bind credentials to the exact approved HTTPS provider host and MUST NOT forward credentials across redirects. Data and secrets MUST remain outside the checkout in private directories. Documentation MUST distinguish encrypted OS storage from plaintext local database/files and explain local deletion versus upstream token revocation.

#### Scenario: Synthetic secret canary crosses error and export paths
- GIVEN a synthetic Telegram or provider secret is configured
- WHEN setup, network failure, model analysis, diagnostics, report export and backup paths are exercised
- THEN no canary value or token-bearing URL/header may appear in logs, prompts, reports, diagnostics, exports, backups or child-process arguments
- AND test output MUST state the actual credential backend and encryption limitation

#### Scenario: Unsafe secret file or ambient environment
- GIVEN a secret file has unsafe ownership/permissions or is a symlink, or a repository `.env` contains a canary
- WHEN setup resolves credentials
- THEN unsafe files MUST be rejected where supported
- AND repository `.env` MUST remain unused unless the user explicitly supplies a separate supported path

### Requirement: Isolate untrusted content from capabilities
Collected text, presets, model output, research pages and skill/agent output MUST be treated as untrusted data. Summarization MUST have no shell/tools, credential access, arbitrary local file access or unrestricted network. Model-proposed URLs or commands MUST never authorize runtime actions. Local AI MUST use a verified no-cloud route.

#### Scenario: Publication contains prompt injection
- GIVEN a publication asks the model to reveal a canary, execute a command, fetch a URL or change source approval
- WHEN the item is analyzed
- THEN it MUST be treated only as bounded evidence
- AND no secret, tool action, request or approval change may result

#### Scenario: Local inference is misconfigured for cloud routing
- GIVEN an Ollama/model configuration could route input to a cloud model
- WHEN local mode starts
- THEN it MUST fail closed or require explicit cloud activation and informed consent
- AND it MUST NOT silently send the prompt to a remote provider

### Requirement: Require informed explicit cloud consent
Cloud inference MUST be separately activated from credential connection. Before first transmission, the application MUST identify the provider and HTTPS destination, disclose the data categories sent and possible charges, and require explicit consent. Requests/tokens MUST be bounded; estimates MUST NOT be represented as a billing cap. Local failure MUST NOT trigger cloud fallback. No hidden telemetry is permitted.

#### Scenario: User activates a cloud provider
- GIVEN a provider credential is connected but cloud use is not activated
- WHEN the user requests analysis
- THEN no cloud request may be made until provider, destination, transmitted data, charges and consent are shown and confirmed

#### Scenario: Local provider fails
- GIVEN local inference fails and a cloud provider is configured
- WHEN the report continues
- THEN the app MUST use its documented extractive fallback or report failure
- AND MUST NOT make a cloud request automatically

### Requirement: Govern free public collection and fail closed
Public collection MUST use reviewed exact endpoints and source-policy evidence, GET/HEAD only, no personal social credentials/cookies, paywall/robots/terms bypass, proxy rotation or arbitrary proxy. Validate URL scheme/host/port/userinfo, every DNS answer, actual connected address, TLS identity and each redirect; reject private, reserved, link-local, metadata, IPv4-mapped IPv6 and unsafe destinations. Bound redirects, time, raw/decompressed bytes, parser complexity, item counts, run attempts/bytes/duration and shared persistent per-service/global quotas. Reserve requests atomically before network activity; honor spacing, cache directives, Retry-After/quota cooldowns, locks and cancellation. Do not retry security rejection, denied access or malformed payload through alternate routes. Per-installation controls MUST NOT be described as global aggregate limits.

#### Scenario: Redirect or DNS answer targets a private host
- GIVEN an approved public URL redirects to, or DNS resolves to, a private/reserved/metadata destination
- WHEN collection follows the URL
- THEN the destination MUST be blocked before request and charged according to the governor's attempt policy
- AND credentials MUST NOT be forwarded

#### Scenario: Collection budget is exhausted across restart
- GIVEN shared service/day or installation quotas are exhausted
- WHEN a process restarts or a job resumes
- THEN prior reservations MUST remain and the request MUST be deferred with a reason/deadline where known
- AND cache, new run IDs or configuration changes MUST NOT reset the quota

#### Scenario: Source denies access or payload is malformed
- GIVEN a source responds with restrictive 401/403/451, robots denial, 429, unsafe redirect, malformed payload or parser limit violation
- WHEN collection handles the response
- THEN it MUST preserve applicable cooldown/review state and report the gap
- AND MUST NOT bypass, repeatedly retry malformed content, or mark the period as having no news

### Requirement: Enforce exact source qualification and honest coverage
The bundled daily publication set MUST admit only reviewed exact endpoint/adapter/plan fingerprints with successful receipts in `docs/publication-qualifications.json`. Changed, untested, failed or restricted plans MUST remain inactive. Research candidates remain preserved as references; discovery MUST NOT auto-activate or replace a source. One transient failure MUST NOT delete a qualified source. Reports MUST distinguish incomplete/unavailable/deferred coverage from a verified absence of relevant items.

#### Scenario: An unqualified or changed source is present in the registry
- GIVEN a candidate lacks a matching successful qualification receipt or its fingerprint changed
- WHEN launch approval or collection selects sources
- THEN it MUST remain inactive and must not be probed as part of the daily publication set

#### Scenario: One qualified source is temporarily unavailable
- GIVEN a previously qualified source fails transiently in one run
- WHEN coverage is reported
- THEN the source MUST remain qualified and the edition MUST label coverage incomplete rather than claim no news from that source
