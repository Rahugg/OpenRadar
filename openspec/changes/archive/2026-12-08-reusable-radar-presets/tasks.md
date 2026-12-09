# Tasks

- [x] Inventory each preset file, field, current loader, and runtime consumer; record the exact file-to-runtime mapping.
- [x] Specify required files/fields, field defaults, unknown-field behavior, schema versions, compatibility, and path-specific validation errors.
- [x] Add a versioned immutable manifest for the original 92/73/32/9 seed identities, including stable IDs and canonical identity/URL evidence.
- [x] Add validation for missing/changed/duplicate seed identities, duplicate canonical URLs, dangling cross-file references, and explicit lineage-preserving migrations.
- [x] Trace each valid bundle through loader, planner, coverage, selection, and editorial policy; prove every declared file has its specified effect.
- [x] Add offline fixtures for malformed/missing fields, schema mismatch, migrations, duplicate/dangling IDs, and each file's runtime behavior.
- [x] Add a non-AI fixture proving topic, source, project, discovery, channel, and editorial behavior derives from its bundle.
- [x] Prove catalog/discovery records never create collection or approval without the shared exact-plan state machine.
- [x] Document bundle creation, validation, selection, defaults, and compatibility for users.

## Implementation and verification evidence

- `src/radar/config.py` now reports schema failures with file/field paths and
  verifies the bundled seed manifest against a pinned digest and current
  identity, handle, URL, and category fields.
- Focused verification: 29 configuration and inventory tests passed after the
  reviewed migration increment; strict OpenSpec validation and `git diff --check`
  passed.
- Full unit/regression suite: 532 passed, 3 skipped; `git diff --check` passed.
- These notes record incremental slices. Final acceptance evidence and the
  completed checklist appear below.
- Added `test_custom_file_mapping_survives_import_export_and_reloads` to prove
  declared custom component filenames are honored by validation, application
  import/export, and reloading. The integrated non-AI fixture below exercises
  the bundle's runtime behavior across all declared files.
- `validate_saved_bundle` now applies the same canonical identity URL uniqueness
  rule as directory validation, closing the saved import/export validation gap.
  Evidence: `test_saved_bundle_rejects_duplicate_canonical_registry_urls`.
- The immutable seed manifest has 206 stable IDs across the 92/73/32/9
  registries, pinned original identity fields and URL evidence where available.
  URL fragments may remain as source evidence, but validation and tests compare
  normalized canonical URLs. Evidence:
  `test_manifest_covers_all_stable_ids_and_canonical_identity_urls` and
  `test_manifest_pins_original_appendix_records`.
- Seed validation rejects missing and changed original identities, including
  profile URL and category changes, duplicate manifest IDs, duplicate
  canonical registry URLs, and dangling channel associations. Explicit
  reviewed migration entries preserve lineage and are exercised on import.
  Evidence: `test_bundle_rejects_seed_identity_change_or_removal`,
  `test_duplicate_seed_manifest_identity_is_rejected_after_integrity_check`,
  `test_bundle_rejects_duplicate_canonical_registry_urls_with_both_ids`,
  `test_channel_reference_errors_name_the_bundle_file`, and
  `test_reviewed_seed_migration_validates_without_entering_saved_bundle`.
- Offline fixture requests unsupported identity manifest schema version 2.
  `reconcile` rejects it as `invalid original inventory`; the fixture confirms
  all original baseline IDs/records and matrix identity evidence remain
  unchanged. It byte-compares both files around failed reconciliation. Evidence:
  `test_unsupported_manifest_schema_migration_fails_without_identity_mutation`.
- Added a narrowly scoped, separately pinned `identity-baseline.json` migration
  list. Original records have an independent fixed digest. Each migration names
  one old baseline ID, a same-registry current ID and exact identity, reason,
  checked date, and canonical evidence URLs. Validation rejects duplicate old
  IDs, collisions with unchanged effective IDs, and mismatched current identity;
  `reconcile` consumes the same authorized mapping. CLI validation reports
  original/current identity and lineage without storing migration metadata in
  the imported bundle. Existing-radar replacement removes the obsolete
  baseline ID, imports the mapped current record disabled, and preserves local
  radar settings and unrelated records. Startup applies only these pinned
  mappings to older bundled databases before merging other disabled reviewed
  candidates; it validates the full bundle before persisting. Chains and cycles
  are rejected. No general preset schema migration is implemented.
  Evidence: `test_reviewed_seed_migration_validates_without_entering_saved_bundle`,
  `test_invalid_seed_migration_rejected_without_mutation`,
  `test_seed_migration_cannot_collide_with_unchanged_destination`,
  `test_seed_source_has_at_most_one_migration`,
  `test_unpinned_seed_migration_is_rejected`, and
  `test_original_identity_changes_require_evidence_backed_mapping`.
- In the offline non-AI fixture, a custom source record with no collection
  endpoint produces no source plan; adding its declared Hacker News endpoint
  produces `s-observatory-news-hn` associated with that source record. The plan
  remains `policy_unknown` and unapproved after import. The integrated fixture
  combines this plan with the other declared bundle files.
  Evidence: `test_non_ai_bundle_plans_project_and_source_channels_with_inert_discovery`.
- The same non-AI fixture imports one explicit `channels.json` row linked to
  `sources:observatory-news`. Its exact synthetic endpoint and association
  remain in the channel snapshot; state stays `policy_unknown` and
  `not_approved`, with zero transport calls during import and snapshot. This
  covers wiring and inertness for one row only, not qualification of arbitrary
  endpoints. The same fixture exercises aggregate preset approval: its stored
  approval row does not change the policy-unknown gate, and `Application.run`
  returns zero attempts and makes zero transport calls. This is one blocked-plan
  policy-unknown regression. The exact-plan transition is also covered by the
  dedicated fresh-review fixture. Evidence:
  `test_non_ai_bundle_plans_project_and_source_channels_with_inert_discovery`.
- The same offline non-AI fixture marks its custom discovery record `enabled: true`
  with endpoint `https://directory.example/feed.xml`; direct plans and the
  imported channel snapshot contain neither that endpoint nor
  `discovery:observatory-directory`. This proves only that this discovery row
  does not become a collection plan through this path; it does not prove broader
  discovery candidate inert; exact-plan approval is exercised by the separate
  catalog/discovery review fixture. Evidence:
  `test_non_ai_bundle_plans_project_and_source_channels_with_inert_discovery`.
- Custom `radar.yaml.topics` now has one direct selection check: an item matching
  the configured topic is relevant; removing only that topic makes the same item
  irrelevant when keywords do not match. The report and selection path is also
  covered by the run fixture and integrated non-AI fixture. Evidence:
  `test_non_ai_bundle_plans_project_and_source_channels_with_inert_discovery`.
- Imported non-AI runtime coverage now follows a custom project record into its
  derived release candidate and channel snapshot. The candidate remains
  `policy_unknown`, is not approved before the fixture's later aggregate
  approval, and causes no collection request.
  `Application.preset_coverage` reports the one custom source and project as
  resolved and the custom discovery row as counted/resolved under the current
  discovery audit rule; the discovery row still creates no plan. Before the
  fixture's aggregate approval, all three custom collection plans are
  policy-blocked and unapproved with zero attempts/transport calls. This records
  the synthetic fixture's coverage shape; it does not claim live endpoint
  qualification.
  Evidence: `test_non_ai_bundle_plans_project_and_source_channels_with_inert_discovery`.
  The integrated non-AI fixture below also checks the person mapping alongside
  topic, source, project, discovery, channel, and report behavior.
- A custom `people.yaml` Atom endpoint produces a generated channel alongside
  the reviewed channel already mapped to that same person. Import and channel
  snapshot preserve both. The generated channel has adapter `atom`, exact
  person record and author-record IDs, and remains `policy_unknown` and
  `not_approved`. `Application.people_coverage` reports the same exact endpoint
  under that person while leaving it out of eligible/approved coverage; all
  exercised paths make zero attempts and transport calls.
  Evidence: `test_imported_custom_person_feed_stays_unqualified_and_unapproved`.
  This does not qualify arbitrary author endpoints or complete import/security
  coverage.
- A custom preset's `report.md` content reaches the runtime digest inference
  call after import. The run-path fixture also mocks only collection and
  inference, proving a combined custom topic/keyword relevance term selects
  one deterministic in-window item while an unrelated item is filtered and a
  matching-but-excluded item is excluded before inference/rendering. The exact
  approved seed endpoint and open gate are asserted at the collection seam;
  report guidance reaches inference. Filter counts are asserted; transport and
  model provider requests are absent.
  Evidence:
  `test_custom_report_component_reaches_digest_inference` and
  `test_custom_preset_run_filters_before_inference_and_uses_report_guidance`.
  These synthetic selections do not prove model quality or remaining per-file
  runtime effects.
- An imported custom radar containing an unchanged reviewed channel is
  request-inert before local approval; after explicit approval, the shared
  collector uses its mocked exact endpoint. Evidence:
  `test_imported_exact_channel_requires_local_approval_before_fetch`.
  This covers one exact reviewed channel path, not migrations or arbitrary
  imported endpoint qualification.

- [x] Require explicit `channels.json` mapping and the AI Engineering seed
  manifest; report missing files and invalid channel references by file path.
  Reject duplicate canonical identity URLs within a registry with both IDs.
  Evidence: `test_bundle_requires_channels_and_ai_seed_manifest_with_file_paths`,
  `test_channel_reference_errors_name_the_bundle_file`, and
  `test_bundle_rejects_duplicate_canonical_registry_urls_with_both_ids`.
  Schema version 2 is rejected at each registry file and `channels.json`, with
  file-specific errors and unchanged bundle bytes; evidence:
  `test_bundle_rejects_schema_version_two_in_every_registry_and_channels_file`.
  Bundled startup restores the `channels.json` mapping for pre-mapping saved
  databases before validating and persisting the normalized config/bundle;
  evidence: `test_bundled_startup_normalizes_legacy_saved_database_channel_path`.
- [x] Documented version-1 authoring, export, validation, preview/import,
  selection, replacement, fixture, and approval workflows in `docs/presets.md`.
  Checked against `Application.import_preset`/`preview_import`, preset review
  and approval, channel gates, and CLI run exit behavior. Aggregate preset
  approval persists registry fingerprints and can write approval rows for
  policy-blocked custom plans in its review set; the runtime collection gate
  still rejects plans with blocked policy state. Per-channel approval checks
  runtime public-access policy, not publication qualification or subject
  suitability. The docs preserve the limits of current custom-subject fixtures
  and do not imply general preset schema migration support. The linked
  `docs/preset-field-map.md` maps declared fields to validators, observed
  consumers and exact code paths, separates registry-specific behavior, and
  records v1/default/unknown-field/error semantics. It also inventories the
  bundled identity-baseline root, record and migration fields, digest pins, and
  validation/reconcile/import/startup/export consumers; it clarifies that
  channel document errors are file-wrapped while row errors carry index, ID
  when available, and field. The map is a source audit, not a claim that all
  fields have runtime effects. No fixture coverage or overall file-runtime
  coverage is inferred from the map. Channel row path evidence:
  `test_channel_validation_errors_include_file_row_id_and_field` covers
  missing required field, endpoint, poll-policy range, and dangling association;
  `test_channel_diagnostics_do_not_echo_untrusted_values` checks rejected
  multiline/token-like IDs, unknown keys, URLs, and association values are not
  copied into diagnostics or rendered exception chains. This increment adds
  path errors
  for unexpected files, missing/unsafe/oversized report files, invalid UTF-8,
  and report-length overflow; identity record/migration digest errors name
  their manifest component. `test_bundle_loader_error_and_optional_default_matrix`
  covers malformed registry/channel documents, missing required registry and
  channel fields, missing and symlinked registry files, a missing report file,
  unchanged bundle bytes after validation failures, and an omitted optional
  field remaining omitted. Together with the documented v1 contract, required
  field/default behavior and file/field diagnostics are covered; Task 2 is
  complete.
- [x] Add an offline non-AI bundle fixture for topic configuration, project
  release planning, editorial eligibility and inert discovery inputs.
  Evidence: `test_non_ai_bundle_plans_project_and_source_channels_with_inert_discovery`.
- [x] Prove catalog/discovery additions do not initiate requests or establish
  approval by themselves. After a discovery change invalidates a preset review,
  the stale fingerprint is rejected; a fresh review and explicit approval
  admit the exact selected eligible plan. Added project candidate remains
  policy-blocked. Evidence:
  `test_catalog_and_discovery_additions_require_fresh_exact_preset_review`.
- [x] Trace runtime effects for the declared files across focused offline
  fixtures. The non-AI fixture proves topic relevance, source/project plan
  derivation, discovery inertness, channel mapping, and editorial/publication
  eligibility. Separate fixtures cover people attribution/coverage, report
  guidance, exact-channel approval, and custom component filenames through
  import/export/reload. Fields without consumers remain documented as inert or
  validation-only. The integrated non-AI fixture extends this coverage to
  person coverage and report guidance. Evidence:
  `test_non_ai_bundle_plans_project_and_source_channels_with_inert_discovery`,
  `test_imported_custom_person_feed_stays_unqualified_and_unapproved`,
  `test_custom_report_component_reaches_digest_inference`,
  `test_custom_preset_run_filters_before_inference_and_uses_report_guidance`,
  `test_imported_exact_channel_requires_local_approval_before_fetch`, and
  `test_custom_file_mapping_survives_import_export_and_reloads`.
- [x] Add offline validation and runtime fixtures across the preset files:
  malformed documents and missing required fields in all registries, channel
  errors, schema mismatch, seed migrations, duplicate/dangling identities,
  optional-field behavior, file-to-runtime effects, and read-only failure
  behavior. Providers and transport are mocked; no live endpoint or model
  quality is claimed. Evidence: `test_registry_error_paths_cover_all_registry_files`,
  `test_bundle_loader_error_and_optional_default_matrix`,
  `test_bundle_rejects_schema_version_two_in_every_registry_and_channels_file`,
  `test_non_ai_bundle_plans_project_and_source_channels_with_inert_discovery`,
  and the
  identity fixtures cited above.
