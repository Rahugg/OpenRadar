"""Canonical units and disjoint collection outcome counts for Telegram reports."""

OK = {'fetched', 'cached', 'unchanged'}
FAILED = {'failed', 'failed_parse', 'rate_limited', 'restricted', 'stale'}
DEFERRED = {'deferred_budget', 'deferred_ttl', 'cooldown'}


def channel_outcome_counts(manifest, outcomes):
    """Partition requested channel-plan IDs using their durable job outcomes.

    Requests are counted separately from this partition. Unknown/missing ledger
    states stay explicitly unclassified as not checked.
    """
    counts = {'requested': len(manifest), 'fetched_with_relevant_material': 0, 'cache_reused_with_relevant_material': 0,
              'no_relevant_publication': 0, 'failed': 0, 'deferred': 0,
              'not_checked': 0}
    for channel_id in manifest:
        row = outcomes.get(channel_id)
        state = row.get('state') if isinstance(row, dict) else None
        if state in FAILED:
            counts['failed'] += 1
        elif state in DEFERRED:
            counts['deferred'] += 1
        elif state in OK:
            if not row.get('eligible_identities'):
                counts['no_relevant_publication'] += 1
            elif state in ('cached', 'unchanged'):
                counts['cache_reused_with_relevant_material'] += 1
            else:
                counts['fetched_with_relevant_material'] += 1
        else:
            counts['not_checked'] += 1
    assert sum(counts[key] for key in ('fetched_with_relevant_material','cache_reused_with_relevant_material',
        'no_relevant_publication','failed','deferred','not_checked')) == counts['requested']
    return counts
