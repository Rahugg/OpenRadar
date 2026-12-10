# Tasks

- [ ] Trace each secret source (Keychain, hidden prompt/session, explicit 0600 file, explicit env) through resolution, exact-host use, child processes, redaction, deletion, rotation and revocation guidance; reject unsafe file permissions/symlinks where feasible.
  - [x] Resolution regression proves an explicitly supplied owner-only secret file or present opt-in environment value takes precedence over an older Keychain value; without an explicit source the Keychain remains the default (`tests.test_inference_credentials_delivery.Task3Tests.test_explicit_secret_file_and_environment_override_stored_keychain`). Documentation now states this precedence. This covers provider source selection only; full lifecycle, exact-host use, native Keychain, rotation, and revocation behavior remain open.
  - [x] `docs/credential-management.md` now matches the implemented CLI, Keychain/session, explicit env/file, Telegram pairing/reset, Keychain-removal, database-backup, and secure-deletion limits. Focused regressions cover `.env`/ambient environment default exclusion, owner-only files and symlink/FIFO rejection, provider-scoped Keychain lifecycle, deletion failure, secret redaction, and SQLite backup exclusion; the end-to-end lifecycle and exact-host audit remains open.
  - [x] Mocked Keychain adapter lifecycle stores under the provider-scoped service, resolves from a fresh session store, and deletes on disconnect (`tests/test_inference_credentials_delivery.py::Task3Tests.test_mock_keychain_credential_lifecycle_is_provider_scoped`). This tests the adapter contract only; native macOS Keychain behavior remains unverified.
  - [x] If mocked Keychain deletion raises with a synthetic credential in its error, disconnect clears session memory, reports removal as unconfirmed, and excludes both the credential and exception text (`tests.test_inference_credentials_delivery.Task3Tests.test_keychain_delete_failure_does_not_claim_credential_was_cleared`). Native Keychain failure behavior remains unverified.
- [ ] Verify repository `.env` is never auto-loaded or shell-executed; no secret in argv, full child environment, SQLite, preset, report, prompt, logs, diagnostics, export or backup.
  - [x] CLI doctor ignores a repository `.env` containing synthetic Telegram and shell-shaped provider values; verifies no shell marker is created and diagnostics report credentials missing (`tests/test_inference_credentials_delivery.py::test_cli_doctor_never_loads_or_executes_repository_dotenv`).
  - [x] A mocked Keychain supplies synthetic OpenAI and Telegram values to `credential status`; diagnostics report only configured/source metadata (`tests.test_inference_credentials_delivery.Task3Tests.test_credential_status_diagnostic_never_echoes_keychain_secrets`). Existing process canaries inspect Ollama pull/serve argv and curated environment plus the isolated DNS helper's empty environment (`tests.test_startup.StartupTests.test_owned_server_environment_isolated_and_pull_limited`, `test_owned_serve_child_excludes_explicit_secret_values`, `tests.test_transport.TransportTests.test_dns_helper_has_empty_environment_and_hard_timeout`). These cover supported child launch sites and the mocked status command only; native Keychain, every CLI diagnostic, and all secret-source combinations remain unverified.
  - [x] `credential status --from-env` resolves synthetic values for all five supported providers and returns only `configured`/`source` fields; none of the values appears in stdout or stderr (`tests.test_inference_credentials_delivery.Task3Tests.test_credential_status_diagnostic_never_echoes_environment_secrets`). This covers that command and environment source only; other diagnostics and credential-source combinations remain open.
- [ ] Run a synthetic secret canary through setup, provider/Telegram failures, model input, logs, export and backup; assert no value or token-bearing URL/header escapes redaction.
  - [x] Mocked Telegram pairing carries a synthetic token through `getMe`, `getUpdates`, and confirmation while retaining it only in the owner-only token file; output, pairing metadata, SQLite backup, and exported preset do not contain it (`tests.test_telegram_bot.TelegramBotTests.test_pairing_secret_canary_stays_out_of_output_backup_and_export`). This verifies the pairing path with mocked Telegram only; it does not verify native setup, live Telegram, or every secret source.
- [ ] Audit private data directories and permissions; verify no default encryption claim, app-level DB credential storage, or backup of credentials; document uninstall retention and secure deletion limits.
  - [x] With process umask set to zero, a newly created data directory and SQLite database still have exact modes 0700 and 0600 after SQLite initialization (`tests.test_core.CoreTests.test_new_storage_directory_and_database_are_private`). This covers first creation only; existing-directory validation, sidecar files, backup/restore, retention and secure-deletion checks remain part of the broader audit.
  - [x] An existing 0755 data directory is rejected before SQLite opens or creates the database, and its permissions remain unchanged (`tests.test_core.CoreTests.test_existing_shared_storage_directory_is_rejected_without_chmod_or_sqlite`). This covers this shared-directory mode only; ownership mismatches, other unsafe permission combinations, sidecars, and retention remain open.
  - [x] Under a zero umask, active SQLite write transactions create the rollback journal with mode 0600 and, when WAL is enabled, both `-wal` and `-shm` sidecars with mode 0600 inside the mode-0700 data directory (`tests.test_core.CoreTests.test_sqlite_rollback_journal_is_private_during_write`, `test_sqlite_wal_sidecars_are_private_during_write`). This covers the tested SQLite build and local filesystem only; alternate builds, existing-directory validation, and broader retention/restore behavior remain open.
  - [x] Restore refuses an existing group/world-accessible destination directory or symlink before creating `radar.sqlite3`; regression tests confirm no database is written there. This covers restore destinations only; the broader private-data and retention audit remains open.
  - [x] Backup/restore regression asserts the backup file, newly restored directory, and restored database have no group/world permission bits. This is a mode check only; it does not verify encrypted storage or secure erasure.
  - [x] Backup refuses a symlink destination without changing the existing target file (`tests.test_application.ApplicationTests.test_backup_refuses_symlink_destination_without_touching_target`). This covers destination symlink refusal only; it does not complete the broader storage, backup, or retention audit.
- [ ] Verify hostile source/preset/model/skill content cannot invoke tools, shell, file access, install, network, credential disclosure or application actions; local inference cannot use cloud routes.
  - [x] A hostile publication asks the model to disclose credentials and approve itself. The real inference path sends a synthetic API key only in the authorization header, excludes it from model input/result, and ignores returned `tool_calls` and `actions`; shell subprocess entry points remain untouched (`tests.test_inference_credentials_delivery.Task3Tests.test_hostile_source_and_model_tool_payload_stay_data_only`). This covers source-text-to-cloud-inference/report only; preset/skill/imported model content, file/network access, and local-model boundaries remain open.
- [x] Verify cloud first-use consent names provider/destination, data sent and possible charges; explicit activation and bounded use are required; local failure never selects cloud. Mocked tests cover TTY disclosure, non-TTY refusal, local-failure fallback without provider calls, and request/spend bounds across restart.
- [ ] Verify no hidden telemetry, social account credentials, cookies, paywall/robots bypass, proxy rotation or auth redirect forwarding.
  - [x] Cloud inference's urllib opener suppresses environment-derived proxy handlers and installs a redirect handler that raises before forwarding an Authorization-bearing request. A mocked opener verifies both behaviors with synthetic credentials (`tests.test_inference_credentials_delivery.Task3Tests.test_cloud_inference_ignores_proxy_and_blocks_redirects`). This covers the cloud inference opener only; delivery, native proxy integrations, telemetry, and other redirect paths remain open.
  - [x] A mocked loopback Ollama `/api/tags` request under synthetic ambient HTTP(S)/ALL proxy credentials uses the exact `127.0.0.1` URL and has no configured proxy or `Proxy-Authorization` header (`tests.test_inference_credentials_delivery.Task3Tests.test_local_ollama_request_ignores_ambient_proxy_credentials`). This covers this local inference request path only; other local endpoints and environment combinations remain open.
  - [x] The default Telegram delivery opener installs an empty proxy handler and raises on redirect; a mocked opener with synthetic proxy credentials confirms no proxy authorization or proxy credential enters the request (`tests.test_inference_credentials_delivery.Task3Tests.test_telegram_default_transport_ignores_proxies_and_rejects_redirects`). This covers the default Telegram transport only; custom transports, native proxy integrations, and broader telemetry/auth forwarding audits remain open.
  - [x] The restricted public HTTPS transport rejects `Cookie` and `Proxy-Authorization` headers before DNS resolution or socket creation (`tests.test_transport.TransportTests.test_disallowed_headers_are_rejected_before_dns_or_socket`). This covers the collector transport's request-header allowlist only; it does not establish absence of cookies in unrelated clients or telemetry.
- [ ] Verify SSRF controls for schemes, userinfo, ports, DNS answers/rebinding, IPv4/IPv6/mapped addresses, redirects, TLS identity and proxies using offline mocked transports.
  - [x] Reject DNS answers in the RFC 6052 well-known NAT64 prefix `64:ff9b::/96`; fixtures cover private and public embedded IPv4 values (`tests.test_transport.TransportTests.test_private_and_transition_ipv6_answers_are_rejected`).
  - [x] Explicitly reject deprecated IPv4 6to4 relay anycast `192.88.99.0/24`; Python currently reports `192.88.99.1` as global, so the offline transport regression asserts both tested addresses fail before dialing (`tests.test_transport.TransportTests.test_deprecated_ipv4_transition_relay_answers_never_dial`). This adds one special-use range; the full SSRF matrix remains open.
  - [x] Explicitly reject ORCHIDv2 IPv6 addresses in `2001:20::/28`; Python currently marks `2001:20::1` global, while RFC 7343 describes ORCHID identifiers as non-routable at the IP layer. The offline transport regression asserts it fails before dialing (`tests.test_transport.TransportTests.test_nonroutable_orchidv2_answers_never_dial`). This covers ORCHIDv2 only; the full SSRF matrix remains open.
  - [x] Empty, oversized, and malformed resolver answer sets fail before dialing; mocked cases assert the socket callback is never reached (`tests.test_transport.TransportTests.test_empty_oversized_and_malformed_dns_answers_never_dial`). This covers resolver-shape failures only; DNS rebinding and the full SSRF matrix remain open.
  - [x] A mocked resolver changes from public IPv4 to loopback on a hypothetical second lookup; the transport resolves once, dials the checked numeric public address, and retains the original hostname for TLS (`tests.test_transport.TransportTests.test_dns_rebinding_cannot_change_the_checked_numeric_dial`). This one-request fixture does not cover multiple requests, alternate transports, or the full DNS matrix.
  - [x] A source redirecting to a second independently approved public endpoint still fails after one mocked transport call; no request or cache row is created for the target (`tests.test_collection.CollectionTests.test_redirect_to_other_approved_endpoint_is_not_followed`). This verifies exact-endpoint approval is not inherited through redirects in this collector fixture only.
  - [x] HTTP, userinfo, nonstandard port, and fragment forms fail before DNS/socket even when passed as the allowlist candidate; a changed path also fails against the exact reviewed endpoint (`tests.test_transport.TransportTests.test_unsafe_endpoint_forms_are_rejected_before_dns_or_socket`). This covers those URL forms only; it does not close the broader SSRF matrix.
- [ ] Verify parser/MIME/size/time/redirect limits; hostile XML, DTD/entities, decompression bombs, cancellation and malformed payload quarantine fail closed.
  - [x] RSS parser rejects XML deeper than 32 elements and above the 5,000-node limit before accepting a tree; offline fixtures cover both boundaries in `tests.test_core.CoreTests.test_feed_xml_depth_and_node_limits_fail_closed`.
  - [x] A mocked HTTP 200 response without `Content-Type` fails as `unexpected_content_type` before body or channel-cache rows are written (`tests.test_collection.CollectionTests.test_missing_mime_response_is_rejected_before_cache_persistence`). This checks missing MIME only; malformed payload quarantine and other MIME cases remain open.
  - [x] Malformed RSS payloads are marked `invalid_source_payload`; the cache drops body bytes, ETag, and Last-Modified before return, preserving no malformed content and preventing later 304 reuse. Regression uses a synthetic entity canary, inspects SQLite, and confirms the second collection does not reparse or refetch (`tests.test_publication_sources.PublicationSourceTests.test_malformed_feed_is_not_reparsed_or_retried_until_review`). Other payload formats and full quarantine policy remain open.
  - [x] A nested JSON Feed beyond the 64-container limit is marked `invalid_source_payload`; its cached body and validators are cleared, and a subsequent run does not refetch it (`tests.test_dynamic_runtime.RuntimeTests.test_malformed_or_excessively_nested_json_feed_never_leaks_diagnostics`). This covers this JSON Feed fixture only; other payload formats and broader quarantine remain open.
  - [x] JSON parsing rejects nesting deeper than 64 before decoder construction; a 4,097-byte array nested 2,048 levels is rejected, while bracket characters inside a JSON string remain ordinary text (`tests.test_core.CoreTests.test_deeply_nested_json_fails_as_controlled_parse_error`). This bounds JSON container depth only; other parser formats, processing-time limits, and broader quarantine remain open.
- [ ] Verify atomic persisted global/service budgets, redirect/retry/robots accounting, locks, spacing, cache, 304, Retry-After, quota reset and cooldown across restart/resume; tests must not use live networking.
  - [x] Eight independent processes contend for a persisted installation-day limit of one across distinct services; exactly one reserves and seven receive `installation_day_budget` (`tests.test_source_strategy.StrategyTests.test_global_daily_budget_reservations_are_atomic_across_processes`). This verifies atomic global reservation under this local SQLite fixture only; it does not cover other budget windows, filesystems or hosts.
  - [x] Eight independent processes contend for a persisted service-day limit of one; the fixture clock advances beyond pacing between reservations, exactly one reserves, and seven receive `service_day_budget` (`tests.test_source_strategy.StrategyTests.test_service_daily_budget_reservations_are_atomic_across_processes`). This verifies one service-day cap in local SQLite only; other windows, filesystems, and hosts remain untested.
  - [x] Moving the injected wall clock backward after a reservation returns `clock_rollback` and leaves attempt count unchanged; once time advances past the stored guard, a new service reservation succeeds (`tests.test_governor_cli.GovernorTests.test_clock_rollback_does_not_allow_new_budget_reservation`). This covers the local SQLite clock guard only; host-clock behavior and other budget windows remain open.
  - [x] With offline SQLite fixtures, a service-day limit survives Governor restarts and new run IDs; a different service can reserve against the same installation budget, then is deferred after a tightened installation limit is applied (`tests.test_governor_cli.GovernorTests.test_installation_and_service_budgets_survive_restart_new_runs_and_lowered_limit`). This covers these rolling-day paths only; other windows and configuration changes remain open.
  - [x] A mocked HTTP 429 with `Retry-After: 36000` persists its service cooldown; a fresh Collector instance defers without transport and reports the exact deadline, then succeeds at expiry (`tests.test_collection.CollectionTests.test_retry_after_cooldown_survives_collector_restart`). This verifies one collector/database restart path only; other retry forms and coordination environments remain open.
  - [x] `RunLock` refuses an existing group-readable lock file and a symlink lock path; the symlink target remains unchanged (`tests.test_governor_cli.GovernorTests.test_lock_rejects_group_readable_file_and_symlink`). This covers those local lock-file cases only; concurrent lock behavior and other filesystem types remain open.
  - [x] A 0600 FIFO at the lock path is rejected as `unsafe lock file` in a subprocess that must finish within three seconds (`tests.test_governor_cli.GovernorTests.test_lock_rejects_fifo_without_blocking`). This covers FIFO lock paths only; other special filesystems and cross-host locks remain open.
  - [x] A run exception exits the `RunLock` context and a subsequent run can acquire the same lock (`tests.test_governor_cli.GovernorTests.test_lock_releases_after_run_raises`). This verifies local context-manager release only; process crashes and filesystem lock semantics remain open.
- [ ] Verify source admission uses exact approved endpoints and qualification receipts; unknown, changed, untested, restricted or failed plans stay inactive, transient errors do not delete qualified sources, and coverage distinguishes incomplete from no-news.
  - [x] Transport-boundary regression proves a stale/manual approval cannot dispatch an unqualified bundled publication; it returns `qualification_required` before transport or request reservation (`tests.test_publication_qualification.PublicationQualificationTests.test_manual_approval_cannot_dispatch_unqualified_publication`). Existing tests bind receipt to exact fingerprint/endpoint/adapter and preserve approvals after a transient fetch failure. This covers these cases only; the broader source admission, qualification lifecycle, and incomplete-coverage audit remain open.
  - [x] Synthetic runtime dispatch tests now create temporary exact-plan receipts for their test-only endpoints; no real endpoint is contacted or added to the product qualification catalog. The empty-report fixture supplies a schema-shaped exact HN receipt for that report-path test only. This keeps success-path tests explicit without weakening the product gate.
- [ ] Record actual checks, residual risks and limitations; no claim of zero vulnerabilities or bounded aggregate traffic across independent installations.
  - [x] Reconciled `docs/threat-model.md` with the current restricted transport, credential, parser, budget, Telegram, CI, and Docker paths. Removed stale claims that the application has no HTTP client or Docker artifacts, and kept live-platform, audit, and release-certification limits explicit; the full security evidence record remains incomplete.

## Verified in this increment

- Offline SQLite storage regression holds a write transaction open under
  umask 000 and verifies the rollback journal is mode 0600 while the containing
  data directory remains mode 0700. A second fixture enables WAL and verifies
  both sidecars are mode 0600 in that directory. Other SQLite/platform
  configurations remain open.

- Offline transport regression passes HTTP, credential-bearing, alternate-port,
  and fragment-bearing URLs as allowlist candidates, then a changed path against
  the reviewed endpoint. Each is rejected before DNS or socket callbacks. This
  covers these URL forms only; broader SSRF and platform behavior remain open.

- Offline JSON parser regression supplies a 4,097-byte value nested 2,048
  levels deep and verifies the explicit 64-container depth limit rejects it
  before `json.loads`; bracket characters inside strings do not count as
  containers. Other parser formats and processing-time limits remain open.

- Offline backup regression points the requested backup path at an existing
  file through a symlink. Backup creation refuses the link and preserves the
  target canary. Other backup destination races and retention behavior remain
  open.

- The real inference path receives hostile source text under an explicit
  untrusted-data instruction; a mocked model response containing synthetic
  `tool_calls` and `actions` is reduced to the validated report schema. A
  regression patches shell process entry points to fail if invoked. This
  verifies the summarization path does not dispatch model tool/action fields;
  other runtime, skill, preset, local-model, file, network, and credential
  boundaries remain open under the broad hostile-content task.

- `fetch_https` rejects disallowed and credential-bearing request headers before
  DNS resolution or socket creation. Offline tests assert neither callback runs.
- Public-address validation rejects IPv6 multicast, private, local, mapped,
  scope-qualified, 6to4, and Teredo addresses while accepting a public IPv6
  fixture.
- Verification: `tests.test_transport` and `tests.test_collection` (23 passed);
  `openspec validate privacy-secure-runtime --strict`; `git diff --check`.
- Task 8 remains open for the complete proxy/redirect/TLS/SSRF matrix; this
  increment covers only the stated cases. Other credential, hostile-input,
  platform, and end-to-end canary tasks remain open.
- A subsequent offline edge-case check rejects scope-qualified IPv6 literals
  returned as DNS answers; DNS must provide an address, not an interface zone.
- DNS address validation also rejects the well-known IPv4/IPv6 translation
  prefix `64:ff9b::/96`, including both private and public embedded IPv4
  fixtures, so a reviewed hostname cannot route through an IPv4 translator.
  Regression: `tests.test_transport.TransportTests.test_private_and_transition_ipv6_answers_are_rejected`.
- Credential resolution regression: a repository-style `.env` file and ambient
  provider variable are ignored by default; the variable is read only when
  `allow_env=True` is explicitly selected. Uses synthetic values only.
- Offline TLS-ordering regression: contexts without hostname verification or
  certificate verification fail before DNS resolution or socket creation.
  `tests.test_transport` and `tests.test_collection`: 24 passed;
  `openspec validate privacy-secure-runtime --strict` and `git diff --check`
  passed. The broader TLS/proxy/redirect matrix remains open.
- Offline redirect regression: `Collector` rejects redirects with external,
  loopback HTTP, `file:` and credential-bearing `Location` values, charges one
  attempt, makes no second transport call, and does not cache the redirect.
  This verifies the current no-follow behavior only; redirect target parsing,
  alternate transport implementations, proxy behavior, DNS rebinding and the
  broader SSRF matrix remain unverified.
- Offline ambient-proxy regression for `radar.net.fetch_https`: synthetic
  `HTTP_PROXY`, `HTTPS_PROXY`, and `ALL_PROXY` values (including proxy userinfo)
  do not change the numeric destination or origin-form request and do not appear
  in request bytes. This covers this transport path only; other transports and
  the broader proxy/SSRF matrix remain open.
- Offline external-process secret-boundary regressions use synthetic provider
  and Telegram values. `OwnedOllamaServer`'s `pull` and `serve` child argv and
  curated environment contain neither value; the isolated DNS helper child gets
  an empty environment and a hostname-only final argument. These assertions
  cover the supported subprocess sites exercised here, not a full secret-flow,
  child-process, or runtime matrix.
- Offline XML parser regression for `radar.core.parse_feed` uses a temporary
  local-file canary and rejects local-file, loopback-HTTP, and internal entity
  declarations with the exact `DTD forbidden` error. During parsing, Python
  built-in, `io`, and `os` file-open hooks plus socket `connect`/`connect_ex`
  are asserted unused. This covers these RSS/Atom fixtures and APIs only; it
  does not establish safety of other XML parsers or complete parser/SSRF
  coverage.
- Offline XML complexity regression exercises both configured parser guards:
  a 33-level nested feed and a 5,202-element feed fail with the fixed
  `feed complexity limit` error. Both fixtures are below the 2 MiB raw limit;
  no network is used. MIME semantics, time limits, cancellation, decompression,
  alternate parsers, and malformed-payload quarantine remain open.
- Offline concurrent-reservation regression starts eight independent
  processes against one SQLite database and a one-request installation-day
  limit. Exactly one request is reserved; seven are deferred before transport.
  This verifies the tested SQLite transaction path only, not network filesystems
  or multi-host coordination.
- Offline Telegram delivery canary: a synthetic token is embedded in a failed
  transport exception; the full returned result and persisted delivery ledger
  expose only a generic error, and a SQLite backup contains neither the token
  nor its Bot API URL. This covers one failure-to-backup path; the broader
  cross-backend and encryption matrix remains open.
- Offline Telegram setup canary: mocked `getMe`, `getUpdates`, and confirmation
  transport complete pairing with a synthetic token. The token remains only in
  the private `telegram.token` file; pairing output/config, SQLite backup and
  exported preset exclude it. Live Telegram and other credential-source paths
  remain unverified.
- Cloud activation notice: TTY test confirms provider `openai`, exact HTTPS
  endpoint, source title/excerpt/URL/publication-author metadata, configured
  report instructions, and possible provider charges are shown before the
  consent prompt. A non-TTY activation without the explicit consent flag stays
  inactive. Documentation states local estimated-spend limits are not a
  provider billing cap. This verifies notice and activation gating only; it
  does not verify provider-side retention, billing, or account configuration.
- Generic redaction now recognizes Telegram's actual `{bot_id}:{secret}` token
  shape, both alone and in a `/bot{token}/...` URL. A regression uses only a
  synthetic token and verifies neither token form remains in sanitized text.
  This complements explicit-token redaction at the known Telegram delivery and
  provider-error paths; it is not a scan of every possible secret format.
- Local data documentation states uninstall leaves the data directory, lists
  the need to revoke upstream credentials, and explains that deleting files
  does not guarantee secure erasure from SSDs, snapshots, backups, or copies.
  Runtime permission enforcement is covered by `Store`; a full platform and
  filesystem retention matrix is still open.
- A local Ollama verification failure has a regression assertion that the
  cloud provider call boundary is never reached; the user-visible result stays
  on the extractive fallback path.
- Mocked macOS Keychain adapter lifecycle regression checks exact provider-scoped service/user arguments for storing, fresh-store resolution, and credential deletion. This does not exercise native Keychain access or OS prompts; those remain open under task 1.
- Mocked Keychain deletion failure regression uses a synthetic canary in the
  raised exception. `disconnect` clears the in-memory session, reports removal
  as unconfirmed, and does not echo the credential or exception text. Native
  Keychain deletion remains unverified.
- The synthetic OpenAI canary regression verifies the credential is absent from
  the captured request payload/prompt, returned and saved report, SQLite dump,
  stdout/stderr, backup bytes, and every exported preset file. The Telegram
  failure regression separately checks the returned delivery result, ledger,
  and backup. These cover the exercised mock paths; they do not cover OS
  Keychain behavior, every diagnostic command, or real provider responses.
- The cloud budget restart regression reserves exactly two mocked OpenAI
  requests at $0.02 each, closes/reopens the application database, and confirms
  a third request uses extractive fallback before transport while persisted
  usage remains `(2, 0.04)`. This is sequential single-provider/day coverage;
  simultaneous processes, token accounting, cross-day reset, and provider-side
  billing remain unverified.
- The complete local consent/bounds gate is verified by
  `tests.test_startup.StartupTests.test_cloud_activation_displays_exact_destination_data_and_cost_before_consent`,
  `tests.test_startup.StartupTests.test_cloud_activation_without_tty_or_explicit_consent_stays_inactive`,
  `tests.test_inference_credentials_delivery.Task3Tests.test_cloud_request_budget_persists_across_restart_and_blocks_before_transport`,
  and `tests.test_inference_credentials_delivery.Task3Tests.test_local_runtime_failure_redacts_synthetic_credential_in_report_reason` (which also asserts no provider call).
- Verification on this branch: focused credential/startup suite — 27 passed;
  full `PYTHONPATH=src:tests python3 -W error -m unittest discover -s tests -q`
  — 640 passed, 3 skipped; strict validation of this proposal and
  `git diff --check` passed. The full run printed ignored SQLite `ResourceWarning`
  messages for unrelated unclosed database connections; the suite exited 0.
- A failing mocked HTTPS opener now echoes a synthetic provider key inside a
  `URLError`; the integration regression confirms retry count is bounded at two,
  only the Authorization header carries the key, and it is absent from request
  bodies, returned/persisted report, SQLite dump, captured output, backup and
  export. A separate `doctor --from-env` canary confirms diagnostics expose
  only `configured` and `source`, never the value. These add failure and
  diagnostic paths; full guided setup/Keychain and all diagnostic/export
  variants remain unverified, so tasks 2–3 stay open.
- Reverification after the provider-failure and diagnostic canaries:
  credential/startup/transport/collection/application focused suites — 64
  passed; full suite — 649 passed, 3 skipped; proposal strict validation and
  `git diff --check` passed. The full suite still prints ignored SQLite
  `ResourceWarning` messages for unrelated connections and exits 0.
- Credentials now pass through `validate_secret` at store/resolution and cloud
  provider boundaries. It rejects non-text, oversized, and ASCII-control
  values before a secret is cached or used in an HTTP header. Offline tests
  cover CR/LF injection through explicit environment and file inputs, the
  direct in-process cloud path, no transport call, and no budget reservation.
  OS Keychain behavior and platform-specific resolution remain untested; task 1
  and the broader task 2 stay open.
- Verification after credential-shape checks: focused inference/startup/
  transport suite — 39 passed; full suite — 650 passed, 3 skipped; strict
  validation of this proposal and `git diff --check` passed. The full run still
  emits ignored SQLite `ResourceWarning` messages for unrelated connections and
  exits 0.
- Credential-file FIFO regression: `read_secret_file` now opens with
  `O_NONBLOCK` where available, so its regular-file check rejects a 0600 FIFO
  instead of waiting for a writer. The bounded subprocess fixture asserts the
  specific rejection and completes within three seconds. This closes that
  local file-open hang path only; it does not complete the full credential
  source/platform audit.
- Parser/transport size and compression regressions: an oversized feed is
  rejected before XML parser construction; a streamed HTTPS body over
  `MAX_BYTES` is rejected even without `Content-Length`; and gzip, Brotli,
  deflate, and mixed identity/compressed encodings fail before body reads.
  Evidence: `tests.test_core.CoreTests.test_oversized_feed_is_rejected_before_parser_construction`,
  `tests.test_transport.TransportTests.test_streamed_response_limit_rejects_oversize_without_content_length`,
  and `test_unsupported_content_encodings_fail_before_body_read`. This verifies
  these local size/compression paths only; parser complexity, redirects,
  deadlines, malformed-body handling, and the full hostile-payload matrix
  remain open under the parser/MIME/size task.
- Credential-status diagnostic canary: `tests.test_inference_credentials_delivery.Task3Tests.test_credential_status_diagnostic_never_echoes_environment_secrets`
  supplies synthetic OpenAI and Telegram environment credentials, confirms the
  status output reports only configured/source metadata, and asserts neither
  value appears in stdout or stderr. This covers the explicit `credential
  status --from-env` command only; guided setup, other diagnostics, provider
  failures, exports, backups, and the broader secret-canary acceptance task
  remain open.
- Cloud inference now explicitly installs an empty `ProxyHandler` before opener
  construction. The environment-proxy regression uses only synthetic proxy and
  provider credentials, intercepts the opener before any network call, and
  confirms no environment-derived proxy or proxy authorization reaches the
  request. This does not certify other transports or clear the broader task.
