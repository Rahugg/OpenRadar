# Tasks

- [ ] Trace each secret source (Keychain, hidden prompt/session, explicit 0600 file, explicit env) through resolution, exact-host use, child processes, redaction, deletion, rotation and revocation guidance; reject unsafe file permissions/symlinks where feasible.
- [ ] Verify repository `.env` is never auto-loaded or shell-executed; no secret in argv, full child environment, SQLite, preset, report, prompt, logs, diagnostics, export or backup.
- [ ] Run a synthetic secret canary through setup, provider/Telegram failures, model input, logs, export and backup; assert no value or token-bearing URL/header escapes redaction.
- [ ] Audit private data directories and permissions; verify no default encryption claim, app-level DB credential storage, or backup of credentials; document uninstall retention and secure deletion limits.
- [ ] Verify hostile source/preset/model/skill content cannot invoke tools, shell, file access, install, network, credential disclosure or application actions; local inference cannot use cloud routes.
- [ ] Verify cloud first-use consent names provider/destination, data sent and possible charges; explicit activation and bounded use are required; local failure never selects cloud.
- [ ] Verify no hidden telemetry, social account credentials, cookies, paywall/robots bypass, proxy rotation or auth redirect forwarding.
- [ ] Verify SSRF controls for schemes, userinfo, ports, DNS answers/rebinding, IPv4/IPv6/mapped addresses, redirects, TLS identity and proxies using offline mocked transports.
- [ ] Verify parser/MIME/size/time/redirect limits; hostile XML, DTD/entities, decompression bombs, cancellation and malformed payload quarantine fail closed.
- [ ] Verify atomic persisted global/service budgets, redirect/retry/robots accounting, locks, spacing, cache, 304, Retry-After, quota reset and cooldown across restart/resume; tests must not use live networking.
- [ ] Verify source admission uses exact approved endpoints and qualification receipts; unknown, changed, untested, restricted or failed plans stay inactive, transient errors do not delete qualified sources, and coverage distinguishes incomplete from no-news.
- [ ] Record actual checks, residual risks and limitations; no claim of zero vulnerabilities or bounded aggregate traffic across independent installations.
