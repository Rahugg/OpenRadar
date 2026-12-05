# Keep runtime independent of development agents

## Intent
Make OpenRadar fully usable without coding-agent products while defining safe, reviewable contracts for optional development-time skills and agents.

## Scope
Runtime dependency and install boundaries; the nine repository skills; agent-assisted research, implementation and review; evidence and preset/source approval workflow.

## Approach
Python runtime uses only its locked application dependencies and declarative, validated presets. Development agents and skills may help propose work, but their output is untrusted and has no runtime privilege. A maintainer reviews evidence, schema and diffs before changes affect maintained presets or runtime behavior. This change defines target behavior; it does not install agent products or create runtime agents.
