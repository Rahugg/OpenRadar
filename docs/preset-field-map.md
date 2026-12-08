# Preset field map

This map follows the version-1 schemas and current Python consumers. Preset
loading starts at `radar.config.validate_bundle`: it reads JSON-compatible
YAML/JSON with `read_file`/`parse_json`, validates `radar.yaml` and registry
files with `validate_schema`, checks channels with
`radar.channels.validate_channels`, then validates the saved bundle. Paths
below name the consumer functions found in this checkout. This is a code-path
map, not a promise that every field has a distinct runtime effect or that
arbitrary subjects are supported.

`README.md` is an optional non-schema companion accepted by the bundle loader;
`validate_bundle` permits the filename but does not read it as a declared
component or pass it to runtime consumers.

## `radar.yaml`

Every field below is required by the radar schema unless marked optional.

| Field | Validator/loader | Exact consumer or limit |
| --- | --- | --- |
| `schema_version` | `validate_schema`, `schemas/radar.schema.json` (`const: 1`). | No runtime consumer; validator accepts only v1. |
| `id` | `validate_schema` pattern. | `Application.import_preset`, `Application.create`, and `Application.config` in `src/radar/app.py` use it as the radar key. |
| `name` | `validate_schema` non-empty string. | `Application.config` exposes it; `src/radar/delivery.py` uses it in radar menus and status. |
| `description` | `validate_schema` string. | Stored with config; no runtime consumer found. |
| `language` | `validate_schema` string. | Stored with config; report language is passed separately to `articles.prepare` (`src/radar/articles.py`). No consumer of this config field found. |
| `timezone` | `validate_schema` string. | `articles._build_article` (`src/radar/articles.py`) formats `as_of`; `src/radar/delivery.py` uses it for time display. |
| `topics` | `validate_schema` string array. | `editorial.relevance_terms` (`src/radar/editorial.py`) combines it with keywords for relevance. |
| `keywords` | `validate_schema` string array. | `editorial.relevance_terms`, `core.ranked_items`, and `Application.run` (`src/radar/editorial.py`, `src/radar/core.py`, `src/radar/app.py`) affect relevance, ordering, and report rendering. |
| `exclude` | `validate_schema` string array. | `editorial.relevant_publication` (`src/radar/editorial.py`) and `Application.run` (`src/radar/app.py`) exclude matching items. |
| `files.people`, `files.sources`, `files.projects`, `files.discovery` | All required; basename and `.yaml`/`.yml` pattern in `schemas/radar.schema.json`. | `validate_bundle` reads the named registry; `Application.export` (`src/radar/app.py`) writes it. |
| `files.channels` | Required; basename and `.json` pattern. | `validate_bundle` loads it; `Application.export` (`src/radar/app.py`) writes it. |
| `files.report` | Required; basename and `.md` pattern. | `validate_bundle` loads it; `Application.export` (`src/radar/app.py`) writes it. |
| `freshness.primary_hours` | Required integer 1–168. | `Application.run` (`src/radar/app.py`) selects the primary time window. |
| `freshness.unseen_extension_hours` | Required integer 1–168. | `Application.run` (`src/radar/app.py`) selects the catch-up window. |
| `freshness.weekly_days` | Required integer 1–31. | `Application.run` (`src/radar/app.py`) converts days to the weekly window. |
| `report.max_items` | Required integer 1–20. | `Application.run` (`src/radar/app.py`) caps selected items, with a lower fixed runtime cap. |
| `report.experiments`, `report.content_ideas` | Required booleans. | No config-field consumer found in report generation; these do not turn on those output sections. |
| `schedule` | Must equal `manual`. | No runtime consumer; validation guardrail only. |
| `source_activation` | Must equal `validated_and_user_approved_only`. | No runtime consumer; validation guardrail only. |

## Registry files

`people.yaml`, `sources.yaml`, `projects.yaml`, and `discovery.yaml` share the
registry schema. `validate_bundle` applies `schemas/registry.schema.json` to
each. Their root requires `schema_version: 1` and `entries`. Each entry
requires `id`, `name`, `verification`, and `enabled`; all other listed fields
are optional and stay absent when omitted.

| Entry field | Validator | Exact consumer by registry / limit |
| --- | --- | --- |
| `schema_version` | `validate_schema`, `const: 1`. | No consumer; validator only. |
| `entries` | `validate_schema`, array at most 2,000. | `channels.resolve_channels` reads people/sources/projects; discovery entries are not converted into plans. `people.coverage` and `people.preset_coverage` (`src/radar/people.py`) read person records; `inventory.reconcile` (`src/radar/inventory.py`) audits all four. |
| `id` | `validate_schema`, unique per file in `validate_bundle`. | `channels.resolve_channels` uses person/source/project IDs in plan IDs and `registry:id` associations. `channels.validate_channels` validates references. `discovery` IDs are catalog/audit IDs only. |
| `name` | `validate_schema`, non-empty and at most 200 characters. | `people.coverage` (`src/radar/people.py`) returns person names; `inventory._record` (`src/radar/inventory.py`) preserves identity name. No source/project/discovery name-to-plan behavior found. |
| `verification` | `validate_schema` enum; `enabled: true` requires `verified`. | `inventory._record` records seed verification. No `channels.resolve_channels` filter uses it; it does not approve a plan. |
| `enabled` | `validate_schema` boolean. | `coverage.audit_coverage` (`src/radar/coverage.py`) requires shipped seed entries remain false; `discovery.validate_candidate` (`src/radar/discovery.py`) requires proposed candidates remain disabled. `channels.resolve_channels` does not use it as an approval gate. |
| `url` | `validate_schema` URI; canonical identity duplicate check in `validate_bundle`. | Sources/projects/discovery: `config._seed_identity` and `inventory._identity` use it for identity audit. It does not alone create a plan. |
| `profile_url` | Optional URI; people identity duplicate check in `validate_bundle`. | People: `config._seed_identity`, `inventory._identity`, and `discovery.merge_candidates` use it for identity comparison; no endpoint is inferred from it. |
| `x_handle` | Optional handle pattern. | People: `config._seed_identity`, `inventory._identity`, and `discovery.merge_candidates` use it for identity. Channel derivation requires a declared supported `channels` item; handle alone is inert. |
| `kind` | Optional schema enum. | Sources: `channels.resolve_channels` selects supported HN, GitHub releases, Reddit, X, or feed branches. Projects: it must be `github_repository` or `project_candidate` for repository release derivation. Discovery: `people.preset_coverage`/`inventory._record` classify directory/search/profile types; no collection plan is made. People: used only inside nested `channels[].kind`. |
| `category` | Optional string. | People: `config._seed_identity` and `inventory._identity` preserve/check identity category. No collection-plan consumer found. |
| `priority` | Optional string. | People and sources: `channels.resolve_channels` copies it to generated candidate plans. Projects: same for derived release plans. Any other use is inventory reporting in `inventory._record`. Discovery has no planner consumer. |
| `activity_evidence` | Optional list of objects; each object has only the fields below. | `inventory._record` carries the list into people audit output; no request or approval effect. |
| `activity_evidence[].url` | Required URI in each evidence object. | `inventory._record` includes it among evidence URLs; otherwise preserved as evidence metadata. |
| `activity_evidence[].date` | Optional string or null, at most 100 characters. | Preserved in inventory activity evidence; no request or approval effect. |
| `activity_evidence[].checked_on` | Optional string, at most 100 characters. | Preserved in inventory activity evidence; no request or approval effect. |
| `activity_evidence[].description` | Optional string, at most 2,000 characters. | Preserved in inventory activity evidence; no request or approval effect. |
| `activity_evidence[].evidence_kind` | Optional string, at most 100 characters. | Preserved in inventory activity evidence; no request or approval effect. |
| `activity_evidence[].notes` | Optional string, at most 2,000 characters. | Preserved in inventory activity evidence; no request or approval effect. |
| `channels` | Optional nested list (schema validates item shape). | People: `channels.resolve_channels` reads supported feed `kind`, `url`, and `collection_endpoint` to derive a policy-unknown candidate. Nested `verification`, `enabled`, and `notes` have no planner consumer. Other registry types: no consumer found. |
| `collection_endpoint` | Optional URI or null. | Sources: `channels.resolve_channels` uses it with supported `kind` to derive a candidate. Discovery: no planner use. People: only nested `channels[].collection_endpoint` is read. Projects: repository, not this field, drives release derivation. |
| `notes` | Optional string, at most 4,000 characters. | No collection-plan consumer found; preserved as record metadata. |
| `repository` | Optional string. | Sources: used by `channels.resolve_channels` for `github_releases`; projects: used for `github_repository`/`project_candidate` release derivation. People/discovery: no planner consumer found. |
| `usage` | Optional string. | No runtime consumer found. |

## Bundled `identity-baseline.json`

`validate_bundle` requires this file only for the bundled `ai-engineering`
radar when seed validation is enabled. `_validate_seed_manifest` in
`src/radar/config.py` checks its exact root shape: `schema_version` (integer
`1`), fixed `provenance`, `records`, and optional `migrations`. The shipped
file includes all four fields. Other root keys are rejected.

| Field | Required shape and validation | Consumer or limit |
| --- | --- | --- |
| `schema_version` | Required exact integer `1`. | `_validate_seed_manifest`; no runtime selection effect. |
| `provenance` | Required exact pinned text. | `_validate_seed_manifest` checks it; `inventory.reconcile` reports it as `baseline_provenance`. |
| `records` | Required list with independent canonical digest and exact counts: 92 people, 73 sources, 32 projects, 9 discovery. Each record requires exactly `baseline_id`, `registry`, `category`, `original_name`, `original_handle`, `original_url`. | `_validate_seed_manifest` checks shape/counts/digest and, in normal preset validation, compares each effective current identity's name, handle/URL, and category. `inventory.reconcile` uses these original records as the reconciliation baseline. |
| `records[].baseline_id` | Required `registry:id`; unique across original records. Registry must be people, sources, projects, or discovery. | Keys lineage and inventory reconciliation; seed IDs remain unchanged in original records. |
| `records[].registry` | Required registry name; determines the expected registry and field mapping. | `_validate_seed_manifest` checks per-registry counts and resolves the current entry. |
| `records[].category` | Required original category/kind value. | `_validate_seed_manifest` checks current `people.category` or other-registry `kind`; `inventory._record` reports topical relevance. |
| `records[].original_name` | Required original display name. | `_validate_seed_manifest` detects unreviewed name changes; `inventory._original_identity` reconstructs original identity. |
| `records[].original_handle` | Required original X handle or null. | `_validate_seed_manifest` checks the current people handle and reconstructs its X profile URL; `inventory._original_identity` preserves it. |
| `records[].original_url` | Required original URL or null. | `_validate_seed_manifest` compares the current profile/source/project/discovery URL where applicable; `inventory._original_identity` reconstructs the original identity. |
| `migrations` | Optional list; if present, its canonical digest must equal the separately pinned reviewed list. The checked-in list is currently empty. | `_validate_seed_manifest` validates each migration and emits CLI lineage metadata separately. It is not copied into the saved radar bundle. |
| `migrations[].baseline_id` | Required original `registry:id`; one migration per original ID. | `_validate_seed_manifest` resolves the immutable source; `Application.import_preset` and bundled startup use it to remove/migrate the obsolete ID; `inventory.reconcile` maps it to the authorized current ID. |
| `migrations[].current_id` | Required valid ID in the same registry; effective destinations must be unique; chains/cycles are rejected. | `_validate_seed_manifest` requires a target record and prevents collision with unchanged baseline IDs. `Application.import_preset` and startup apply the ID mapping. |
| `migrations[].identity` | Required exact object with `name`, `x_handle`, `url`, `category`, matching the current target. URLs must be canonical. | `_validate_seed_manifest` checks the target fields; CLI validation reports both original and current identities. |
| `migrations[].reason` | Required non-empty text, at most 2,000 characters. | Preserved in migration validation output and `inventory.reconcile` audit output; it does not itself authorize collection. |
| `migrations[].checked_on` | Required ISO date text. | `_validate_seed_manifest` checks it; inventory uses it as correction verification date. |
| `migrations[].evidence_urls` | Required non-empty list of unique canonical URLs. | `_validate_seed_manifest` checks it; `inventory.reconcile` records evidence for the identity correction. Evidence does not approve a channel. |

`validate_bundle(..., include_seed_migrations=True)` returns migration metadata
as a separate value. `radar preset validate` (`src/radar/cli.py`) displays that
lineage; `Application.import_preset` applies mappings when replacing an existing
radar; bundled startup applies only the pinned reviewed mappings to an older
bundled database. `inventory.reconcile` reads the manifest once and passes the
same bytes to `_validate_seed_manifest` before using its authenticated mappings.
The manifest is not embedded as migration metadata in the user radar's saved
bundle. `Application.export` includes the baseline file only when exporting the
`ai-engineering` radar; it writes the checked-in manifest bytes.

## `channels.json`

The root requires integer `schema_version: 1` and `entries` (at most 2,000).
Each row is validated by `channels.validate_channels` in
`src/radar/channels.py`.
Required row fields: `id`, `endpoint`, `record_ids`, `author_record_ids`,
`adapter_id`, `access`, `auth_required`, `policy_evidence`, `identity_evidence`,
`priority`, `minimum_poll_seconds`, and `rotation_group`. Optional fields are
`fixture_tested`, `article_paths`, and `article_policy_evidence`.

| Field | Validator | Exact consumer or limit |
| --- | --- | --- |
| `schema_version` | `channels.validate_channels`, exact integer `1`. | No runtime consumer. Root errors are reported as `channels.schema_version: ...` and wrapped with the selected file path. |
| `id` | `channels.validate_channels`, unique within document. | `channels.resolve_channels`, `scheduler.collection_readiness`, and `Collector.approve` (`src/radar/channels.py`, `src/radar/scheduler.py`, `src/radar/collect.py`) use it as plan and approval key. |
| `endpoint` | `channels.validate_channels`, exact canonical HTTPS URL and hostname checks. | `channels.resolve_channels` builds the plan; adapter dispatch in `collect.Collector` (`src/radar/collect.py`) handles supported adapters. URL validation alone does not qualify an endpoint. |
| `adapter_id` | `channels.validate_channels` checks its identifier; runtime support is separate. | `channels.resolve_channels` marks recognized mechanisms wired; `collect.Collector` dispatches supported adapters. |
| `record_ids` | `channels.validate_channels` requires existing unique associations. | `channels.resolve_channels`, `scheduler` and inventory preserve catalog linkage/provenance. |
| `author_record_ids` | `channels.validate_channels` requires subset of person IDs and evidence for authors. | `people.review` and `people.coverage` (`src/radar/people.py`) use author associations to scope and attribute author-channel coverage; `channels.publication_channel` does not read this field. It does not establish identity truth by itself. |
| `access` | `channels.validate_channels` enum. | `channels.policy_state`, `channels.resolve_channels`, and `collect.Collector` gate eligibility/requests. Blocked states stay blocked as applicable. |
| `auth_required` | `channels.validate_channels` boolean or null. | `channels.policy_state` and `collect.Collector` participate in policy gates. |
| `policy_evidence` | `channels.validate_channels` requires canonical evidence URLs and requires nonempty evidence for public/authorized states. | Carried by plans and reviewed by qualification/inventory paths; presence alone is not qualification. |
| `identity_evidence` | `channels.validate_channels` requires canonical URLs; author associations require it. | Preserved in plan and inventory provenance. It does not independently approve an author. |
| `priority` | `channels.validate_channels` enum: `core`, `secondary`, `discovery`. | `scheduler` uses it for selection ordering; `Application.run` forwards the plan. |
| `minimum_poll_seconds` | `channels.validate_channels`, integer 21,600–31,536,000. | `scheduler.collection_readiness` and scheduling helpers enforce polling/backoff floor. |
| `rotation_group` | `channels.validate_channels` identifier. | `scheduler.collect_selected` (`src/radar/scheduler.py`) returns it as coverage metadata; `inventory._record` (`src/radar/inventory.py`) carries it into coverage audit output. The current scheduler does not use it to group selection. |
| `fixture_tested` | Optional boolean, validated by `channels.validate_channels`. | `inventory._channel_index` (`src/radar/inventory.py`) reports fixture evidence; omission reads as false. It does not mean live-verified or approved. |
| `article_paths` | Optional; if either linked-publication field is present, both must satisfy checks in `channels.validate_channels`. | `publications.scope_allows`, `publications.collect_linked`, and `people.review` (`src/radar/publications.py`, `src/radar/people.py`) constrain linked-article scope. |
| `article_policy_evidence` | Optional paired canonical URL list, checked by `channels.validate_channels`. | `publications.scope_allows` (`src/radar/publications.py`) requires it for linked-article access; evidence does not grant collection approval. |

## `report.md`

The file is UTF-8 Markdown, at most 20,000 characters. `config.validate_bundle`
checks its size and decodes UTF-8; there is no separate Markdown schema. The
loader stores its text as `report_template`; `Application.run` in
`src/radar/app.py` and the digest path in `articles.prepare` (`src/radar/articles.py`)
pass it to `inference.summarize_with_evidence` (`src/radar/inference.py`) as
guidance. It does not replace endpoint,
publication, or approval policy, and no Markdown heading or phrase activates a
channel. Omission is invalid for a preset; exports use `report.md` unless the
declared `files.report` basename selects another `.md` file.

## Compatibility, defaults, and errors

- Only schema version 1 is supported. `validate_schema` implements the subset
  of JSON Schema keywords used by the checked-in schemas; it is not a general
  YAML or JSON Schema engine. The `.yaml` files are parsed as JSON-compatible
  YAML by `parse_json`.
- `radar.yaml` and registry objects set `additionalProperties: false` at the
  root and entry levels. Unknown keys fail validation. `channels.json` has an
  exact root key set and allows only its required row keys plus the three
  documented optional keys. Unknown channel keys fail validation.
- Required schema properties must be present. Optional registry properties
  are not synthesized. Code has local fallbacks for generated plans and export
  behavior, but these do not make required preset schema fields optional. One
  saved-database compatibility case is separate: bundled startup restores a
  missing `radar.files.channels` mapping before validating the older saved row.
- `validate_schema` includes the file path and field path for missing,
  unexpected, type, fixed-value, and range errors. Seed-manifest errors include
  its path; some remain file-level (for example, a digest mismatch), while
  nested migration validation identifies the affected field. Channel row
  validation reports `entries[index]`, includes `(id=...)` only for valid,
  bounded, non-token-like channel IDs, and names the failing field;
  `validate_bundle` wraps that message with the selected channel file path.
  Channel document/root errors have a
  `channels.<field>` path but no row ID. Malformed JSON and filesystem errors
  remain file-level because no row can be identified. Checked examples:
  `test_bundle_schema_errors_identify_the_file_and_field` covers a radar field;
  `test_channel_validation_errors_include_file_row_id_and_field` covers a
  missing field, bad endpoint, policy range, and dangling association with file,
  row, ID, and field; `test_channel_reference_errors_name_the_bundle_file`
  asserts the wrapped association path. `test_channel_diagnostics_do_not_echo_untrusted_values`
  verifies invalid IDs, unknown keys, URLs, and references do not get copied
  into error text. `test_bundle_loader_error_and_optional_default_matrix` covers
  malformed registry/channel documents, missing required fields,
  missing/symlinked registry files, a missing report file, unchanged bundle
  bytes after failure, and absent optional-field behavior. Unexpected bundle files and report-template read, decode,
  and size errors identify the selected path; seed-record and migration digest
  errors identify their manifest component.
  `read_file` rejects symlinks, non-regular files, and files over 2 MiB; preset
  file names must be basenames within the bundle directory.
- `report.md` has no default for preset validation. Export chooses its declared
  `.md` basename; omitted optional registry fields remain omitted on import.
- Error formatting differs by validator: `validate_schema` reports a file plus
  field path; `validate_channels` reports a channel error wrapped with its
  selected file path; filesystem checks can report unsafe, missing, or
  unexpected files before field validation.

## Checked fixture paths

The current focused examples are
`test_non_ai_bundle_plans_project_and_source_channels_with_inert_discovery`,
`test_imported_custom_person_feed_stays_unqualified_and_unapproved`, and
`test_custom_file_mapping_survives_import_export_and_reloads` in
`tests/test_dynamic_runtime.py`. They cover selected fields and paths only; they
do not prove consumption or custom-subject support for every field above.
