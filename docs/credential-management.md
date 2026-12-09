# Credentials and private data

Obtain provider keys and Telegram bot tokens from their official provider. Do
not paste secrets into chat, shell arguments, presets, reports, or example
files. OpenRadar does not automatically read a repository `.env` file or
execute shell configuration.

## Provider credentials

The CLI supports `radar credential connect PROVIDER`, `status`, and
`disconnect`. Supported providers are `openai`, `anthropic`, `gemini`,
`openrouter`, and `telegram`.

- On macOS, the default interactive flow stores a credential in the user's
  Keychain when the Keychain backend is available.
- Otherwise, interactive input is hidden and session-only. A non-interactive
  command fails unless a credential source is explicitly selected.
- `--from-env` reads only the provider's documented variable. Environment
  values may be visible to other processes running as the same user. When set,
  a present environment value takes precedence over session and Keychain values.
- `--secret-file PATH` reads a user-selected single-line file. The file must
  be a regular file owned by the current user, have no group/other permissions,
  contain at most 8192 bytes, and not be a symlink. The secret-file value is
  kept in process memory; this option does not copy it to Keychain. An explicit
  path takes precedence over session and Keychain credentials for that operation.

Examples:

```sh
radar credential connect openai
radar credential connect openai --from-env
radar credential connect openai --secret-file /private/path/openai-key
radar credential status --from-env
radar credential disconnect openai
```

`disconnect` clears the in-memory value and attempts to remove the matching
Keychain item. If Keychain deletion cannot be confirmed, the command reports
that result. It does not delete a user-selected secret file, revoke a remote
key, or guarantee secure erasure from storage. Revoke or rotate exposed keys
with the provider. `radar backup` creates a private SQLite backup; it does not
back up Keychain items, environment variables, or the separate Telegram token
file.

## Cloud inference

Cloud inference is off until explicitly selected and activated. Before cloud
activation, OpenRadar identifies the provider and endpoint, the selected
source titles, excerpts, URLs, publication/author metadata and report
instructions that may be sent, and possible API charges. Activation requires
explicit privacy/cost acceptance and uses local request and estimated-spend
limits. These estimates do not guarantee the provider's bill. A local model
failure does not switch to a cloud provider.

## Telegram

Telegram credentials are separate from cloud-provider keys. Use
`radar bot-setup` to pair a private chat with a bot using the one-time pairing
flow. The bot uses the paired chat/user allowlist. You can provide a token
explicitly with `--from-env`, `--secret-file`, or the explicit private
`--env-file` option; no checkout `.env` is loaded automatically. Pairing stores
the token in a private local file. `radar bot-reset --yes` removes local
pairing and token-file state. `radar credential disconnect telegram` also
attempts Keychain removal when the token was stored there. These local actions
do not revoke a BotFather token; revoke or rotate it with Telegram if needed.

## Retention and removal

OpenRadar stores local databases, reports, pairing data, and configuration in
its private application data directory. File permissions and SQLite backups
do not provide encryption at rest. Uninstalling the application does not
automatically remove this data. Remove the data directory, any explicitly
selected secret files, and provider-side credentials separately. Filesystem
and storage-device behavior does not guarantee secure deletion.
