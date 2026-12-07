# Tasks

- [x] Audit runtime imports, subprocess call sites, launchers, dependency lock and install docs for coding-agent/skill dependencies; document allowed subprocess purposes.
- [x] Exercise representative offline/runtime paths in an environment with agent binaries, agent configuration and `skills/` absent; guard agent executable lookups and verify no invocation occurs.
- [x] Add an offline regression check that rejects runtime imports/invocation of known agent products and skill directories without forbidding documented model/transport helpers.
- [x] Inventory all nine skills and verify their shared input/tool/output/evidence/validation contract, limits, and forbidden secret/private-data access; regression-check each skill's local shared-contract link.
- [x] Make every skill inherit the shared untrusted-content contract for fetched pages, model output and agent output; forbid command execution, installs, secret requests, credential access and direct approval changes.
- [x] Require source/preset edits from skills or agents to be disabled proposals; validate exact source-plan receipts, policy, schema, preserved seed IDs and user overrides before review.
- [ ] Add synthetic canary and adversarial-content checks proving no credential value reaches skill inputs, model context, logs, reports, exports or generated diffs, and no embedded instruction triggers an action. Offline CLI output, a generated report file, declarative preset export, and persisted database/backup/restore artifacts are checked; skill/model context and generated-diff sinks remain unverified.
- [x] Document optional agent-assisted development (including isolated parallel worktrees), reviewer responsibility and the rule that runtime users need no agent product.

Remaining: This repository has no skill execution harness. The offline runtime test keeps synthetic private and hostile agent-configuration content out of CLI output, a generated report file, declarative preset exports, and persisted database/backup/restore artifacts, and confirms no agent lookup or invocation. It cannot establish behavior of third-party skill/model contexts, runtime logs, or generated-diff sinks.
