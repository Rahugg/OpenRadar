# Offline CI gates

Use one `Test gates` job on Ubuntu 24.04 with the system Python 3.12, the
project minimum, and uv 0.12.7. The first GitHub Actions run failed when the
selected Python 3.14 could not open its compiled OpenSSL CA file. Set
`UV_PYTHON=/usr/bin/python3.12` so uv uses the interpreter built for Ubuntu’s
system trust store. The workflow installs the locked environment with
`uv sync --locked --no-install-project --no-dev`. The test commands import
from `src`, as documented in the README, and use `--no-sync` after setup. See the
[failed GitHub Actions run](https://github.com/Rahugg/OpenRadar/actions/runs/47545238863)
and the [runner image inventory](https://github.com/actions/runner-images/blob/ubuntu24/20261129.29/images/ubuntu/Ubuntu2404-Readme.md).

The CLI smoke uses the README's `run ai-engineering --fixtures` command.
It gives `RADAR_DATA_DIR` a fresh directory under the runner's temporary path.
The fixture command exercises the CLI without public source or Telegram
requests. The report evaluator uses its synthetic inputs. Runner setup may
download tooling, and the dependency audit may query an advisory service when
the lockfile has dependencies to audit.

Keep workflow permissions at `contents: read` and disable checkout credential
persistence and uv cache sharing. Use the standard `pull_request` event and
provide no repository secrets to the job. Pin both actions to full commit SHAs
and require uv archive checksum verification.

- [Checkout v6.1.0 release](https://github.com/actions/checkout/releases/tag/v6.1.0)
  and [pinned commit](https://github.com/actions/checkout/commit/d23441a48e516b6c34aea4fa41551a30e30af803).
- [Setup-uv v10.4.2 release](https://github.com/astral-sh/setup-uv/releases/tag/v10.4.2)
  and [pinned action inputs](https://github.com/astral-sh/setup-uv/blob/36300bab3f61b84e19f32b6bd26b7897f3c7e951/action.yml).
- [uv 0.12.7 release](https://github.com/astral-sh/uv/releases/tag/0.12.7)
  and [setup-uv update that bundled its checksums](https://github.com/astral-sh/setup-uv/pull/1031).

Feature branches start at `develop` and target `master` after local checks.
The GitHub check must pass before merge, then `master` is synced back into
`develop`.
