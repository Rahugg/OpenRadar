"""Deterministic publication proposals. No model browsing or new-domain fetching."""
import re
import unicodedata
from urllib.parse import urlsplit
from radar.core import canonical_url


def identity_url(value):
    return canonical_url(value).rstrip('/')


def merge_candidates(entries, candidates):
    """Return an inert reviewed patch; exact identity duplicates never replace seeds."""
    result=[dict(row) for row in entries];conflicts=[]
    existing_ids={row['id'] for row in entries}
    for candidate in candidates:
        row=dict(candidate)
        if row.get('enabled') is not False:raise ValueError('candidate must remain disabled')
        if row['id'] in existing_ids:
            conflicts.append({'candidate':row['id'],'existing':row['id'],'reason':'identity_duplicate'})
            continue
        url=row.get('profile_url') or row.get('url')
        key=identity_url(url) if url else None
        handle=(row.get('x_handle') or '').casefold()
        duplicate=next((old for old in result if old['id']==row['id'] or
            (key and (old.get('profile_url') or old.get('url')) and identity_url(old.get('profile_url') or old['url'])==key) or
            (handle and (old.get('x_handle') or '').casefold()==handle)),None)
        if duplicate:
            conflicts.append({'candidate':row['id'],'existing':duplicate['id'],'reason':'identity_duplicate'})
            continue
        name=lambda s:unicodedata.normalize('NFKC',s).casefold().strip()
        if any(name(old['name'])==name(row['name']) for old in result):
            conflicts.append({'candidate':row['id'],'reason':'same_name_requires_identity_review'})
            continue
        result.append(row)
        existing_ids.add(row['id'])
    return result,conflicts


def proposals(reader, items):
    """Persist explicit URL references, resolving only exact already-approved plans.

    A URL is a proposal, not permission. This first increment deliberately does
    not expand feed approval into permission to crawl arbitrary article paths.
    """
    with reader.con:
        reader.con.execute('CREATE TABLE IF NOT EXISTS publication_proposals ('
            'radar TEXT, parent TEXT, url TEXT, channel TEXT, state TEXT NOT NULL, '
            'PRIMARY KEY(radar,parent,url))')
    approved=set(reader.approved());found=[]
    for item in items:
        values=[item.url]+re.findall(r'https://[^\s<>"\]]+',item.description)
        for value in values[:33]:
            try:url=canonical_url(value.rstrip('.,);'))
            except ValueError:continue
            from radar.publications import remember
            remember(reader,item,url)
            channel=next((ident for ident,plan in reader.plans.items() if plan['endpoint']==url and
                          ident in approved and reader.gate(ident) is None and plan['adapter_id'] not in ('github_activity','releases')),None)
            state='approved_exact_endpoint' if channel else 'review_required'
            with reader.con:
                reader.con.execute('INSERT OR IGNORE INTO publication_proposals VALUES (?,?,?,?,?)',
                                   (reader.scope,('https://news.ycombinator.com/item?id='+item.external_id[3:]) if item.external_id.startswith('hn:') and item.external_id[3:].isdigit() else item.url,url,channel,state))
            found.append({'url':url,'channel':channel,'state':state})
    return found
