# Generalize radar presets

## Intent
Make OpenRadar reusable for user-selected subjects while preserving the exact
AI Engineering seed and making every declared preset file have a validated,
observable runtime role.

## Scope
Define the bundle schema, defaults, stable IDs, seed manifest, cross-file
references, compatibility and runtime-consumption contract for `radar.yaml`,
`people.yaml`, `sources.yaml`, `projects.yaml`, `discovery.yaml`,
`channels.json`, and `report.md`. Preserve the immutable baseline of 92 people,
73 source records, 32 projects, and 9 discovery records. Keep discovery inert
until exact-plan review and approval. No preset expansion/research is part of
this change.

## Approach
Audit loader and all consumers before changing schemas. Publish a versioned
manifest of original seed identities and canonical identity keys. Define which
files/fields are required, defaults, validation errors, cross-file links, and
compatibility behavior. Use offline AI and non-AI fixtures to prove each file
changes its intended runtime behavior. Reject partial/hard-coded fallback.
