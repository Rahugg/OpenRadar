# Runtime boundary

OpenRadar runtime uses Python and locked application dependencies. It does not
look up coding agents, MCP servers, or repository skills. Users can run the CLI
and fixture workflows without Codex, Copilot, Claude Code, or an `AGENTS.md`
configuration. Optional development instructions under `.agents/skills/` are
not runtime inputs.

Runtime subprocesses have two reviewed purposes:

- `src/radar/net.py` launches the current Python interpreter in isolated mode
  with an empty environment to resolve DNS under a hard timeout. This helper
  does not run a shell or load application configuration.
- `src/radar/inference.py` starts the explicitly selected local Ollama server
  and, after user consent, downloads one of the allowlisted local model tags.
  It uses a bounded argument vector, a reduced environment, no shell, and
  loopback-only service settings.

The `./run` launcher checks for `uv`, syncs the lockfile, and then starts
OpenRadar. No coding-agent executable is part of this path. `radar doctor`
reports optional `uv` and Ollama availability without requiring either agent
tools or a skills directory.

Source and dependency changes still require maintainer review. A model, source,
or development-agent output cannot itself run commands or approve sources.
