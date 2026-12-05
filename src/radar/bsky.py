"""Bounded public Bluesky author-feed parsing."""

import re
from urllib.parse import quote, urlsplit

from radar.core import Item, excerpt, parse_json, timestamp

HANDLE_LABEL = r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?'
HANDLE = re.compile(HANDLE_LABEL + r'(?:\.' + HANDLE_LABEL + r')+')
DID = re.compile(r'did:[a-z0-9]+:[A-Za-z0-9._:%-]+')
RECORD_KEY = re.compile(r'[A-Za-z0-9._~-]{1,128}')
FEED_PATH = '/xrpc/app.bsky.feed.getAuthorFeed'


def author_handle(endpoint):
    parts = urlsplit(endpoint or '')
    if (parts.scheme != 'https' or parts.netloc != 'public.api.bsky.app'
            or parts.path != FEED_PATH or parts.fragment):
        raise ValueError('expected public Bluesky author-feed endpoint')
    params = parts.query.split('&')
    if len(params) != 4 or params[1:] != [
            'limit=10', 'filter=posts_and_replies_only', 'includePins=false']:
        raise ValueError('expected one bounded Bluesky author-feed page')
    key, separator, handle = params[0].partition('=')
    if key != 'actor' or not separator or not HANDLE.fullmatch(handle):
        raise ValueError('expected Bluesky author handle')
    return handle


def parse_author_feed(body, source, *, base_url=None, warnings=None):
    handle = author_handle(base_url)
    response = parse_json(body)
    if (not isinstance(response, dict) or not isinstance(response.get('feed'), list)
            or len(response['feed']) > 10):
        raise ValueError('invalid Bluesky author-feed response')

    items = []
    for entry in response['feed']:
        try:
            if not isinstance(entry, dict):
                raise ValueError('invalid Bluesky feed entry')
            if 'reason' in entry:
                continue
            post = entry.get('post')
            if not isinstance(post, dict):
                raise ValueError('missing Bluesky post')
            author = post.get('author')
            record = post.get('record')
            if not isinstance(author, dict) or not isinstance(record, dict):
                raise ValueError('invalid Bluesky post fields')
            did = author.get('did')
            if (not isinstance(did, str) or not DID.fullmatch(did)
                    or not isinstance(author.get('handle'), str)
                    or author['handle'].lower() != handle.lower()):
                raise ValueError('Bluesky author mismatch')
            uri = post.get('uri')
            prefix = f'at://{did}/app.bsky.feed.post/'
            if not isinstance(uri, str) or not uri.startswith(prefix):
                raise ValueError('Bluesky post URI mismatch')
            rkey = uri[len(prefix):]
            if not RECORD_KEY.fullmatch(rkey):
                raise ValueError('invalid Bluesky record key')
            cid = post.get('cid')
            if not isinstance(cid, str) or not cid or len(cid) > 256:
                raise ValueError('invalid Bluesky post CID')
            indexed_at = post.get('indexedAt')
            if not isinstance(indexed_at, str) or not indexed_at:
                raise ValueError('missing Bluesky indexedAt')
            timestamp(indexed_at)
            text = record.get('text')
            if not isinstance(text, str) or len(text) > 3000:
                raise ValueError('invalid Bluesky post text')
            created_at = record.get('createdAt')
            if not isinstance(created_at, str) or not created_at:
                raise ValueError('missing Bluesky createdAt')
            published_at = timestamp(created_at)
            if not text.strip():
                continue
            title_text = excerpt(text)
            if not title_text:
                continue
            url = f'https://bsky.app/profile/{handle}/post/{quote(rkey, safe="")}'
            items.append(Item(
                source, url, f'[Bluesky] {handle}: {title_text}', published_at,
                author=handle, version=uri, description=text,
                external_id='bsky-post:' + uri,
            ))
        except (ValueError, TypeError, AttributeError):
            if warnings is not None:
                warnings.append('invalid_bluesky_author_feed_entry')
    return items
