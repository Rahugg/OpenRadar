# Specify recoverable first run and deployment targets

## Intent
Define a clear, resumable first-run path for non-developers and separate native and Docker release targets with honest verification gates.

## Scope
Git/archive installation, `./run`, model choice/download, Telegram pairing, local data, updates/recovery, extractive/cloud choices, native operation, Docker/Compose persistence and credential/image boundaries.

## Approach
Native is the first verified path. Docker is a separate target-state deliverable gated on native completion, official-document research, and its own build/runtime/security evidence. Shared source, schema and lock are mandatory, but no mode/platform capability is claimed verified before evidence exists. No public image or repository publication is authorized by this change.
