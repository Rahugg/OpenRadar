# Tasks

- [ ] Specify and verify native `./run` prerequisite/order: `uv` check, locked sync, private data location, local/no-AI choice, model verification/download consent, source approval/coverage, private Telegram pairing and collection start.
- [ ] Verify first-run cancel/resume/retry for missing Ollama/model, declined download, network failure, pairing failure and interrupted setup; no partial secret or unsafe approval state.
- [ ] Specify non-TTY behavior with explicit options and actionable errors; no implicit provider/cloud activation.
- [ ] Verify token hidden entry, one-time private-chat pairing, user/chat allowlist, reset and provider-side rotation/revocation instructions.
- [ ] Verify clean Git and release-archive install on each claimed native platform without IDE or agent tools; record exact host/architecture evidence.
- [ ] Document and verify no-AI/extractive output limitations, local model identity and storage, optional cloud destination/data/cost consent, request bounds and no automatic fallback.
- [ ] Document and verify native update, schema migration recovery, backup/restore, data retention/deletion limitations and troubleshooting.
- [ ] Do not claim Docker parity from native evidence. Research current official Docker/Compose/uv/Ollama docs before container changes and record dated evidence.
- [ ] Build Docker with shared application source/schema/lock; inspect all stages/context/layers for synthetic secret, `.env`, database, report, private config and model-weight canaries.
- [ ] Verify non-root/read-only/limits/capability/network settings, runtime secret mounts and documented admin exposure, persistent volume ownership, SQLite lock/migration/backup and budgets across restart/recreation/upgrade/overlap.
- [ ] Verify Docker bot recreation does not spawn duplicate pollers; test native and container instances do not concurrently share a live DB or Telegram token.
- [ ] Scan dependencies/final image and record digests/tool versions/results; verify ARM64 and AMD64 build/runtime separately, marking emulated or untested targets explicitly.
- [ ] Keep local model host routing/Linux Ollama experimental until routing, isolation and hardware behavior are separately verified; no public image without explicit authorization.
- [ ] Verify native daily/weekly issue and delivery gates first; verify Docker separately before claiming that target supported.
