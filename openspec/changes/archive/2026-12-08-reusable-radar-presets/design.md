# Design: Generalize radar presets

Treat the preset as one versioned declarative bundle with a validator shared by
import, selection, and runtime load. Required/optional status and defaults
must be explicit per field; invalid/missing required input fails with a path,
record ID, and field. Unknown fields follow a documented version policy.
Cross-file references use stable IDs, not display names or array positions.

Store a version-controlled immutable manifest for the 206 original records,
with a stable identity key and URL evidence where applicable. Preserve source
URL fragments in the manifest when they identify a specific page section, but
compare URLs through `canonical_url`; people identity URLs derive from the
pinned handle when present. A missing URL is allowed only when the source
record has no URL evidence. Seed removal, identity substitution, or canonical
URL replacement requires a reviewed migration record preserving lineage.

Define and prove the consumer map: radar policy -> relevance/categories;
people/sources -> identity, source roles and coverage attribution; projects ->
project matching; discovery -> inert research inputs; channels -> exact plans
linked to catalog IDs; report -> editorial contract. A synthetic non-AI fixture
must exercise every mapping. Catalog entities do not imply runtime channels;
only the shared qualification/approval flow admits a plan.

Likely areas: `presets/`, `src/radar/config.py`, `inventory.py`, `people.py`,
`channels.py`, validators and offline fixtures. Do not modify source admission
rules here; reference `qualified-free-coverage` for that state machine.
