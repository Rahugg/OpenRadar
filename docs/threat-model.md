# Threat model and verification limits

This is a product threat model, not an independent security audit or release
certification. The application includes a restricted HTTPS collector, local
SQLite storage, optional inference providers, private Telegram delivery, and
an optional Docker/Compose path. The checks cited here use offline fixtures
unless they explicitly say otherwise. Passing them does not prove current
source availability, live provider behavior, or zero vulnerabilities.

## Assets and boundaries

Assets: provider keys and Telegram tokens; private reports, presets, pairing
state and source history; request budgets and approval state; model inputs;
host files and network access; build artifacts and release integrity.

Boundaries: public source to collector; preset and publication data to parser;
local app to Keychain, files and SQLite; app to cloud inference or Telegram;
container to persistent volume and host; pull request to CI and release.
Source text, presets, model output, dependencies, and pull requests are
untrusted. A compromised host account or upstream provider is outside the
application's protection boundary.

## Threats, controls, and limits

| Threat | Implemented controls | Evidence and remaining risk |
|---|---|---|
| SSRF, DNS rebinding, or credential forwarding | Public HTTPS requests use exact reviewed endpoints, reject unsafe schemes/headers and nonpublic DNS answers, dial the checked numeric IP while retaining TLS hostname verification, and do not follow redirects or use ambient proxies. | Offline mocked transport tests cover address families, headers, redirects, TLS ordering and proxy variables. Live network reachability and all resolver/platform behaviors are not proven. See `src/radar/net.py` and `tests/test_transport.py`. |
| Malicious or oversized feed content | XML DTD/entities are rejected; raw bytes, tree depth and node count are bounded; unsupported encodings and MIME are rejected; malformed feeds are quarantined and their cached body/validators cleared. | Synthetic parser/transport/cache regressions; no claim for unrelated parser implementations or every compressed/malformed format. See `src/radar/core.py`, `src/radar/collect.py`, and `tests/test_core.py`. |
| Source over-polling or retry storms | Persistent atomic request reservations, service pacing, Retry-After cooldowns, locks and budgets are enforced across process restarts. Source plans require exact review and approval. | Fake-clock and multi-process tests cover selected windows and restart paths. Other filesystems, independent installations, live-source qualification and aggregate traffic are not covered. See `src/radar/governor.py` and `tests/test_source_strategy.py`. |
| Credential theft or leakage | Repository `.env` is not auto-loaded; credentials use explicit environment/file inputs, hidden session input, or macOS Keychain when available. Secret files reject unsafe ownership, permissions, links and sizes. Child environments are curated; errors, exports, SQLite backups and diagnostics are tested with synthetic canaries. | Mocked Keychain and failure paths only; native Keychain behavior and a complete end-to-end secret lifecycle remain unverified. No encryption-at-rest or secure-erasure guarantee is made. See `src/radar/credentials.py` and `docs/credential-management.md`. |
| Prompt injection or model actions | Source text is passed as untrusted data. The summarizer has no shell/tool dispatch interface; outputs are validated, grounded and fall back to extractive reporting on failure. | Adversarial fixtures cover selected source/model payloads. They do not prove every skill, model, file, network or credential boundary. See `src/radar/inference.py` and `tests/test_inference_credentials_delivery.py`. |
| Unexpected cloud transfer or charges | Cloud providers require explicit activation and privacy/cost acceptance. The CLI identifies provider, endpoint, data categories and possible charges; local failures do not switch to cloud. Request and estimated-spend limits are local estimates, not a billing cap. | Mocked consent, budget and fallback tests; external provider billing and behavior remain outside local verification. See `src/radar/cli.py` and `src/radar/inference.py`. |
| Telegram misuse or token exposure | Pairing is private and one-time; bot requests require the configured chat/user allowlist. Tokens are kept outside SQLite and redacted from output, logs and backups. No shell execution is exposed to bot commands. | Offline synthetic-token tests. A real Telegram token, delivery, pairing, service restart and provider-side revocation have not been verified. See `src/radar/bot_setup.py`, `src/radar/delivery.py`, and `tests/test_telegram_bot.py`. |
| Data loss or unauthorized local access | Private data directories, restrictive file modes, SQLite transactions, explicit backup/restore, and restore destination checks protect selected paths. | Unit/regression checks cover permissions, injected failures and restore. Storage encryption, ancestor/race hardening, host compromise and secure deletion remain out of scope. See `src/radar/app.py` and `tests/test_inference_credentials_delivery.py`. |
| Malicious build input or vulnerable dependencies | CI uses read-only repository permissions, pinned actions, locked dependencies, unit/regression checks, offline CLI smoke, runtime/report validation and dependency audit. The separate first-run/deployment proposal adds Docker build and image-scan gates. | Checks cover the submitted revision and runner architecture only. Unknown CVEs, compromised registries, other platforms, and maintainer mistakes remain risks. See `.github/workflows/ci.yml`, `openspec/changes/first-run-and-deployment/tasks.md`, and `docs/docker.md`. |
| Container compromise or lost persistent state | Compose runs as non-root with a read-only root, dropped capabilities, resource bounds, no public ports, and a persistent data volume. The bot is opt-in and restart-limited. | Automated build/smoke and image checks exist. Real bot recreation, volume upgrade/recovery, native/container exclusion, and local-model host routing require separate verification. Docker does not replace application SSRF or approval controls. |

## Verification status

The CI workflow runs unit/regression tests, a fixture-only end-to-end CLI
smoke, runtime validation, synthetic report evaluation, and a locked dependency
audit. Docker and release-archive checks are additional workflow gates. These
are development checks, not a security audit or proof of live external service
behavior. See the active OpenSpec task files under `openspec/changes/` for
per-check evidence and unfinished acceptance gates.

Known external gaps include live Telegram pairing/delivery/restart, some
current source qualification results, native Keychain behavior, full platform
certification, and independent human editorial review. Do not describe those
as passed. Do not claim zero vulnerabilities, encrypted storage, permanent
availability, complete source coverage, or bounded traffic across independent
installations.

## Incident response

If a credential may have leaked, revoke or rotate it with its provider first.
Then remove local copies and inspect logs, exports and backups. `disconnect`
clears local memory and attempts Keychain removal; it cannot revoke a remote
credential. Uninstall does not remove user data. Filesystem deletion does not
guarantee secure erasure.
