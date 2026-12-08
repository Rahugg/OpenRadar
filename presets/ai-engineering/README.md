# AI Engineering preset

This declarative preset configures the first OpenRadar topic: AI tools and industry, research, security, and practical engineering methods.

## Catalog and working channels

The expanded catalog has 234 records: 101 people, 92 sources, 32 projects and 9 discovery resources. It preserves the original 206-entry baseline: 92 people/candidates, 73 sources, 32 projects and 9 discovery directories. Catalog records are research references, not a promise that each person or publisher has an accessible collection endpoint.

`channels.json` and reviewed person/source mappings describe supported collection plans. Only exact channels with a successful, substantive, dated, free public collection qualification enter the bundled daily set. `./run` approves those current reviewed channels, except for manual disables. The dated working set currently contains 29 channels; access can change and one failed run does not prove permanent failure.

Source adapters do not scrape X/Reddit, log in, bypass paywalls or use paid search APIs. A project/repository profile is not treated as a person's publication channel. Discovery directories are never automatically crawled or activated.

## Files

- `radar.yaml` — topics, report windows and exclusions.
- `people.yaml` — people and their publication-channel references.
- `sources.yaml` — publications, communities and research references.
- `projects.yaml` — tools and project references; not a release-news subscription list.
- `discovery.yaml` — directories for human review, not collection endpoints.
- `channels.json` — reviewed collector plans and endpoint details.
- `report.md` — editorial guidance for the Russian issue.

## Bundle validation

Preset format is schema version 1. `radar.yaml`, the four registry YAML files,
the mapped channels file, and the mapped report file are required. Omitted
optional registry fields stay absent; the loader does not invent values.
Unknown files and fields fail validation. Errors identify the source file and
field. See the [preset bundle guide](../../docs/presets.md) for file roles and
import behavior.

Validate before importing or selecting a preset:

```sh
uv run --locked radar preset validate presets/ai-engineering
```

`identity-baseline.json` is the pinned 92/73/32/9 seed identity manifest.
Runtime validation checks its digest and every seed identity against the
catalog. Changes require a reviewed migration. Catalog records and discovered
references do not grant collection approval.

Check the dated access summary in [`docs/source-coverage.md`](../../docs/source-coverage.md). A successful qualification means that bounded public text was received on that date; it does not guarantee current uptime, full article bodies, or exhaustive coverage.
