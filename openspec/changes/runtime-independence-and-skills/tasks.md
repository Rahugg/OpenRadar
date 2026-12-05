# Tasks

- [ ] Audit runtime imports, subprocess call sites, launchers, dependency lock and install docs for coding-agent/skill dependencies; document allowed subprocess purposes.
- [ ] Exercise documented offline/runtime paths in an environment with agent binaries, agent configuration and `skills/` absent; verify no lookup/invocation occurs.
- [ ] Add an offline regression check that rejects runtime imports/invocation of known agent products and skill directories without forbidding documented model/transport helpers.
- [ ] Inventory all nine skills and document their input/tool/output/evidence/validation contracts, limits, and forbidden secret/private-data access.
- [ ] Make every skill treat fetched pages, model output and agent output as untrusted; forbid command execution, installs, secret requests, credential access and direct approval changes.
- [ ] Require source/preset edits from skills or agents to be disabled proposals; validate exact source-plan receipts, policy, schema, preserved seed IDs and user overrides before review.
- [ ] Add synthetic canary and adversarial-content checks proving no credential value reaches skill inputs, model context, logs, reports, exports or generated diffs, and no embedded instruction triggers an action.
- [ ] Document optional agent-assisted development (including isolated parallel worktrees), reviewer responsibility and the rule that runtime users need no agent product.
