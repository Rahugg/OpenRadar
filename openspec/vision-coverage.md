# Product brief traceability

Source: the user-provided 22-section product brief. “Covered” means a
requirement is represented in a current spec or proposed change; it does **not**
mean implementation is complete or verified.

| Brief section | Spec home | Coverage |
| --- | --- | --- |
| 1. Project idea and reader outcomes | `PRODUCT_VISION.md`; `changes/bounded-local-editorial-pipeline` | Covered |
| 2. One-command → Telegram → Russian issue flow | `changes/telegram-newspaper-experience`; `changes/first-run-and-deployment` | Covered |
| 3. AI industry topics and dynamic sections | `changes/evidence-ranking-and-categories`; `changes/bounded-local-editorial-pipeline` | Covered |
| 4. Reusable presets, retained seed, integrated files | `changes/reusable-radar-presets` | Covered |
| 5. People and their legitimate publication channels | `changes/people-and-source-coverage` | Covered |
| 6. Authorities, independent sources and permitted discussions | `changes/people-and-source-coverage`; `changes/qualified-free-coverage`; `changes/evidence-ranking-and-categories` | Covered |
| 7. Event discovery beyond known people and cross-source stories | `changes/bounded-event-discovery`; `changes/story-centered-editions` | Covered |
| 8. Noise exclusions and meaningful-release exception | `specs/current-editorial`; `changes/evidence-ranking-and-categories` | Covered |
| 9. Python-only runtime collection and reusable adapters | `changes/archive/2026-12-06-full-active-preset-collection`; `changes/runtime-independence-and-skills` | Covered |
| 10. Whole active-set coverage and truthful coverage states | `changes/archive/2026-12-06-full-active-preset-collection`; `changes/explicit-incomplete-editions`; `changes/clarify-telegram-counts` | Covered |
| 11. Bounded staged Ollama analysis of relevant corpus | `changes/bounded-local-editorial-pipeline` | Covered |
| 12. Editorial model profile, evaluation weights, optional tuning/providers | `changes/bounded-local-editorial-pipeline`; `changes/editorial-acceptance-gates` | Covered |
| 13. Russian quality and preservation of technical nuance | `changes/bounded-local-editorial-pipeline` | Covered |
| 14. Newspaper structure, source links, secondary diagnostics | `changes/bounded-local-editorial-pipeline`; `changes/telegram-newspaper-experience` | Covered |
| 15. Simple Telegram UX, progress, settings and weekly synthesis | `changes/telegram-newspaper-experience` | Covered |
| 16. Development/runtime separation and component architecture | `changes/runtime-independence-and-skills`; `PRODUCT_VISION.md` | Covered |
| 17. Development-time Agent Skills | `changes/runtime-independence-and-skills` | Covered |
| 18. Free access, privacy, prompt-injection and request safety | `changes/privacy-secure-runtime`; `specs/current-product` | Covered |
| 19. Git/ZIP setup, Native, Docker, local/cloud/extractive modes | `changes/first-run-and-deployment` | Covered |
| 20. Definition of Done | Checklist below; mapped to the feature changes | Covered |
| 21. Differentiation from RSS/news aggregators | `PRODUCT_VISION.md`; `changes/story-centered-editions`; `changes/bounded-local-editorial-pipeline` | Covered |
| 22. One-paragraph product statement | `PRODUCT_VISION.md` | Covered |

## Definition-of-done checklist

These are target acceptance criteria, not claims of completion. Implementation
status for each item is **not audited** in this planning pass. Check an item only
after its evidence is recorded in the corresponding archived OpenSpec change.

| # | Acceptance criterion | Spec home | Implementation evidence |
| ---: | --- | --- | --- |
| 1 | Preserve all 92 original people records | `reusable-radar-presets` | Not audited |
| 2 | Research legitimate free author channels and explicit gaps | `people-and-source-coverage` | Not audited |
| 3 | Integrate evidence-backed authorities and experts without auto-activation | `people-and-source-coverage` | Not audited |
| 4 | Make every preset component participate in runtime | `reusable-radar-presets` | Not audited |
| 5 | Python independently collects publications | `full-active-preset-collection` | Implemented and verified; see `changes/archive/2026-12-06-full-active-preset-collection/tasks.md` |
| 6 | Runtime has no coding-agent dependency | `runtime-independence-and-skills` | Not audited |
| 7 | Exclude routine release/activity noise | `current-editorial`; `evidence-ranking-and-categories` | Not audited |
| 8 | Discover meaningful events outside the preset people list | `bounded-event-discovery` | Deterministic offline implementation verified; no live editorial recall review. Evidence: `changes/archive/2026-12-07-bounded-event-discovery/tasks.md`. |
| 9 | Group related publications into one supported story | `story-centered-editions` | Not audited |
| 10 | Analyze all relevant collected material within bounded budgets | `bounded-local-editorial-pipeline` | Not audited |
| 11 | Produce natural, useful Russian prose | `bounded-local-editorial-pipeline` | Not audited |
| 12 | Preserve technical details, arguments, limitations and uncertainty | `bounded-local-editorial-pipeline` | Not audited |
| 13 | Ground material claims and links in source evidence | `current-editorial`; `editorial-acceptance-gates` | Not audited |
| 14 | Daily and weekly issues work as distinct products | `telegram-newspaper-experience` | Not audited |
| 15 | Disclose incomplete collection and analysis honestly | `explicit-incomplete-editions` | Not audited |
| 16 | One-command setup works | `first-run-and-deployment` | Not audited |
| 17 | Private Telegram bot pairing and delivery work | `telegram-newspaper-experience`; `first-run-and-deployment` | Not audited |
| 18 | Real local-model generations pass documented human quality review | `editorial-acceptance-gates` | Not audited |
| 19 | Functional and security checks pass with recorded evidence | `editorial-acceptance-gates`; `privacy-secure-runtime` | Not audited |
| 20 | Native and Docker deployment paths are documented and verified | `first-run-and-deployment` | Not audited |

## Important interpretation

- The 206 original records and later catalogue counts are different measures;
  neither is an article count or a promise of free working endpoints.
- “Whole preset” means every due, relevant, approved channel is considered
  subject to policy, cache, cooldown and request budgets. It does not mean
  bypassing restrictions or guaranteeing all news.
- Proposed editorial weights, examples and model names are hypotheses until
  calibrated; they are not already proven model scores.
- Existing documentation claims must be audited against code. A mapped spec
  does not imply its code path currently meets the criterion.
