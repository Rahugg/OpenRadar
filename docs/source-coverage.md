# Free public source coverage

OpenRadar's bundled AI Engineering preset keeps a broad research catalog and a smaller qualified collection set. These numbers have different meanings:

| Measure | Count | Meaning |
| --- | ---: | --- |
| Preset catalog | 237 | 101 people, 95 source records, 32 projects and 9 discovery resources. These are directory records, not articles. |
| Daily qualified channels | 29 | Exact public endpoints and adapters that passed a dated substantive/dated-content check. |
| Candidate publication channels | 15 | Potential publication references without an admitted daily collector plan. They are not collected. |
| Current issue materials | Varies | Relevant dated publications found within the selected 24-hour or 7-day window, after filtering and deduplication. |

## Access rules

The daily qualified set uses publicly available RSS, Atom, arXiv and unauthenticated public Bluesky endpoints. It requires no publisher login, personal social account, paid search API or paid source fallback. Telegram pairing is only for delivery; it does not grant source access. Local Ollama is optional. Cloud AI is off by default and is separate from collection.

The Python collector honors endpoint fingerprints, cache, TTL, provider spacing, shared budgets, cooldowns, response limits and policy gates. It does not force a request just because a user taps a period button. If the cache is fresh, a run may report zero new network requests while still using cached publication data.

## Qualification evidence

On December 5, 2026, the owner-authorized bounded qualification checked the exact 39-channel eligible manifest using 64 requests (maximum authorized: 100). Twenty-nine channels have retained substantive, dated receipts. The manifest now also lists the other ten exact plan IDs, endpoints, adapters and fingerprints as `not_recorded`; their per-plan request outcomes and timestamps were not retained. Those entries do not claim that the requests failed or that each plan was attempted. See the reconciliation in [`publication-qualifications.json`](publication-qualifications.json).

Five requested engineering publications had no verified free working path in that review: AWS Builders' Library, Netflix TechBlog, Discord Engineering, Uber Engineering and Swiggy Bytes. They remain research gaps, not active channels. A separate source may replace one only after its exact public endpoint passes the same evidence and policy checks. One temporary outage must not remove a source automatically.

These records are a dated qualification, not a current uptime monitor. An issue lists channels that failed its own collection pass and distinguishes failures from channels checked without a relevant publication. A healthy channel can be quiet for a day; a failed channel does not prove that its publisher had no news. The system does not claim exhaustive coverage. The ten historical plan outcomes remain unknown because their retained per-plan results and timestamps are missing; do not convert them into failure claims.

## People coverage audit

The people coverage report's `checked_on` date (2026-12-05) is the channel-qualification and source-matrix snapshot date. Individual evidence rows can be newer; `latest_row_evidence_observed_on` records their latest observation date (2026-12-09 in this report).

The [generated per-person audit](people-source-coverage.json) reconciles the
fixed 92-person seed and reports additions separately. It is built offline by
`python3 scripts/audit_people_coverage.py`; tests verify that a search-status
label alone cannot be treated as observed evidence and that a verified channel
has an exact-plan qualification receipt. Per-person rows preserve `research_complete`,
explicit negative-finding evidence (including an unknown `null`), and the exact
alternative-channel records and statuses from the source matrix. For example,
Harper's dated reader 403 remains `unavailable` and inconclusive; Matt Pocock's
policy-pending RSS candidate remains unqualified.

The current report (qualification and source-matrix snapshot checked December 5,
with row evidence through December 9, 2026) records 19 people with 22 qualified
author channels, 72 inconclusive people, no completed `no_verified_free_channel`
findings, and 1 not researched. The 81 unqualified author-channel records are
leads, not active sources. A profile or other opened page without a completed
negative channel search remains inconclusive. These counts describe retained
audit evidence; they do not prove that no other free channel exists.
Qualification does not approve a source for collection.

The report also carries a separate inventory of all 95 source-registry rows,
preserving their recorded identity/access/research statuses, dated evidence,
alternative-channel states, and remaining gaps. For example, Netflix TechBlog's
governed redirect rejection remains `unavailable`; Swiggy Bytes remains pending
with policy unknown after its page could not be read; a robots-reader 404 for
Birgitta Böckeler is retained as a reader result, not an upstream denial or
permission finding. All remain disabled unless independently admitted through
the source state machine.

On December 9, the first-party NCSC post “Introducing the guidelines for secure
AI” was opened. It is dated November 27, 2023, identifies NCSC and CISA as
publishers with 21 other agencies, and describes guidance for AI system
providers across the lifecycle. The matrix records one official advisory
observation; it does not establish feed policy, a runtime endpoint, current
reachability, or permission to collect. NCSC remains pending and disabled.

On December 9, METR's first-party “Independent Assessment of AI R&D
Acceleration at Anthropic in October 2026” report was opened. METR describes an
11-week external evaluation and states that it retained methodological and
conclusion independence. It also documents limits: Anthropic could reject
information requests and unilaterally redact non-public evidence; METR did not
request or receive samples of unreleased models, and Anthropic supplied free
tokens despite no payment. Major evidence categories were only partly disclosed
or redacted. This records one independent-evaluation publication and its
provenance limits; it does not establish feed access or collection permission.
METR remains pending and disabled.

Each reported author channel includes its exact person ID and associated preset
record IDs. Evidence rows retain their source-matrix record ID; exact-plan
receipt rows additionally link the channel ID. Channel lineage is marked
`not_recorded` with no relationships
when the offline matrix and qualification receipt contain no publication-pair
evidence. These associations establish configured attribution only. The report
does not infer that separate publications are independent; complete
syndication/common-origin lineage research remains open. On
December 9, a first-party Charity Majors publication and archive entry were
opened and dated. They establish an authored-publication lead, but not identity
linkage to the seeded X handle, feed membership, or collection permission. Her
row remains inconclusive and no channel is qualified.

On December 9, Kent Beck’s first-party “Baking a Model” article was opened.
Its byline names Kent Beck, the page is dated August 14, 2026, and the article
discusses model construction and pre/post-training. This adds one dated authored
publication observation; it does not establish feed membership or collection
permission, so his status remains inconclusive and no source is activated.

On December 9, the first-party Hugging Face profile linked from the seeded
`_akhaliq` identity was opened. It displays AK and links to `@_akhaliq`, which
supports handle binding. The profile and its content listings do not establish
substantive authorship; the person remains inconclusive with no publication
channel, feed, or collection permission established.

On December 9, Anthropic's first-party “Claude's Constitution” page and its
publication PDF were opened. Anthropic dates the document January 21, 2026 and
identifies Amanda Askell as its primary author. The observation establishes a
substantive authored policy publication but does not bind the seed X handle,
show current AI-engineering coverage, or establish feed access or collection
permission. Her row remains inconclusive and no channel is qualified.

On December 9, Hugging Face's first-party policy index and its linked “Written
Opening Statement of Clement Delangue” were opened. The statement is dated
September 13, 2023, identifies him as Hugging Face co-founder and CEO, and
contains substantive AI policy testimony. It does not bind the seed X handle,
establish recent AI-engineering publication coverage, or establish feed access
or collection permission. His row remains inconclusive and no channel is
qualified.

On December 9, Anthropic's first-party report “How Claude Code is used in
practice” was opened. Its June 16, 2026 citation lists Cat Wu in the
acknowledgements, but names six report authors and does not describe Cat Wu's
contribution or bind her to the seeded `@catwu` handle. This is a dated
first-party research acknowledgement only; identity, authored-work detail,
feed policy, and collection permission remain unresolved. Her row is
inconclusive and no channel is qualified.

On December 9, Simon Willison's first-party About page described his Substack
email as a newsletter version of his blog and distinguished a combined Atom
feed from an entries-only feed. For `people:simonw` and existing channel `simon`,
this is a possible shared-origin or overlap lead. No paired items or newsletter
archive were compared, so item-level lineage remains unknown; the newsletter
is not a configured channel. This observation grants no feed permission or new
qualification.

On December 9, Dax Raad's first-party site was opened; it identifies him and
links `@thdxr`. Its first-party “Serverless Relational Showdown” article is
dated October 20, 2021, signed by Dax, and describes AWS Lambda relational
database benchmarks. This is one old authorship example, not evidence of
current coverage. Feed endpoint, source policy, and retrieval permission remain
unreviewed; Dax remains inconclusive and no publication feed is qualified.

On December 9, Lee Robinson's first-party site was opened; it links `@leerob`
and lists his writing. Its “How we teach AI models” article is attributed to
Lee Robinson and dated July 2026, covering model training and benchmark
evaluation. This is one dated publication, not proof of recurring/current feed
coverage. No feed endpoint or retrieval permission was reviewed; Lee remains
inconclusive and no publication feed is qualified.

On December 9, one Simon Willison newsletter pair was compared. His newsletter
archive links the December 9 Substack issue; that issue links his December 7
blog article and reproduces its substantive text under the same title, with
additional newsletter material. The report records this as
`newsletter_reprint_with_additional_content` for the existing `simon` channel.
It does not add Substack as a configured or approved collection channel, and
the duplicated article is not counted as independent corroboration. Other
newsletter issues and publication pairs remain unaudited.

On December 9, Interconnects' first-party About page identified the publication
as founded and operated by Nathan Lambert, linked his seeded `@natolambert`
handle, and described its essay and newsletter scope. One public essay, “Was I
wrong about open models & cyber risks?”, is dated October 30, 2026 and contains
substantive AI/cyber-risk analysis. Interconnects remains a proposed,
unapproved lead: no feed/API endpoint, terms or robots review, or collection
permission was established. Nathan's status remains inconclusive, and no
channel was qualified.

On December 9, Google's first-party Security Blog article on HelpBench and its
linked arXiv preprint were reviewed. The article is dated November 17, 2026 and
names Google researchers Kurt Thomas and Sai Teja Peddinti; it describes joint
work with University College London. The preprint lists both affiliations,
introduces a 450-question benchmark, evaluates 18 model versions, and identifies
itself as a preprint. Because Google researchers coauthored work evaluating
Google models, the report records this as corporate-published joint research,
not an independent evaluation of Google. The candidate remains pending and
disabled; no feed/API request, current full-text feed behavior, or collection
permission was verified.

On December 9, three existing author leads received dated publication evidence.
Sebastian Raschka's first-party Ahead of AI article “Understanding Positional
Embeddings in Modern LLMs” is dated November 15, 2026 and explains positional
encodings and RoPE with technical examples. Chip Huyen's first-party article
“Common pitfalls when building generative AI applications” is dated January
16, 2025 and discusses product design, evaluation, and implementation pitfalls.
Jeremy Howard coauthored fast.ai's “Announcing the Public Launch of SolveIt,”
dated November 16, 2026, with Rachel Thomas. Each record is limited to the
observed article page. No new endpoint or collection permission was established;
existing channel qualifications and person statuses were preserved.

On December 9, one CISA-issued historical source record was added from the official November 2023 2023–2024 AI Roadmap PDF. It describes planned roles in AI assurance, secure development, critical-infrastructure defense, and coordination. The period has passed; the PDF does not establish that each action occurred or provide a current feed. The source remains pending and disabled with no collection permission.
