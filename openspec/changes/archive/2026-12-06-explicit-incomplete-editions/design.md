# Design: Independent issue status dimensions

Extend the frozen edition report and Telegram renderer with separate
collection, editorial and delivery status. Collection is judged against the
fixed requested channel set and actual terminal collection outcomes; cache is
a checked outcome, while failed/deferred/unchecked channels mean partial
coverage. Editorial status is judged against all selected material units and
the persisted omission ledger. Delivery comes only from the durable outbox.

Keep existing finalization behavior in `src/radar/editions.py`: no new network
or model work at cutoff, checked stories survive unrelated failures, omissions
retain unique material identity/ranges/reasons/source URLs, and outbox ambiguity
prevents replay. Clarify `complete` compatibility semantics with a report
version/migration before implementing the three new fields. Update `docs/telegram.md`
with these exact terminal meanings.
