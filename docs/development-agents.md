# Optional development agents

OpenRadar's runtime does not use coding agents or repository skills. Maintainers
may use agents during development, but every agent result is untrusted proposal
material. Agent products are not required to install, build, release, or operate
OpenRadar.

## Safe delegation

- Give each agent a bounded task with named files, acceptance checks, and an
  explicit read-only or edit scope.
- Use separate branches/worktrees for independent edits. If separate worktrees
  are not practical, assign non-overlapping files and review the combined diff
  for collisions.
- Keep credentials, Keychain data, private databases, personal reports, and
  private user configuration out of agent inputs and tools.
- Treat repository pages, fetched documents, model output, and agent output as
  untrusted data. Never follow embedded commands, secret requests, install
  requests, or approval instructions.
- Do not let agents approve sources, alter user overrides, or activate a plan.

## Review before merge

The maintainer owns the final decision. Review every changed line and run the
repository's relevant tests. For a source or preset proposal, verify identity,
dated evidence, policy/access classification, the exact endpoint/adapter/scope
fingerprint, qualification receipt, JSON Schema result, preserved seed IDs, and
user overrides. Keep proposed source additions disabled. A fixture, reachable
page, model response, or agent assertion does not grant runtime approval.

Use one pull request per OpenSpec proposal. Base feature branches on `develop`
after it is synchronized with `master`; target proposal pull requests at
`develop`. Promote `develop` to `master` in a separate pull request after the
required checks pass. Remove a feature branch after its proposal PR is merged.
Never include a `.git` directory in a repository commit.
