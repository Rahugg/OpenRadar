# Credentials and provider consent

Obtain credentials directly from the provider. Do not send secrets to Codex/chat, put them in the repository, or place them in command arguments.

## Telegram

`uv run --locked radar bot-setup` asks for the bot token with hidden input, verifies the bot, then waits for a one-time code sent from a private chat. OpenRadar stores the token and paired user/chat IDs in owner-only files in the local data directory. These files are plaintext, not an encrypted vault. `uv run --locked radar bot-reset` removes the local pairing; revoke or rotate the token separately with BotFather.

## Optional AI credentials

Connect an optional provider credential:

```sh
uv run --locked radar credential connect openai
uv run --locked radar credential status
```

When the macOS Keychain backend is available, the default backend is the user's Keychain. If it is unavailable, interactive entry is session-only. On other systems, interactive entry is also session-only unless the operator selects a protected secret file or environment variable. Secret files must be regular files owned by the current user with mode `0600` or stricter. Environment values may be visible to other same-user processes. Disconnecting clears local credentials; it does not revoke the key at the provider.

Connecting a key does not activate cloud inference. Activation requires an explicit privacy/cost acknowledgment:

```sh
uv run --locked radar provider activate openai --accept-privacy-cost
```

Before cloud activation, the consent prompt identifies the provider's exact HTTPS endpoint, states that bounded selected source excerpts will be sent, and warns that provider API costs may apply. Current endpoints are OpenAI `https://api.openai.com/v1/responses`, Anthropic `https://api.anthropic.com/v1/messages`, Gemini `https://generativelanguage.googleapis.com/v1beta/interactions`, and OpenRouter `https://openrouter.ai/api/v1/chat/completions`. Gemini support is experimental. Default local limits are three requests per run, 20 per day and estimated-cost tracking of $0.50 per day; estimates are not billing caps. A failed local model does not fall back to cloud. Background startup requires explicit `--allow-cloud` as well as an activated provider.

Use `uv run --locked radar provider deactivate` to disable a provider. Use `uv run --locked radar credential disconnect PROVIDER` to clear a stored key. Provider-side rotation/revocation must be done through that provider.

Public source requests still contact those sites. Telegram delivery sends the selected report text and source links to the paired chat. The local SQLite database and reports are not encrypted by OpenRadar; see [installation](installation.md) for data location and backups.
