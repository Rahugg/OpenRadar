# Preset bundles

A preset bundle describes a radar's topics, registries, reviewed collection
plans and report guidance. Format version 1 uses JSON-compatible YAML for
`.yaml` files, JSON for `channels.json`, and Markdown for `report.md`. The
loader accepts only declared files and schema fields; unknown fields and
unexpected files fail validation.

## Required files

`radar.yaml` maps each bundle component to a basename in the same directory.
The mapping and files below are required:

| File | Purpose |
| --- | --- |
| `radar.yaml` | Preset identity, topic keywords, exclusions, schedule and report settings. |
| `people.yaml` | Person catalog and reviewed publication-channel references. |
| `sources.yaml` | Publisher, research and community catalog. |
| `projects.yaml` | Project identities and repository metadata. |
| `discovery.yaml` | Inert directories and research leads; these do not create collection plans. |
| `channels.json` | Exact adapter endpoints linked to catalog record IDs. |
| `report.md` | Editorial guidance for generated reports. |

There are no implicit defaults for required bundle files or required schema
fields. Optional registry fields stay absent; validation does not synthesize
values for them. Bundle paths must be plain basenames without directory
traversal. A channel must reference existing record IDs, and duplicate
canonical identity URLs within a registry are rejected with both record IDs.
See the [preset field map](preset-field-map.md) for schema rules, current
consumer paths, and validation-only or inert fields. It records selected
runtime behavior and known limits; it does not claim every schema field is
consumed or that arbitrary subjects are supported.

The bundled `ai-engineering` preset also requires `identity-baseline.json`.
That versioned manifest pins the original 92 people, 73 sources, 32 projects
and 9 discovery records with an independent digest over the original records.
Additions remain outside that baseline. A reviewed identity correction can be
recorded as a manifest migration with the old baseline ID, new same-registry ID,
exact current identity, reason, checked date, and canonical evidence URLs.
Validation preserves the original identity and reports the old/new lineage in
`preset validate` output; it does not add migration metadata to imported radars.
The migration list is separately pinned. On startup, the application applies
only those reviewed mappings to an older bundled `ai-engineering` database;
unreviewed or inferred mappings are never applied. This is not a general preset
schema migration framework.

## Validate and import

Validate before import:

```sh
uv run --locked radar preset validate PATH
```

Preview the import against an existing radar, then import it explicitly:

```sh
uv run --locked radar preset import PATH --preview --data-dir DATA_DIR
uv run --locked radar preset import PATH --replace --data-dir DATA_DIR
```

## Author and select a preset

Start from an exported radar or copy a bundle directory, then give a custom
radar a new `id` and edit its declared files. Keep the required version-1
fields in `radar.yaml`, all four registry files, `channels.json`, and
`report.md`. The `files` map names those files; the names must match the files
on disk. Registry entries require an ID, name, verification state, and enabled
flag. An enabled entry must be marked `verified`. Optional registry values
stay absent when omitted; the loader does not fill them in. Channel declarations
must use exact canonical HTTPS endpoints and refer to existing catalog IDs.

Export an existing radar to a new directory when you want a valid starting
bundle:

```sh
uv run --locked radar preset export ai-engineering PATH --data-dir DATA_DIR
```

After editing, validate and inspect the import preview before importing. Then
list radars and use the custom radar ID explicitly:

```sh
uv run --locked radar preset validate PATH
uv run --locked radar preset import PATH --preview --data-dir DATA_DIR
uv run --locked radar preset import PATH --data-dir DATA_DIR
uv run --locked radar list --data-dir DATA_DIR
uv run --locked radar run RADAR_ID --fixtures --data-dir DATA_DIR
```

For an existing radar ID, import requires `--replace`; preview the proposed
replacement first. Replacement preserves the existing radar's name, keywords,
exclusions, freshness, report settings, timezone, and language. It replaces
the `report.md` template from the imported bundle. For registry records, an
existing record with the same ID is retained wholesale, removed records are
retained, and new records are added disabled. Replacement does not approve
channels. For a reviewed seed migration, replacement removes the obsolete
baseline ID and imports its mapped current record disabled, avoiding two
records for the same identity. Unrelated existing records and radar settings
remain preserved.

Use `source review-preset` to inspect the aggregate preset scope. Its approval
saves registry fingerprints and writes approval rows for the plans in the
aggregate review set that are not excluded. That set is based on publication
qualification and article scope; it can include custom plans whose runtime
policy state is blocked, such as `policy_unknown`, unsupported, or
credential-required plans. A stored approval row does not override the runtime
collection gate: `collect.py` checks policy state and refuses blocked plans.
The separate `source approve` command applies to one exact channel ID and
rejects plans blocked by the runtime public-access policy. It does not establish
publication qualification or subject suitability. Neither path makes a
policy-blocked plan collectable.

For aggregate scope approval:

```sh
uv run --locked radar source review-preset --radar RADAR_ID --data-dir DATA_DIR
uv run --locked radar source approve-preset --radar RADAR_ID --review FINGERPRINT --yes --data-dir DATA_DIR
uv run --locked radar run RADAR_ID --data-dir DATA_DIR
```

For a single exact channel instead, list channel IDs and approve the selected
eligible channel:

```sh
uv run --locked radar source list --radar RADAR_ID --data-dir DATA_DIR
uv run --locked radar source approve SOURCE_ID --radar RADAR_ID --yes --data-dir DATA_DIR
uv run --locked radar run RADAR_ID --data-dir DATA_DIR
```

`--fixtures` generates a synthetic demonstration and does not collect sources.
Run without `--fixtures` only after at least one runtime-collectable channel is
approved;
otherwise the CLI reports `No eligible sources approved` and exits with status
2. Approval does not establish endpoint availability. A valid bundle or
successful import does not establish that arbitrary custom subjects have
complete application support.

Preset and registry schemas are version 1. There is no preset schema migration
command or implicit migration path: update the bundle to the supported schema
and validate it before import. The `ai-engineering` baseline IDs and original
identity keys remain immutable; only explicit, separately reviewed entries in
its pinned migration list can map an original ID to a current same-registry ID.

Validation and import do not approve collection. A channel can be collected
only after it passes the applicable exact-plan qualification and approval
flow. Discovery, people and source catalog records alone never activate a
network request. When replacing an existing radar, user overrides are kept
and newly added registry records remain disabled.

The bundle schema describes topic and registry metadata, but it does not prove
that every application feature has been generalized to arbitrary subjects.
Use the bundled preset for production workflows until a custom-subject runtime
fixture and its supported behavior are documented.
