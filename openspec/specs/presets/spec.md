# Presets

## Purpose

Define complete declarative radar bundles for non-AI subjects while preserving
the immutable AI Engineering seed and keeping discovery separate from activation.

## Requirements

### Requirement: Load a complete declarative preset
The runtime MUST load the selected preset as one validated bundle. The bundle
contract MUST define required files, schema version, field defaults, unknown
field behavior, cross-file identity/reference rules, and compatibility policy
for `radar.yaml`, `people.yaml`, `sources.yaml`, `projects.yaml`,
`discovery.yaml`, `channels.json`, and `report.md`. A required missing file,
unknown incompatible schema, invalid value, or broken reference MUST fail
closed with a file/record/field-specific diagnostic; it MUST NOT fall back to
hard-coded AI behavior or load only a subset. Defaults MUST be schema
defaults, documented and applied identically by validation and runtime.

#### Scenario: A preset component is invalid
- **GIVEN** a selected preset has a malformed, missing-required, incompatible, or
  cross-file-inconsistent component
- **WHEN** the bundle is validated or loaded
- **THEN** startup MUST identify the file and offending record/field
- **AND** MUST NOT substitute defaults for invalid required data or load a partial
  hard-coded configuration

#### Scenario: Each declared file has runtime effect
- **GIVEN** a valid preset bundle and a change to one declared component
- **WHEN** the runtime validates, plans collection, selects material, and prepares
  editorial policy
- **THEN** `radar.yaml` MUST affect topic/category/relevance policy
- **AND** `people.yaml` and `sources.yaml` MUST contribute catalog identities,
  source roles, and coverage attribution
- **AND** `projects.yaml` MUST contribute project identity and matching metadata
- **AND** `discovery.yaml` MUST contribute only inert discovery inputs
- **AND** `channels.json` MUST define reviewed collection plans and their links to
  catalog records
- **AND** `report.md` MUST supply the editorial contract
- **AND** an offline fixture MUST demonstrate the behavior of every mapping,
  including a non-AI preset with no AI-specific assumptions

#### Scenario: A custom subject preset is selected
- **GIVEN** a valid fixture preset describes a non-AI subject
- **WHEN** the runtime plans and selects material for it
- **THEN** topic and editorial behavior MUST derive from that preset
- **AND** AI-specific assumptions MUST NOT be required

### Requirement: Preserve the immutable seed manifest
The bundled AI Engineering preset MUST retain the exact original seed set of
92 people, 73 source records, 32 projects, and 9 discovery records. The change
MUST provide a versioned, reviewable seed manifest with stable per-record
identity keys and original URL evidence where applicable. URL comparisons MUST
use canonical URL normalization; a source fragment may remain in the evidence
URL, while people identity URLs derive from the pinned handle when present.
Validation MUST compare the current bundle to this manifest, reporting missing,
changed, or duplicate identities. A seed removal, identity reassignment, or
canonical URL replacement MUST fail validation unless a separately reviewed
migration explicitly records the old identity, new identity, reason, and
preserved lineage. Added records MUST NOT alter the seed manifest. Counts MUST
be labeled as catalog records, never channels or articles.

#### Scenario: Preset expansion is proposed
- **GIVEN** new people, sources, projects, or discovery records are added
- **WHEN** the bundle is validated
- **THEN** all manifest seed identities MUST remain present
- **AND** additions MUST be counted separately from the immutable seed baseline
- **AND** duplicate identities and canonical URLs MUST identify both records

#### Scenario: A seed record is intentionally migrated
- **GIVEN** an approved migration declares a seed identity change
- **WHEN** the bundle is validated
- **THEN** the migration MUST preserve the original identity and lineage
- **AND** the validation result MUST identify the reviewed migration
- **AND** any unlisted seed deletion or reassignment MUST fail validation

### Requirement: Keep discovery separate from activation
Discovery resources and discovered candidates MUST remain research inputs until
their exact collection plan passes qualification and the applicable approval
path. Merely appearing in `discovery.yaml`, `people.yaml`, or `sources.yaml`
MUST NOT create an active plan or network request.

#### Scenario: Discovery returns a candidate
- **GIVEN** a discovery resource identifies a new endpoint
- **WHEN** the registry is updated
- **THEN** the endpoint MUST remain a research candidate until exact-plan evidence
  and required approval succeed
