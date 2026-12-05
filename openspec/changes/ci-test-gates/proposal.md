# CI test gates

## Why

The `develop` and `master` branches have no GitHub Actions workflow. Add a
shared gate before implementing the product backlog so each proposal can be
checked against the locked environment and the documented offline CLI flow.

## What changes

- Run unit and regression tests, fixture-only CLI smoke, runtime validation,
  synthetic report evaluation, and the locked dependency audit on pushes to
  and pull requests targeting `develop` or `master`.
- Isolate fixture data in a temporary directory. Keep live collection, Telegram,
  deployment, and paid services out of the workflow.
- Document the same local checks and the branch sequence in
  [CONTRIBUTING.md](../../../CONTRIBUTING.md). Application behavior and product
  proposal tasks stay unchanged.
