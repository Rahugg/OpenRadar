# Design: Stable story identity and bounded grouping

Audit the production `editions.py` path separately from legacy `newspaper.py`;
only production behavior is the release contract. Use explicit canonical URL
and in-corpus reference edges first. For other proposed relationships, require
two matching event attributes backed by IDs from both items. Python validates
the proposal and owns identity, relations, order, links, and persistence.

Store common-origin lineage separately from independent analysis/confirmation.
Stable identity binds sorted canonical material identities and frozen evidence
digest; cache identity also binds model/profile/language as current architecture
requires. Split over-limit related evidence into deterministic indexed parts
inside existing work limits; aggregate for display only when all parts are
checked, otherwise preserve exact omission records. No new crawling or extra
model calls are introduced by grouping.
