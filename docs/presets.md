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

The bundled `ai-engineering` preset also requires `identity-baseline.json`.
That versioned manifest pins the original 92 people, 73 sources, 32 projects
and 9 discovery records. Additions remain outside that baseline. Changing or
removing a pinned identity requires a separately reviewed migration; there is
no automatic migration path.

## Validate and import

Validate before import:

```sh
uv run --locked radar preset validate PATH
```

Preview the import against an existing radar, then import it explicitly:

```sh
uv run --locked radar preset import PATH --preview --data-dir DATA_DIR
uv run --locked radar preset import PATH --data-dir DATA_DIR
```

Validation and import do not approve collection. A channel can be collected
only after it passes the applicable exact-plan qualification and approval
flow. Discovery, people and source catalog records alone never activate a
network request. When replacing an existing radar, user overrides are kept
and newly added registry records remain disabled.

The bundle schema describes topic and registry metadata, but it does not prove
that every application feature has been generalized to arbitrary subjects.
Use the bundled preset for production workflows until a custom-subject runtime
fixture and its supported behavior are documented.
