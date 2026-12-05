# Delta for setup and deployment

## ADDED Requirements

### Requirement: Provide resumable native first run
On a supported native host, `./run` MUST check prerequisites, use locked dependencies, explain the private data location, and guide a user through local Ollama or no-AI selection, private Telegram pairing and reviewed-source status without an IDE or coding agent. First run MUST be resumable and MUST NOT select a paid service. In non-TTY mode it MUST accept documented explicit choices or fail with actionable commands; it MUST NOT prompt or silently enable cloud.

#### Scenario: Fresh interactive native install
- GIVEN a supported clean host with documented prerequisites
- WHEN the user runs `./run`
- THEN the launcher MUST check `uv`, sync the lock and start setup in documented order
- AND MUST offer local Ollama or no-AI before Telegram pairing
- AND MUST collect a bot token without echoing it or placing it in argv
- AND MUST verify pairing in the user's private chat before polling
- AND MUST report the actual reviewed source coverage before governed collection

#### Scenario: Setup is interrupted or a model download is declined
- GIVEN the user cancels, Ollama is unavailable, a model download is declined/fails, or Telegram pairing fails
- WHEN setup exits
- THEN safe completed state MUST be resumable
- AND no paid fallback, partial credential or unconfirmed chat authorization may be created
- AND the user MUST have a documented retry or `--no-ai` path

#### Scenario: Non-interactive first run
- GIVEN stdin is not a TTY and required setup choices/pairing are missing
- WHEN the user invokes `./run`
- THEN it MUST fail clearly with supported explicit options/commands
- AND MUST NOT prompt, select cloud, download a model without consent or start unauthorized polling

### Requirement: Keep local, extractive and cloud choices explicit
No-AI/extractive mode MUST be usable and MUST disclose that full AI synthesis/translation was not performed. Local model download requires confirmation and a verified no-cloud route; it MUST NOT mutate global Ollama configuration. Cloud use MUST be separately activated from credential connection. Before first cloud request, the app MUST disclose provider and HTTPS destination, data categories transmitted and possible charges and obtain explicit consent. Cloud requests MUST be bounded; estimated costs are not billing caps. Local failure MUST NOT trigger cloud fallback.

#### Scenario: User selects extractive mode
- GIVEN the user declines local model setup
- WHEN an issue is prepared or delivered
- THEN supported source excerpts/extractive text MAY be returned
- AND output MUST state that full AI synthesis/translation was not performed

#### Scenario: Credential exists but cloud consent is absent
- GIVEN a BYOK credential is connected but provider activation/consent is absent
- WHEN analysis is requested
- THEN no cloud request may be sent

### Requirement: Complete and verify native release before Docker claims
Native Git and release-archive installation, setup, issue preparation, private Telegram flow, update/recovery and backup/restore MUST pass their documented verification gate before Docker is implemented or claimed supported. Support claims MUST name verified OS/architecture and distinguish native, emulated, build-only and runtime-tested evidence.

#### Scenario: Native platform is untested
- GIVEN a platform/architecture has no recorded successful native runtime evidence
- WHEN installation documentation or release metadata is produced
- THEN that target MUST be labeled unverified and MUST NOT be advertised as supported

### Requirement: Provide Docker as a separately verified deployment target
Docker is an optional user deployment path and mandatory final-release deliverable. It MUST use the same application source, configuration schema and locked dependencies as native. It MUST run non-root with least privilege, no privileged mode or Docker socket, explicit bounded writable paths and persistent user state. SQLite, approvals, budgets, cooldowns, cache, reports and pairing MUST survive recreation/upgrade without duplicate pollers. Credentials MUST be separate from ordinary configuration and backups. Build context, every image layer and release artifact MUST exclude credentials, `.env`, databases, private configuration, reports and model weights. Container secret/environment exposure to host administrators and the lack of assumed Keychain access MUST be documented. ARM64/AMD64 build and runtime evidence and image/dependency scan results MUST be reported separately. No image publication is authorized by this requirement.

#### Scenario: Container is recreated
- GIVEN a paired bot and saved issues in the persistent data volume
- WHEN the service is recreated or upgraded
- THEN database, approvals, budgets, cooldowns, pairing and issue history MUST remain available
- AND only one poller for that installation/token may run

#### Scenario: Build and backup contain synthetic canaries
- GIVEN synthetic secret, private report, database and model-weight canaries exist outside the allowed build context
- WHEN image stages/layers and backup/export artifacts are inspected
- THEN none of those canaries may be present
- AND runtime credentials MUST remain outside ordinary backups

#### Scenario: Docker capability is not verified
- GIVEN a Docker platform, model route or bot/persistence behavior lacks recorded successful runtime evidence
- WHEN support documentation is updated
- THEN it MUST be marked unverified/experimental and MUST NOT inherit native verification claims
