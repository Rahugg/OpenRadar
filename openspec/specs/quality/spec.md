## Purpose

Define the verification gates and evaluation evidence required for safe product changes.

## Requirements

### Requirement: Validate changes with offline CI

The workflow SHALL run the locked unit and regression suite, the documented
end-to-end CLI fixture smoke, runtime validation, synthetic report evaluation,
and locked dependency audit on pushes to and pull requests targeting `develop`
or `master`. All checks SHALL pass before merging a proposal.

#### Scenario: A change reaches a protected branch

- **WHEN** a push updates `develop` or `master` or a pull request targets either branch
- **THEN** GitHub Actions runs the test gates against the change

#### Scenario: The CLI smoke runs

- **WHEN** CI runs the end-to-end smoke
- **THEN** the CLI uses explicit fixtures and a fresh temporary data directory
- **AND** the run makes no public source or Telegram requests

### Requirement: Limit workflow access

The workflow SHALL use read-only permissions, avoid persisting checkout
credentials, and pin actions by full reviewed commit SHA.

#### Scenario: A pull request runs the test gates

- **WHEN** GitHub Actions runs the workflow for a pull request
- **THEN** the job is granted only read access to repository contents
- **AND** the job receives no repository secrets
