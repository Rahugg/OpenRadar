# Tasks

- [x] Audit runtime imports, subprocess call sites, launchers, dependency lock and install docs for coding-agent/skill dependencies; document allowed subprocess purposes.
- [x] Exercise representative offline/runtime paths with no `skills/` directory, fake agent executables and hostile synthetic text stand-ins under config-shaped paths; guard executable lookups and verify no invocation occurs. The stand-ins are adversarial test inputs, not installed agent configuration.
- [x] Add an offline regression check that rejects runtime imports/invocation of known agent products and skill directories without forbidding documented model/transport helpers.
- [x] Inventory all nine skills and verify their shared input/tool/output/evidence/validation contract, limits, and forbidden secret/private-data access; regression-check each skill's local shared-contract link.
- [x] Make every skill inherit the shared untrusted-content contract for fetched pages, model output and agent output; forbid command execution, installs, secret requests, credential access and direct approval changes.
- [x] Require source/preset edits from skills or agents to be disabled proposals; validate exact source-plan receipts, policy, schema, preserved seed IDs and user overrides before review.
- [x] Add synthetic canary and adversarial-content checks proving no credential value reaches skill inputs, model context, logs, reports, exports or generated diffs, and no embedded instruction triggers an action. Offline CLI output, parseable report JSON, declarative preset export (including its channels file), and database/backup/restore artifacts are checked; hostile config-shaped text does not appear in those sinks or activate collection approvals. A deterministic mock skill/model boundary additionally captures all six sinks and ignores hostile tool-like output.
- [x] Document optional agent-assisted development (including isolated parallel worktrees), reviewer responsibility and the rule that runtime users need no agent product.

## Verification

- `tests.test_runtime_independence`,
  `tests.test_runtime_agent_independence`, and
  `tests.test_inference_credentials_delivery`: 19 passed.
- The runtime independence check ran doctor, offline fixture collection,
  backup, and restore with a temporary home and `PATH` containing only Python;
  the runtime copy had no `skills/` or `.agents/` directory.
- Synthetic provider credential canary was absent from model payloads,
  generated report, stdout/stderr, SQLite rows, backup, and exported preset.
- Strict OpenSpec validation and `git diff --check` passed.
- Task 7 coverage: the adversarial canary case is in the offline evaluation
  corpus and is checked by `tests.test_runtime_independence`. The harness
  captures mock skill input, mock model context, logs, reports, declarative
  exports and generated diffs; it proves the synthetic secret is absent and
  command/approval callbacks remain unused when both source text and mocked
  model output contain hostile instructions. This is an offline contract test
  only. It does not prove behavior of an external model or agent product.
