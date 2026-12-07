# Preset field map

This map follows the version-1 schemas and current Python consumers. Preset
loading starts at `radar.config.validate_bundle`: it reads JSON-compatible
YAML/JSON with `read_file`/`parse_json`, validates `radar.yaml` and registry
files with `validate_schema`, checks channels with
`radar.channels.validate_channels`, then validates the saved bundle. Paths
below name the consumer functions found in this checkout. This is a code-path
map, not a promise that every field has a distinct runtime effect or that
arbitrary subjects are supported.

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
| `files.channels` | Required; basename and `.json` pattern. | `validate_bundle` loads it; `Application.select_channels` and `Application.export` (`src/radar/app.py`) use or write it. |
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
| `activity_evidence` | Optional list of evidence objects. | `inventory._record` carries it into people audit output; no request or approval effect. |
| `channels` | Optional nested list (schema validates item shape). | People: `channels.resolve_channels` reads supported feed `kind`, `url`, and `collection_endpoint` to derive a policy-unknown candidate. Nested `verification`, `enabled`, and `notes` have no planner consumer. Other registry types: no consumer found. |
| `collection_endpoint` | Optional URI or null. | Sources: `channels.resolve_channels` uses it with supported `kind` to derive a candidate. Discovery: no planner use. People: only nested `channels[].collection_endpoint` is read. Projects: repository, not this field, drives release derivation. |
| `notes` | Optional string, at most 4,000 characters. | No collection-plan consumer found; preserved as record metadata. |
| `repository` | Optional string. | Sources: used by `channels.resolve_channels` for `github_releases`; projects: used for `github_repository`/`project_candidate` release derivation. People/discovery: no planner consumer found. |
| `usage` | Optional string. | No runtime consumer found. |

## `channels.json`

The root requires integer `schema_version: 1` and `entries` (at most 2,000).
Each row is validated by `channels.validate_channels` in
`src/radar/channels.py`.
Required row fields: `id`, `endpoint`, `record_ids`, `author_record_ids`,
`adapter_id`, `access`, `auth_required`, `policy_evidence`, `identity_evidence`,
`priority`, `minimum_poll_seconds`, and `rotation_group`. Optional fields are
`fixture_tested`, `article_paths`, and `article_policy_evidence`.

| Field | Validator | Exact consumer or limit |
| --- | --- |
| `schema_version` | `channels.validate_channels`, exact integer `1`. | No runtime consumer. |
| `id` | `channels.validate_channels`, unique within document. | `channels.resolve_channels`, `scheduler.collection_readiness`, and `Collector.approve` (`src/radar/channels.py`, `src/radar/scheduler.py`, `src/radar/collect.py`) use it as plan and approval key. |
| `endpoint` | `channels.validate_channels`, exact canonical HTTPS URL and hostname checks. | `channels.resolve_channels` builds the plan; adapter dispatch in `collect.Collector` (`src/radar/collect.py`) handles supported adapters. URL validation alone does not qualify an endpoint. |
| `adapter_id` | `channels.validate_channels` checks its identifier; runtime support is separate. | `channels.resolve_channels` marks recognized mechanisms wired; `collect.Collector` dispatches supported adapters. |
| `record_ids` | `channels.validate_channels` requires existing unique associations. | `channels.resolve_channels`, `scheduler` and inventory preserve catalog linkage/provenance. |
| `author_record_ids` | `channels.validate_channels` requires subset of person IDs and evidence for authors. | `channels.publication_channel`, `people.review`, and `people.coverage` (`src/radar/channels.py`, `src/radar/people.py`) use author scope; it does not establish identity truth by itself. |
| `access` | `channels.validate_channels` enum. | `channels.policy_state`, `channels.resolve_channels`, and `collect.Collector` gate eligibility/requests. Blocked states stay blocked as applicable. |
| `auth_required` | `channels.validate_channels` boolean or null. | `channels.policy_state` and `collect.Collector` participate in policy gates. |
| `policy_evidence` | `channels.validate_channels` requires canonical evidence URLs and requires nonempty evidence for public/authorized states. | Carried by plans and reviewed by qualification/inventory paths; presence alone is not qualification. |
| `identity_evidence` | `channels.validate_channels` requires canonical URLs; author associations require it. | Preserved in plan and inventory provenance. It does not independently approve an author. |
| `priority` | `channels.validate_channels` enum: `core`, `secondary`, `discovery`. | `scheduler` uses it for selection ordering; `Application.run` forwards the plan. |
| `minimum_poll_seconds` | `channels.validate_channels`, integer 21,600–31,536,000. | `scheduler.collection_readiness` and scheduling helpers enforce polling/backoff floor. |
| `rotation_group` | `channels.validate_channels` identifier. | `scheduler` groups plans for rotation. |
| `fixture_tested` | Optional boolean, validated by `channels.validate_channels`. | `inventory._channel_index` (`src/radar/inventory.py`) reports fixture evidence; omission reads as false. It does not mean live-verified or approved. |
| `article_paths` | Optional; if either linked-publication field is present, both must satisfy checks in `channels.validate_channels`. | `publications.scope_allows`, `publications.collect_linked`, and `people.review` (`src/radar/publications.py`, `src/radar/people.py`) constrain linked-article scope. |
| `article_policy_evidence` | Optional paired canonical URL list, checked by `channels.validate_channels`. | `publications.scope_allows` (`src/radar/publications.py`) requires it for linked-article access; evidence does not grant collection approval. |

## `report.md`

The file is UTF-8 Markdown, at most 20,000 characters. `config.validate_bundle`
checks its size and decodes UTF-8; there is no separate Markdown schema. The
loader stores its text as `report_template`; `Application.run` in
`src/radar/app.py` passes it to `inference.summarize_with_evidence`
(`src/radar/inference.py`) as guidance. It does not replace endpoint,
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
  unexpected, type, fixed-value, and range errors. `validate_bundle` prefixes
  channel parse/validation errors with the selected channels file. `read_file`
  rejects symlinks, non-regular files, and files over 2 MiB; preset file names
  must be basenames within the bundle directory.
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
