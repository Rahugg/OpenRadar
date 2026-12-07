# Preset field map

This map follows the version-1 schemas and current Python consumers. The radar
and registry files use `schemas/radar.schema.json` and
`schemas/registry.schema.json`; `channels.json` is checked by
`radar.channels.validate_channels`; `report.md` is checked by the bundle loader
and passed as report guidance. This is a code-path map, not a promise that every
field has a distinct runtime effect or that arbitrary subjects are supported.

## `radar.yaml`

Every field below is required by the radar schema unless marked optional.

| Field | Validation | Runtime use or limit |
| --- | --- | --- |
| `schema_version` | Must equal integer `1`. | Validation only; selects no alternate runtime. |
| `id` | Lowercase letters, digits, hyphens. | Database radar key and identity. |
| `name` | Non-empty string. | Display label in radar and delivery UI. |
| `description` | String. | Stored descriptive metadata; no collection behavior. |
| `language` | String. | Stored config. Report language is selected by the report command, so this field does not currently select it. |
| `timezone` | String. | Used to format report `as_of` time and delivery time display. |
| `topics` | String array, up to 500 entries. | Combined with keywords by editorial relevance checks. |
| `keywords` | String array, up to 500 entries. | Used for editorial relevance, item ranking, and report rendering. |
| `exclude` | String array, up to 500 entries. | Excludes matching items during editorial and report preparation. |
| `files` | All six basenames required; suffixes checked by schema. | Selects the four registry files, `channels.json`, and `report.md` for loading/export. Missing mapping defaults in some readers do not make a field optional for preset validation. |
| `freshness.primary_hours` | Integer 1–168. | Sets the primary collection window. |
| `freshness.unseen_extension_hours` | Integer 1–168. | Sets the catch-up window. |
| `freshness.weekly_days` | Integer 1–31. | Sets the weekly collection window in days. |
| `report.max_items` | Integer 1–20. | Caps selected report items (also capped by the runtime's fixed limit). |
| `report.experiments` | Boolean. | Accepted by schema; no current consumer found. It does not enable experiment output. |
| `report.content_ideas` | Boolean. | Accepted by schema; no current consumer found. It does not enable content-idea output. |
| `schedule` | Must equal `manual`. | Validation guardrail; no preset-defined schedule is started. |
| `source_activation` | Must equal `validated_and_user_approved_only`. | Validation guardrail; import does not approve or activate a channel. |

## Registry files

`people.yaml`, `sources.yaml`, `projects.yaml`, and `discovery.yaml` share the
registry schema. Their root requires `schema_version: 1` and `entries`. Each
entry requires `id`, `name`, `verification`, and `enabled`; all other listed
fields are optional and stay absent when omitted.

| Entry field | Validation | Runtime use or limit |
| --- | --- | --- |
| `schema_version` | Must equal integer `1`. | Validation only. |
| `entries` | Array, at most 2,000 records. | Supplies records to planning, review, catalog, and snapshot code according to registry type. An entry alone does not grant collection approval. |
| `id` | Registry-local identifier; unique in that file. | Record identity and `registry:id` channel association. |
| `name` | Non-empty, at most 200 characters. | Catalog and channel display metadata. |
| `verification` | Enumerated review state. | Recorded for catalog/review and validation. `enabled: true` additionally requires `verified`; neither value alone bypasses channel policy or approval. |
| `enabled` | Boolean. | Registry review state. It is not a universal collection switch; discovery entries remain inert, and runtime channel gates still apply. |
| `url` / `profile_url` | Optional URI. | Identity/evidence metadata; people use `profile_url`, other records use `url`. A landing-page URL alone does not create a fetch plan. |
| `x_handle` | Optional handle pattern. | Person identity and supported author-channel mapping metadata; does not by itself create an endpoint. |
| `kind` | Optional enumerated kind. | Selects supported source/project planning branches. For discovery records it remains descriptive and does not create a collection plan. Unsupported kinds do not become supported merely by passing schema validation. |
| `category` | Optional string. | Person/category metadata used in catalog and identity reconciliation; no independent fetch plan. |
| `priority` | Optional string. | Passed to a generated plan when the relevant registry branch supports it; otherwise descriptive metadata. |
| `activity_evidence` | Optional structured URLs and notes. | Preserved for evidence and inventory/review output; does not itself authorize requests. |
| `channels` | Optional people-only declaration list by convention. Each item needs `kind` and `url`. | `radar.channels.resolve_channels` recognizes supported feed kinds and a collection endpoint (`collection_endpoint`, or `url` for RSS/Atom). Nested verification, enabled, and notes are metadata; declarations remain policy-unknown until independently qualified and approved. |
| `collection_endpoint` | Optional URI or null. | Used by supported source kinds to derive a candidate plan. Not used to turn discovery directories into collection plans. |
| `notes` | Optional string, at most 4,000 characters. | Preserved metadata; no current collection behavior. |
| `repository` | Optional string. | Used for supported GitHub release plan derivation when paired with a supported source/project kind and valid `owner/name`. |
| `usage` | Optional string. | Preserved metadata; no current runtime consumer found. |

## `channels.json`

The root requires integer `schema_version: 1` and `entries` (at most 2,000).
Each row is validated by `validate_channels` in `src/radar/channels.py`.
Required row fields: `id`, `endpoint`, `record_ids`, `author_record_ids`,
`adapter_id`, `access`, `auth_required`, `policy_evidence`, `identity_evidence`,
`priority`, `minimum_poll_seconds`, and `rotation_group`. Optional fields are
`fixture_tested`, `article_paths`, and `article_policy_evidence`.

| Field(s) | Runtime use or limit |
| --- | --- |
| `schema_version` | Validation only; must be integer `1`. |
| `id` | Stable plan and approval key. |
| `endpoint`, `adapter_id` | Exact endpoint and parser/transport adapter; only wired adapter paths can fetch. An arbitrary valid HTTPS endpoint is not thereby qualified. |
| `record_ids`, `author_record_ids` | Catalog linkage and provenance; author IDs must be a supported subset of person records. |
| `access`, `auth_required` | Policy inputs to eligibility and collection gates. `policy_unknown`, restricted, unavailable, or credential-required states remain blocked as applicable. |
| `policy_evidence`, `identity_evidence` | Canonical evidence URLs validated and carried into review/inventory; evidence presence alone is not qualification. |
| `priority`, `minimum_poll_seconds`, `rotation_group` | Affect scheduling order, polling floor, and grouped selection. Poll interval must be 21,600–31,536,000 seconds. |
| `fixture_tested` | Optional boolean used as inventory evidence status; does not mean live-verified or approved. Omission behaves as false. |
| `article_paths`, `article_policy_evidence` | Optional paired linked-publication scope for supported web-feed adapters; validated and used in publication qualification. Omit both for ordinary channel scope. |

## `report.md`

The file is UTF-8 Markdown, at most 20,000 characters. There is no separate
Markdown schema. The loader stores its text as `report_template` and passes it
to the report summarization prompt as guidance. It does not replace endpoint,
publication, or approval policy, and no Markdown heading or phrase activates a
channel. Omission is invalid for a preset; exports use `report.md` unless the
declared `files.report` basename selects another `.md` file.

## Checked fixture paths

The current focused examples are
`test_non_ai_bundle_plans_project_and_source_channels_with_inert_discovery`,
`test_imported_custom_person_feed_stays_unqualified_and_unapproved`, and
`test_custom_file_mapping_survives_import_export_and_reloads` in
`tests/test_dynamic_runtime.py`. They cover selected fields and paths only; they
do not prove consumption or custom-subject support for every field above.
