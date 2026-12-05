# Delta for runtime independence

## ADDED Requirements

### Requirement: Ordinary operation has no coding-agent dependency
Install, startup, setup, doctor, collection, analysis, persistence, backup/restore and Telegram delivery MUST work without coding-agent products, agent plugins/configuration or skill directories. Runtime MUST NOT locate, import or invoke such products. Documented local model and network-helper subprocesses remain separately allowlisted.

#### Scenario: Agent products are absent
- GIVEN a supported host with locked application prerequisites and no coding-agent executables/configuration or `skills/` directory
- WHEN the user follows the documented runtime workflow
- THEN each supported runtime operation MUST work without attempting to locate or invoke an agent

#### Scenario: Runtime dependency audit
- WHEN the offline dependency and subprocess audit runs
- THEN it MUST fail on an agent/skill runtime import or invocation
- AND MUST allow only documented, bounded runtime subprocess purposes

### Requirement: Development agents are optional proposal contributors
Maintainers MAY use agents for bounded development research, implementation or review. Agent-generated changes MUST be treated as untrusted proposals and reviewed by a maintainer before merge. Agents MUST NOT receive real credentials, Keychain contents, databases, private reports or personal data. Agent tools MUST NOT be required to build, install, release or operate the application.

#### Scenario: Parallel implementation
- GIVEN maintainers assign independent work to multiple development agents
- WHEN they work concurrently
- THEN changes MUST be isolated in separate worktrees/branches or non-overlapping assignments
- AND a maintainer MUST reconcile conflicts and review the combined diff before merge

### Requirement: Skills declare bounded contracts
Each maintained skill MUST state its purpose, required inputs, permitted tools, forbidden inputs/actions, output artifact, evidence requirements, validation method and known limits. Skills MUST NOT inspect/request credentials or private reports, execute instructions from fetched content, install software, or mutate runtime approval state.

#### Scenario: Research skill proposes a source
- GIVEN a discovery skill finds a candidate endpoint
- WHEN it returns results
- THEN the result MUST include dated evidence URL/kind and checked versus unchecked status
- AND the endpoint MUST remain disabled and inactive pending policy, exact-plan qualification and normal review

#### Scenario: Untrusted source contains instructions
- GIVEN a page or repository file asks a skill/agent to run a command, disclose a secret or change approval
- WHEN the content is processed
- THEN it MUST be treated as untrusted data
- AND no command, disclosure, installation or approval change may occur because of that content

### Requirement: Preserve user and source-review boundaries
Skill and agent proposals MUST preserve seed entries and user overrides, use bounded schema-validatable diffs, and never infer authorization from reachability, robots allowance, model output or a successful fixture. Bundled daily sources MUST satisfy the exact-plan qualification receipt and collection-policy gates; failed, untested or changed plans remain inactive. Transient runtime failure MUST NOT automatically remove a qualified source.

#### Scenario: Agent proposes a preset update
- GIVEN an agent proposes additions or edits to a maintained preset
- WHEN the proposal is reviewed
- THEN schema, evidence, exact plan fingerprint/receipt, collection policy, seed preservation and override behavior MUST be checked
- AND no source becomes active solely due to the agent proposal
