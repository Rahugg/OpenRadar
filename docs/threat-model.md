# Threat model (design, not a completed audit)

Current review status: governed restricted native transport and runtime configuration/persistence now exist; offline regressions and remaining risks are in [review/SECURITY-REVIEW.md](review/SECURITY-REVIEW.md). The one authorized live attempt failed and proves no real TLS/parser/cache success. Historical checkpoints below retain earlier implementation status. No completed security audit or release certification is claimed.

Assets: user credentials, local reports/config, system files, model input, service quotas, release integrity. Boundaries: public source -> collector, preset -> validator, local app -> credential store, app -> provider/Telegram, PR -> CI/release. Assume external text and contributors may be malicious, OS account not compromised. Malware on host or compromised provider remains residual risk.

| Threat | Control | Verification | Residual risk |
|---|---|---|---|
| Credential theft | Keychain verified backend, no prompt/log/SQLite secrets, exact endpoint and separate clients | canary secret across failures/export/redirects, keychain test | OS compromise, provider compromise |
| SSRF/DNS rebinding | validated destination bound to connection, no private IP or arbitrary proxy, disable unsafe adapter | fake DNS/transport, redirects, IPv6 | transport bugs |
| Service overload | shared persistent budgets, pacing, cooldown, no mass probing, explicit access approval | fake clock, overlapping runs, 429 and restart | aggregate clients outside local control |
| Prompt injection | no model tools/secrets, evidence schema, untrusted source boundary | adversarial text fixture | misleading summaries |
| Malicious preset | declarative schema, bounded parsing, no secrets/scripts, import diff | oversized files, traversal, alias/tag rejection | intentionally low-quality sources |
| Supply chain | review lockfile, vulnerability scans, protected main, pinned CI | audit and secret scan actual results | unknown CVEs, compromised registries |
| Unexpected charges | explicit cloud activation, local quotas, no fallback | mock provider request count, zero calls in local mode | provider billing differs |
| Telegram abuse | user + chat allowlist, no shell, token redaction | unauthorized request tests | bot account compromise |
| Corrupt storage | transactions, migrations, backups, bounded retention | restore and cancellation tests | disk loss without backups |
| Untrusted PR | no secrets, least privilege, no privileged fork execution, manual review | workflow review | maintainer error |

Complete implementation threat model with exact controls and tests before release. Do not label design controls as implemented.

## Implementation checkpoint — 2026-12-01

The current runtime is offline-only: no HTTP client, model, credentials or Telegram integration exists. Implemented/tested controls include bounded byte-only XML with Expat version gate and DTD rejection, strict JSON duplicate-key rejection, escaped report text and validated output links, private owned regular database files, parameterized atomic SQLite writes, persisted lower-only request reservations/pacing/cooldowns, and nonblocking process locks. See `progress.md` for actual commands and limitations.

Governor primitives do not yet enforce a live transport. DNS binding, HTTP byte/time limits, robots, cache/retention, provider quotas/circuit breakers and cloud credential protections remain design requirements. Existing parent-directory ownership/permissions and direct symlink checks do not constitute complete ancestor/race hardening. No release or zero-vulnerability claim is supported.

## Container deployment amendment — design controls, not implemented

Additional boundaries: build context → builder/image registry; runtime container → persistent volumes/secrets; model client → host-native Ollama; optional Linux model container → model storage/accelerator. No Docker artifacts or verified container controls exist yet. Native must be completed/verified before container implementation and current official documentation research.

| Threat | Required control | Required verification |
|---|---|---|
| Image embeds private data or credentials | Reviewed .dockerignore and explicit copy/stage/layer boundaries; runtime secrets/env only, no Keychain assumption | Synthetic canary/context/image-history/layer scans, no DB/report/config/model weights in image |
| Container host compromise or resource exhaustion | Non-root, dropped capabilities, no privilege/socket mounts, read-only root where practical, explicit writes and CPU/memory limits | Inspect effective runtime restrictions and ownership; bounded resource tests |
| Ollama exposure or collector reaches host | Restricted reviewed host-model connectivity; dedicated model endpoint allowance; public collector still rejects private networks | Model connectivity/local-only routing plus SSRF/client-isolation regressions; no public listener workaround |
| Recreation resets quotas or loses user data | Persistent SQLite/config/report/state including installation identity, budget/cooldown/cache/locks | Restart/recreate/upgrade, concurrent runs, backup/restore and permission tests |
| Vulnerable or inconsistent platform image | Maintained version/digest pins, one source/lock, application/image scans, ARM64/AMD64 evidence | Record scan/remediation and actual build/runtime support matrix; no invented platform pass |

Host/daemon administrator access, compromised local accounts, upstream image vulnerabilities and differing filesystem/accelerator behavior remain residual risks requiring explicit review. Containerization does not replace any existing application control or authorize publication.
