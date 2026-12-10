# Tasks

- [x] Reconcile all 92 immutable seed people against stable identity keys; report additions separately. Offline report: `docs/people-source-coverage.json` (`seed_people_reconciled` 92/92; nine additional people are separate).
- [x] Assign every seed person a terminal research status; record evidence URL/type/date, channel identity, publication scope, access class, and reason/next review where applicable. Offline report includes dated evidence and explicit `not_researched` gaps.
- [ ] Research substantive author channels across known platforms; distinguish author publications from profile pages, GitHub commits/activity, and unverified accounts.
- [ ] Inventory organizations, official/government advisories, independent evaluations, research, practitioner publications, discovery, and permitted communities with role/provenance evidence.
- [ ] Preserve inaccessible, unsupported, stale, negative, and inconclusive results; investigate alternatives without claiming equivalence absent evidence.
- [ ] Link publication attribution to exact channel and person IDs; preserve syndication/common-origin lineage.
- [x] Report seed denominator (92), additions, and counts by terminal person status and verified channel coverage with dated evidence. Channel-qualification/source-matrix snapshot checked 2026-12-05; newer person-row evidence is dated separately in `latest_row_evidence_observed_on` (2026-12-09). See `docs/source-coverage.md` and `docs/people-source-coverage.json`.
- [x] Ensure research status never grants eligibility, qualification, or approval; link admission to `qualified-free-coverage` state transitions. The report labels qualification receipts separately and uses `qualification_only_not_activation`; tests assert this boundary.
- [x] Update coverage documentation only from observed evidence and disclose unknowns/failures. See `docs/source-coverage.md` for snapshot date and scope limits.

## Verified in this increment

- The offline report now preserves each author channel's exact associated preset
  record IDs and the person ID; regression checks compare these fields to the
  channel manifest.
- Syndication/common-origin lineage is not represented by the preset and is
  still an open research/data-model task. The report does not infer independence.
- The denominator regression now reconciles the report's additional-person IDs
  against the current bundled people registry and checks disjointness from the
  seed set, so catalog additions cannot silently drift from the count.
- Qualification regression checks bind each qualified person-channel row back
  to the exact receipt's endpoint, adapter, fingerprint, sample URL, and linked
  person evidence. This validates local provenance links without asserting
  current source availability or new research outcomes.
- Seed research reconciliation now fails explicitly if an immutable seed person
  lacks a unique people row in the source-access matrix; catalog additions remain
  separate rows. Offline tests cover missing and duplicate matrix identities so
  missing evidence cannot silently default to `not_researched`.
- The coverage report now carries the source matrix's query-executed value,
  unresolved evidence list, and next research queries into each person row. A
  focused regression checks `_akhaliq` remains explicitly unresearched with its
  recorded query state and gaps intact. Missing query state remains unknown;
  this adds no identity, channel, or eligibility claim.
- Opened Geoffrey Huntley's first-party post at `https://ghuntley.com/answer/`:
  page byline and date show Geoffrey Huntley, 12 Nov 2026, with substantive
  technical discussion. Recorded the primary-page observation and retained the
  explicit feed-membership/access gap. Person status remains `inconclusive`;
  this does not establish RSS presence, collection permission, or qualification.
- Opened Hamel Husain's first-party article at
  `https://hamel.dev/blog/posts/decision-model-evals/`: the page names Hamel
  Husain and Antaripa Saha as authors, publishes it on 20 Oct 2026, and contains
  substantive evaluation-method discussion. Recorded coauthor, date, access, and
  single-page retrieval scope; feed endpoint and collection policy remain open.
  Status remains `inconclusive`, with no qualification or activation implied.
- Opened Addy Osmani's personal-site article
  `https://addyosmani.com/blog/brownfield-agentic-engineering/`, dated 14 Sep
  2026, and its matching personal-blog listing. The page has no separate byline;
  the report records this attribution limit and the substantive first-person
  technical scope. Feed endpoint and collection policy remain unverified; the
  person remains `inconclusive` and unqualified.
- Opened Charity Majors's first-party publication and archive listing on
  2026-12-09. Both identify her publication dated 2026-09-14 and support a
  substantive author-publication lead. The seeded X handle remains unverified;
  feed membership and collection permission remain unresolved. Her terminal
  status stays `inconclusive`, with no channel qualification. The broader
  author-channel research task remains open.
- The offline report now preserves each source-matrix row's `research_complete`
  value, explicit negative finding (including `null` when none is recorded),
  and full alternative-channel records/statuses. Tests confirm Harper's dated
  `unavailable`/403 result remains `inconclusive`, and Matt Pocock's existing
  `policy_pending` RSS candidate remains unqualified. No negative coverage
  finding or new research claim was added; the evidence-preservation task stays
  open for the remaining unsupported/stale/negative research cases.
- Report evidence now carries the exact source-matrix record ID, linked to its
  containing person row; exact-plan qualification evidence also carries the
  channel ID. Each channel retains its exact person, channel, and preset-record IDs. The lineage field
  remains explicitly `not_recorded` with no relationships
  when the available records have no publication-pair evidence; the broader
  syndication/common-origin task remains open. Regression coverage checks
  these links without asserting that separate publications are independent.
- Opened Kent Beck's existing first-party `Baking a Model` article on
  2026-12-09. The page names Kent Beck, is dated 2026-08-14, and discusses
  model construction and pre/post-training. The report records one-page access
  scope and leaves feed membership, collection policy, and channel qualification
  unresolved; his terminal status remains `inconclusive`.
- Opened the first-party Hugging Face profile linked from the `_akhaliq` seed
  identity on 2026-12-09. It displays AK and links back to `@_akhaliq`, supporting
  handle binding, while its posts and project listings do not establish
  substantive authorship. The report changes the row from `not_researched` to
  `inconclusive`; dated author work, publication feed, policy, and qualification
  remain open. No publication channel was added.
- Opened the official AI Engineer CODE 2026 event page for Lauren Tan's
  2026-11-11 talk. The evidence records the speaker, date, and linked recording;
  it does not treat the event's editorial summary as her authored prose. The row
  stays `inconclusive`; publication-feed policy and exact-channel qualification
  remain open.
- Opened Thariq Shihipar's personal site and a first-person essay listed there
  as published 2026-11-27. His GitHub profile links both the site and seed X
  handle `@trq212`; the site footer uses his full name. The observed essay is
  personal and non-technical, so no AI-engineering source or channel was added.
  The row remains `inconclusive`; RSS retrieval policy and parsed feed content
  remain unverified. Regression checks preserve the evidence without granting
  channel qualification.
- The offline report now exposes the 95 source-registry rows separately from
  people, retaining exact IDs, raw statuses, dated evidence, alternative
  channel states, and missing-evidence reasons. Regression checks preserve a
  governed Netflix redirect rejection, the unreadable Swiggy page, and a reader
  404 without treating these as activation or upstream-denial evidence. The
  broader organization/advisory inventory and live reachability work remains
  open.
- The source inventory also retains each registry row's publication intent,
  proposed and authorized retrieval methods, terms/robots boundary,
  authentication/cost declarations, and identity scope. Regression checks
  cover both an unavailable but reviewed feed and a pending source with
  unverified identity and no authorized retrieval method.
- The offline inventory now reports the registry's declared source-kind and
  matrix-status counts, including their cross-tab, while keeping every row's
  evidence and approval state visible. Counts describe catalog records only;
  they do not claim a category is complete or a source is usable.
- The existing Harper Reed evidence record preserves the dated reader `403`,
  `unavailable_with_snippet` research outcome, unresolved first-party work gap,
  and an unqualified GitHub activity channel separately. Regression assertions
  ensure neither the access failure nor the profile substitutes for a verified
  publication channel. No new source research was performed.
- Opened Anthropic's first-party [Claude's Constitution](https://www.anthropic.com/constitution)
  and its dated [publication PDF](https://www-cdn.anthropic.com/f83650a21e480136866a3f504deb76e346f689d4/claudes-constitution.pdf)
  on 2026-12-09. Anthropic dates it 2026-01-21 and identifies Amanda Askell as
  primary author who wrote most of the document. Recorded one-page access and
  policy-publication scope; it does not bind the seeded X handle, establish
  current AI-engineering coverage, or authorize feed retrieval. Amanda remains
  inconclusive and no channel was qualified or added.
- Opened Hugging Face's first-party [policy index](https://huggingface.co/blog/policy-blog)
  and linked [Clement Delangue opening statement](https://huggingface.co/blog/assets/164_ethics-soc-5/clem_ai_insight_forum.pdf)
  on 2026-12-09. The document is dated 2023-09-13, names Clement Delangue as
  Hugging Face co-founder and CEO, and contains substantive AI policy testimony.
  It does not establish a seed X handle binding, recent engineering-publication
  coverage, feed permission, or collection authorization. Clement remains
  inconclusive; no channel was qualified or added.
- Opened Anthropic's first-party [Claude Code research report](https://www.anthropic.com/research/claude-code-expertise)
  on 2026-12-09. Its 2026-06-16 citation lists Cat Wu in the acknowledgements,
  but the six named authors are distinct and the page does not describe her
  contribution or bind her to the seeded `@catwu` handle. Identity, authored
  engineering work, feed policy, and collection authorization remain unresolved;
  her row stays inconclusive and no channel is qualified.
- Opened the first-party NCSC [“Introducing the guidelines for secure AI”](https://www.ncsc.gov.uk/blog-post/introducing-guidelines-secure-ai-system-development)
  post on 2026-12-09. It is dated 2023-11-27 and identifies NCSC, CISA and 21
  partner agencies as publishers of AI-system security guidance. This documents
  one official advisory record and its lifecycle scope; it does not establish
  recurring feed policy, runtime reachability, or collection permission. The
  broad organizations/advisories inventory task remains open.
- Opened METR's first-party [independent assessment of AI R&D acceleration at Anthropic](https://metr.org/blog/2026-11-05-anthropic-ai-rd-acceleration-assessment/)
  on 2026-12-09. Its 2026-11-05 report documents an 11-week external
  evaluation, while disclosing provider-controlled request access and
  redactions, no sample access to unreleased models, and free tokens with no
  payment. The record remains pending and disabled; current feed/access policy
  and runtime permission remain open. The broad research/evaluation inventory
  task is not complete.

- Opened Simon Willison's first-party [About page](https://simonwillison.net/about/)
  on 2026-12-09. For `people:simonw` and existing channel `simon`, it describes
  a Substack newsletter version of his blog and a combined Atom feed spanning
  several publication types. This is a possible common-origin/overlap lead;
  no paired items or newsletter archive were compared, so item-level lineage
  stays unknown and the newsletter has no configured channel ID. No new feed
  qualification or permission is inferred; the broad lineage task remains open.

- Opened Dax Raad's [first-party author site](https://thdxr.com/) and its
  [Serverless Relational Showdown article](https://thdxr.com/post/serverless-relational-showdown)
  on 2026-12-09. The site links `@thdxr`; the article is signed Dax Raad, dated
  2021-10-20, and describes AWS Lambda relational-database benchmarks. This is
  one old authorship example, not evidence of current coverage. Feed endpoint,
  source policy, and collection permission remain unreviewed; Dax remains
  inconclusive and no publication feed is qualified.

- Opened Lee Robinson's [first-party author site](https://leerob.com/) and
  [“How we teach AI models”](https://leerob.com/model-behavior) on 2026-12-09.
  The site links `@leerob`; the article is attributed to Lee Robinson and dated
  July 2026, covering model training and benchmark evaluation. This is one
  dated publication, not proof of recurring/current feed coverage. No feed
  endpoint or retrieval permission was reviewed; his row stays inconclusive and
  no publication feed is qualified.

- Compared Simon Willison's first-party December 2026 newsletter archive, December 7 blog post, and December 9 Substack issue. The issue links the blog post and reproduces its substantive text with additional newsletter content. The coverage report records one `newsletter_reprint_with_additional_content` relationship for the existing `simon` channel. This does not add Substack as a collection channel, grant permission, or imply independent corroboration; broader lineage research remains open.
- Opened Interconnects' first-party About page and Nathan Lambert's October 30, 2026 essay “Was I wrong about open models & cyber risks?” on December 9. The About page identifies the publication as founded and operated by Nathan and links the seeded `@natolambert` handle. The essay provides substantive AI/cyber-risk analysis. The Interconnects publication lead remains proposed and unapproved; feed/API policy and collection permission were not reviewed, and no channel was qualified.
- Opened Google's first-party November 17, 2026 HelpBench article and linked June 23 arXiv preprint. Recorded the 450-question/18-model scope, UCL/Google affiliations, preprint status, and authorship limits in `sources:src-google-security`. It remains pending and disabled; this is corporate-published joint research, not an independent Google evaluation, and no feed access or collection permission was tested.
- Opened three dated, first-party publication pages on 2026-12-09: Sebastian Raschka’s November 15, 2026 technical article on positional embeddings; Chip Huyen’s January 16, 2025 article on generative-AI product pitfalls; and Jeremy Howard and Rachel Thomas’s coauthored November 16, 2026 SolveIt announcement on fast.ai. Added article dates, scope, and access limits to the source matrix/report. No channel, endpoint, or qualification was added; existing channel qualification states remain unchanged. The broader author-research task remains open.
- Opened Gergely Orosz's first-party author archive and dated 2026-10-06 article on 2026-12-09. The article identifies him as author and discusses software and AI engineering trends; the page also marks bonus slides as paid. Recorded partial public access and the paywall boundary in the source matrix and generated report. This does not establish full free-text access, feed policy, or collection permission. His terminal status remains `inconclusive` and no channel was qualified. Regression checks preserve those boundaries.
- Opened Epoch AI's first-party [Benchmark Reviews methodology and included-benchmarks index](https://epoch.ai/data/benchmark-reviews-documentation/included-benchmarks) on 2026-12-09. It documents review of external benchmarks, self-exclusion of Epoch-created benchmarks for conflict of interest, commissioned external reviews of Epoch benchmarks, and limitations when public methodological information is insufficient. Added this role/provenance evidence to `sources:src-epoch-ai`; it does not establish independence for any particular verdict, feed access, or collection permission. The source remains pending and disabled, and the broader inventory remains incomplete.
- Opened NCSC's first-party [Artificial intelligence and cyber intrusion assessment](https://www.ncsc.gov.uk/report/artificial-intelligence-and-cyber-intrusion) on 2026-12-09. Dated 2026-11-03, the report states that NCSC Assessment combines classified intelligence, industry knowledge, academic material, and open sources into probabilistic judgements for UK cyber-security policy; its scenarios are explicitly possibilities, not predictions. Added the official role and evidence limits to `sources:src-ncsc`. The report does not provide underlying classified evidence or independent replication; the source remains pending and disabled, with no feed request or collection permission.
- Opened Kent C. Dodds's first-party author archive and dated [“You Own the Outcome: Product Engineering in the Age of AI”](https://kentcdodds.com/blog/you-own-the-outcome) on 2026-12-09. The page explicitly names its author and dates the substantive article 2026-09-24; it discusses agent-assisted feature development, decisions, testing gates, and side-effect trade-offs. The author row remains `inconclusive`; exact feed/API endpoint, collection policy, and recurring coverage remain unverified. No channel was added or qualified.
- Opened Theo’s linked first-party [“What is a harness?”](https://t3.gg/blog/post/what-is-a-harness/) page on 2026-12-09. The page is dated 2026-10-22 and discusses LLM harnesses, tools, MCP, and T3 Code. The article has no explicit byline, so evidence records one dated publication on the verified Theo site without asserting exact post authorship, archive completeness, recurring coverage, feed policy, or collection permission. Theo remains `inconclusive`; no channel was added or qualified.
- Opened Microsoft Research’s first-party [AgentRx framework and benchmark article](https://www.microsoft.com/en-us/research/blog/systematic-debugging-for-ai-agents-introducing-the-agentrx-framework/) on 2026-12-09. Dated 2026-03-12, it names four Microsoft Research authors, describes a 115-trajectory benchmark across three task domains, a nine-category taxonomy, reported gains over prompting baselines, and links paper/code/data. Recorded it as first-party corporate research, not an independent evaluation or independent replication. No feed/API policy or collection permission was reviewed; the source remains pending and disabled.
- Opened Shreya Shankar’s first-party [blog archive](https://www.sh-reya.com/blog/) and dated [“Exploring Agent-Assisted Qualitative Analysis”](https://www.sh-reya.com/blog/ai-qual-analysis/) on 2026-12-09. The May 21, 2026 article describes six agent setups tested on 451 tweets; the archive says some posts are cross-posted to Twitter, but this does not confirm that article appeared there. Her first-party homepage links `twitter.com/sh_reya`, matching the seed. Recorded one site publication and its limits; no X content, feed policy, or collection permission was reviewed. The source remains pending/disabled and no channel was qualified.
- Opened Trail of Bits’ first-party [“1Password’s AI patching benchmark is misleading”](https://blog.trailofbits.com/2026/09/15/1passwords-ai-patching-benchmark-is-misleading/) on 2026-12-09. The 2026-09-15 article critiques the benchmark’s sample and trial settings, reports a reanalysis of patch outcomes, and cautions that exploit blocking does not prove complete repair. It also draws on Trail of Bits consulting and Patch the Planet, a joint initiative with OpenAI, and says direct human/agent comparison requires matched tasks and conditions. Recorded this as first-party practitioner analysis with disclosed institutional involvement, not independent replication. Source remains pending/disabled; feed policy and collection permission are unreviewed.
- Added one CISA AI Roadmap source-catalog record from the official November 2023 2023–2024 roadmap PDF. Its source inventory evidence records CISA’s stated AI-assurance, secure-development, critical-infrastructure, and coordination goals as historical plan objectives, not proof they were completed or current. The record is pending and disabled with no collection endpoint, authorization, feed policy, or runtime activation. Catalog/source counts and regressions now account for 94 source records and 236 total preset records.

- Opened CISA's official October 2023 CISA-hosted update to the multi-agency *Shifting the Balance of Cybersecurity Risk* report on 2026-12-09. The report names CISA and partner government cybersecurity agencies as authoring organizations and explicitly applies its secure-by-design principles to AI software systems and models. Recorded the co-authorship and scope in `sources:src-cisa-ai-roadmap`; this is guidance provenance, not a specific vulnerability advisory, implementation evidence, independent evaluation, or current feed coverage. The source stays pending/disabled with endpoint, access policy, and collection permission unverified.

- Opened CISA's January 14, 2025 [JCDC AI Cybersecurity Collaboration Playbook](https://www.cisa.gov/sites/default/files/2025-01/JCDC%20AI%20Playbook%20TLP%20CLEAR_1.14.25_508c%201.pdf) on 2026-12-09. It says CISA led development with federal, international, and private-sector partners and describes voluntary AI incident/vulnerability information sharing for operational cybersecurity professionals. Recorded this agency and collaboration role plus scope exclusions in `sources:src-cisa-ai-roadmap`. TLP:CLEAR and voluntary JCDC participation do not grant collection permission or JCDC membership; no feed/API or collection policy was reviewed. Source remains pending/disabled.

- Reopened the first-party Claude article slug previously surfaced for Cat Wu on 2026-12-09. It redirects to a different canonical article, “Product development in the agentic era,” dated 2026-04-29 and attributed to Jess Yan. Recorded this live mismatch in `people:catwu` as stale/unresolved attribution evidence; it does not prove a separate Cat Wu article never existed or link the seeded `@catwu` account. Cat Wu remains inconclusive/unverified, with no channel qualified or collection permission inferred.

- Tightened the Simon Willison lineage regression so the reported newsletter reprint must match the source-matrix relationship exactly, including both first-party publication URLs, the archive evidence URL, date, and single-pair scope. The test also locks the explicit shared-origin/no-independent-corroboration boundary and prevents Substack from appearing as a configured channel. No additional lineage or collection permission is inferred.

- Opened Peter Steinberger's first-party personal-site post [OpenClaw, OpenAI and the future](https://steipete.me/posts/2026/openclaw) on 2026-12-09. The page names Peter, dates the article 2026-02-14, and discusses his OpenAI move, OpenClaw's proposed foundation, and agent development. Recorded one attributed work item and closed only the stale-work gap. Feed item coverage, terms, and collection permission remain unresolved. This article itself is not a qualification receipt; existing exact-plan channel receipts and admission states remain unchanged.

- Opened METR's first-party [Task-Completion Time Horizons methodology page](https://metr.org/time-horizons/) on 2026-12-09. It says the page is no longer actively updated (last updated 2026-09-08), describes the TH 1.1 software-task suite and logistic-fit method, and discloses limited model coverage, possible human-baseline overestimation, and unreliability above 16 hours. Recorded methodology and coverage limits under `sources:src-metr`; the CC BY 4.0 license is only recorded for page data/plots, not treated as collection permission. METR remains pending/disabled with no endpoint or authorized retrieval method.

- Added a disabled NIST Generative AI Evaluation Program inventory record from its official program page, created 2025-09-29 and updated 2026-05-07. The page names NIST’s administering division and links specific code, image, and text challenge categories; it does not itself establish evaluation findings, independence, comprehensive coverage, challenge-platform access, or collection permission. The source stays pending with no endpoint/authorized retrieval method. Source and preset counts now record 94 source rows and 236 total records.

- Added a disabled UK AI Security Institute Frontier AI Trends report source from its AISI page and GOV.UK factsheet. The first-party report describes two years of internal evaluations across multiple domains and expressly limits conclusions to trends, not forecasts or model/developer comparisons; it withholds some high-risk task details and is not independent replication. The factsheet dates it 2025-12-18. The source remains pending with policy, recurring endpoint, complete output coverage, and collection permission unverified. Source/preset counts now account for 95 source rows and 237 total records.
- Opened NCSC's first-party [AI offensive cyber capability assessment](https://www.ncsc.gov.uk/sites/default/files/2026-12/A-major-step-change-in-AIs-offensive-cyber-capability-demands-a-response_0.pdf) on 2026-12-09. Dated 2026-12-01, it describes an AISI/NCSC model challenge in a simulated hardened company network and explicitly limits what the test demonstrates about real-world compromise. Added the joint evaluation role and limits to `sources:src-ncsc`; this is one public assessment, not independent replication or a recurring endpoint. The source stays pending/disabled with no retrieval authorization or collection permission.
- Re-reviewed Hacker News' first-party [API documentation](https://github.com/HackerNews/API) on 2026-12-09. It documents item author/submission time and user-submitted URL fields, up to 500 top/new story IDs, and an intentionally awkward data-dump API. Recorded the role and provenance limits for `sources:src-059`: HN submission time is not original publication time, and its link is not publisher verification. This was documentary review only; no request, live reachability check, or collection approval. Source remains pending/disabled.
- Recorded HN Search's derived-index relationship to `sources:src-059` from first-party HN Search descriptions/API docs and the Algolia `hn-search` source repository reviewed 2026-12-10. The repo documents historical indexed story/comment fields and Firebase crawling provenance; it was archived 2026-02-10. HN Search and direct HN submissions therefore share upstream provenance and must not count as independent publications. Preserved this relation in the offline report and regression; no endpoint or retrieval authorization inferred, and HN Search remains pending/disabled.
- Reviewed Lobsters' first-party [About page](https://lobste.rs/about) on 2026-12-10. It identifies a computing-focused link aggregation/discussion community and says public site-wide and per-tag RSS feeds are available; tags are chosen by submitters and story ranking reflects user activity. Recorded the documented `/rss` endpoint and community-role limits for `sources:src-061`; this does not verify the feed response, publisher authorship or dates, terms, robots, or permission to republish linked content. The source remains pending/disabled with retrieval approval unverified.
