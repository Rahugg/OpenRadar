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

Check the dated access summary in [`docs/source-coverage.md`](../../docs/source-coverage.md). A successful qualification means that bounded public text was received on that date; it does not guarantee current uptime, full article bodies, or exhaustive coverage.
