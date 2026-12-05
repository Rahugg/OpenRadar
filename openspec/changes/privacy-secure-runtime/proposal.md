# Enforce privacy and collection security contracts

## Intent
Make privacy, credential isolation, untrusted-content handling and free-source collection controls testable release requirements.

## Scope
Credential acquisition/storage/redaction/rotation; local data, exports and backups; cloud/local model boundaries; Telegram delivery; source transport, SSRF, parser and request-governor controls.

## Approach
Turn the mandatory controls in `SECURITY.md`, `docs/threat-model.md` and `docs/collection-policy.md` into observable requirements and scenarios. Use synthetic canaries and offline fixtures; report plaintext storage and residual risks honestly. This is a target-state security contract, not a claim that a security audit has passed.
