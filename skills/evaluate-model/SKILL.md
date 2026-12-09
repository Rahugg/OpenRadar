---
name: evaluate-model
description: "Use when a local technical summarizer must be selected or an inference-quality claim needs measurement."
---

# Evaluate Model
Read ../../ARCHITECTURE.md and ../../SECURITY.md. Check actual machine RAM, architecture, disk and installed local models; do not download models without consent. Compare Qwen3.5 4B/9B if suitable and alternatives based on current model cards, license and supported runtime; do not assume benchmark generalizes. Build 30 representative licensed/synthetic or privately used technical fixtures (release notes, debates, short posts, long docs, numbers, negation, versions, uncertainty), manually check reference facts. Same input, context limit, output contract and generation settings where supported; run one model at a time. Measure peak RAM, latency, tokens/s, valid JSON, unsupported claims, detail coverage, readability. Human-review evidence, not another unvalidated model alone. Fail for repeated OOM/paging, invented source facts or unsafe cloud routing; no paid API without explicit permission. Record actual results and limitations; if hardware/model unavailable provide test plan only. Keep no-AI fallback. Never include secrets in corpus or send private data externally.

## Contract

Read [shared operating contract](../README.md#shared-operating-contract) before this workflow. It defines tool bounds, ordered steps, evidence levels, failure handling and examples.

- Prerequisites: Actual authorized hardware facts, installed model inventory and licensed or synthetic reference corpus.
- Scope: Benchmark only available authorized models; no downloads, paid calls or global Ollama changes.
- Permitted tools: Offline hardware/model metadata readers, public model-card readers and an already installed authorized local runner.
- Forbidden inputs/actions: Credentials, private data sent externally, model downloads without consent, paid API calls, or provider changes.
- Output: Hardware/model identity, corpus/settings, actual latency/memory/quality observations, unsupported claims, human-review status and fallback; missing model means plan only.
- Known limits: Synthetic fixtures and one machine cannot establish general model quality or portability.
- Validation: Compare with the cited model and incomplete-evidence cases; label unexecuted scenarios untested.
- Regression cases: model, incomplete-evidence in [evals/cases.json](../../evals/cases.json).

Apply the shared quality gate before returning. Missing tools/evidence produce pending records and explicit gaps, never invented validation.
