# Tasks

- [x] Audit runtime imports, subprocess call sites, launchers, dependency lock and install docs for coding-agent/skill dependencies; document allowed subprocess purposes.
- [x] Exercise documented offline/runtime paths in an environment with agent binaries, agent configuration and `skills/` absent; verify no lookup/invocation occurs.
- [x] Add an offline regression check that rejects runtime imports/invocation of known agent products and skill directories without forbidding documented model/transport helpers.
- [x] Inventory all nine skills and document their input/tool/output/evidence/validation contracts, limits, and forbidden secret/private-data access.
- [x] Make every skill treat fetched pages, model output and agent output as untrusted; forbid command execution, installs, secret requests, credential access and direct approval changes.
- [x] Require source/preset edits from skills or agents to be disabled proposals; validate exact source-plan receipts, policy, schema, preserved seed IDs and user overrides before review.
- [ ] Add synthetic canary and adversarial-content checks proving no credential value reaches skill inputs, model context, logs, reports, exports or generated diffs, and no embedded instruction triggers an action.
- [x] Document optional agent-assisted development (including isolated parallel worktrees), reviewer responsibility and the rule that runtime users need no agent product.

## Verification

- `tests.test_runtime_agent_independence` and
  `tests.test_inference_credentials_delivery`: 13 passed.
- The runtime independence check ran doctor, offline fixture collection,
  backup, and restore with a temporary home and `PATH` containing only Python;
  the runtime copy had no `skills/` or `.agents/` directory.
- Synthetic provider credential canary was absent from model payloads,
  generated report, stdout/stderr, SQLite rows, backup, and exported preset.
- Strict OpenSpec validation and `git diff --check` passed.
- Task 7 remains open: the adversarial canary case is in the offline evaluation
  corpus, but no isolated skill/agent execution harness exists to verify the
  canary against generated diffs or prove instruction refusal by an external
  model. No external agent/model session was run.
