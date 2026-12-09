# Free public source coverage

OpenRadar's bundled AI Engineering preset keeps a broad research catalog and a smaller qualified collection set. These numbers have different meanings:

| Measure | Count | Meaning |
| --- | ---: | --- |
| Preset catalog | 234 | 101 people, 92 source records, 32 projects and 9 discovery resources. These are directory records, not articles. |
| Daily qualified channels | 29 | Exact public endpoints and adapters that passed a dated substantive/dated-content check. |
| Candidate publication channels | 15 | Potential publication references without an admitted daily collector plan. They are not collected. |
| Current issue materials | Varies | Relevant dated publications found within the selected 24-hour or 7-day window, after filtering and deduplication. |

## Access rules

The daily qualified set uses publicly available RSS, Atom, arXiv and unauthenticated public Bluesky endpoints. It requires no publisher login, personal social account, paid search API or paid source fallback. Telegram pairing is only for delivery; it does not grant source access. Local Ollama is optional. Cloud AI is off by default and is separate from collection.

The Python collector honors endpoint fingerprints, cache, TTL, provider spacing, shared budgets, cooldowns, response limits and policy gates. It does not force a request just because a user taps a period button. If the cache is fresh, a run may report zero new network requests while still using cached publication data.

## Qualification evidence

On December 5, 2026, the owner-authorized bounded qualification checked the exact 39-channel eligible manifest using 64 requests (maximum authorized: 100). Twenty-nine channels have retained substantive, dated receipts. The manifest now also lists the other ten exact plan IDs, endpoints, adapters and fingerprints as `not_recorded`; their per-plan request outcomes and timestamps were not retained. Those entries do not claim that the requests failed or that each plan was attempted. See the reconciliation in [`publication-qualifications.json`](publication-qualifications.json).

Five requested engineering publications had no verified free working path in that review: AWS Builders' Library, Netflix TechBlog, Discord Engineering, Uber Engineering and Swiggy Bytes. They remain research gaps, not active channels. A separate source may replace one only after its exact public endpoint passes the same evidence and policy checks. One temporary outage must not remove a source automatically.

These records are a dated qualification, not a current uptime monitor. An issue lists channels that failed its own collection pass and distinguishes failures from channels checked without a relevant publication. A healthy channel can be quiet for a day; a failed channel does not prove that its publisher had no news. The system does not claim exhaustive coverage. The ten unrecorded historical outcomes remain unknown until a retained, authorized per-plan result is available; do not convert them into failure claims.
