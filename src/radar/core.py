"""Bounded offline normalization and persistence. No transport is implemented."""

import hashlib
import ipaddress
import json
import os
import re
import sqlite3
import stat
from contextlib import nullcontext
from html.parser import HTMLParser
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit, urljoin, parse_qsl
from xml.etree.ElementTree import TreeBuilder
from xml.parsers import expat

MAX_BYTES = 2 * 1024 * 1024
MAX_PUBLICATION_CHARS = 200000
MAX_JSON_DEPTH = 64


def unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate JSON field')
        result[key] = value
    return result


def parse_json(body):
    if not isinstance(body, bytes) or len(body) > MAX_BYTES:
        raise ValueError('invalid input size')
    depth = 0
    in_string = escaped = False
    for byte in body:
        if in_string:
            if escaped:
                escaped = False
            elif byte == 0x5c:
                escaped = True
            elif byte == 0x22:
                in_string = False
        elif byte == 0x22:
            in_string = True
        elif byte in (0x5b, 0x7b):
            depth += 1
            if depth > MAX_JSON_DEPTH:
                raise ValueError('JSON nesting limit')
        elif byte in (0x5d, 0x7d):
            depth -= 1
    try:
        return json.loads(body, object_pairs_hook=unique_pairs,
                          parse_constant=lambda _: reject('invalid JSON constant'))
    except (UnicodeError, RecursionError, json.JSONDecodeError) as exc:
        raise ValueError('invalid JSON') from exc


def reject(message):
    raise ValueError(message)


def canonical_url(value):
    # Output link validation only; never use this as a transport SSRF control.
    if not isinstance(value, str) or len(value) > 2048 or re.search(r'[\x00-\x20\x7f\\<>]', value):
        raise ValueError('unsafe item URL')
    u = urlsplit(value)
    if u.scheme != 'https' or not u.hostname or u.username or u.password or u.port not in (None, 443):
        raise ValueError('unsafe item URL')
    secret_keys = {'api_key', 'apikey', 'access_token', 'refresh_token', 'authorization', 'token', 'password', 'x-amz-credential', 'x-amz-signature'}
    if any(key.lower() in secret_keys for key, _ in parse_qsl(u.query, keep_blank_values=True)):
        raise ValueError('credential-bearing item URL')
    host = u.hostname.encode('idna').decode('ascii').lower().rstrip('.')
    if host == 'localhost' or host.endswith(('.localhost', '.local', '.internal')):
        raise ValueError('local item URL')
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        address = None
    if address is not None and not address.is_global:
        raise ValueError('nonpublic item URL')
    if ':' in host:
        host = '[' + host + ']'
    return urlunsplit(('https', host, u.path or '/', u.query, ''))


def clean_text(value, *, limit=20000):
    if not isinstance(value, str) or len(value) > limit:
        raise ValueError('invalid text')
    return ''.join(c for c in value if c.isprintable() or c in '\n\t').strip()


def publication_text(value):
    class Text(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.parts, self.ignore = [], 0
            self.links = []
        def handle_starttag(self, tag, attrs):
            if tag == 'a':
                href=dict(attrs).get('href','')
                try:self.links.append(canonical_url(href) if href.startswith('https://') else None)
                except ValueError:self.links.append(None)
            if tag in ('script', 'style'): self.ignore += 1
            if tag in ('p','div','br','pre','li','h1','h2','h3'): self.parts.append('\n\n')
        def handle_endtag(self, tag):
            if tag == 'a' and self.links:
                href=self.links.pop()
                if href and not self.ignore:self.parts.append(' ('+href+')')
            if tag in ('script', 'style') and self.ignore: self.ignore -= 1
            if tag in ('p','div','pre','li','h1','h2','h3'): self.parts.append('\n\n')
        def handle_data(self, data):
            if not self.ignore: self.parts.append(data)
    value = clean_text(value,limit=MAX_PUBLICATION_CHARS)
    text = Text(); text.feed(value)
    return '\n\n'.join(' '.join(part.split()) for part in ''.join(text.parts).split('\n\n') if part.strip())


def excerpt(value):
    return ' '.join(publication_text(value).split())[:500]


def timestamp(value):
    if value is None or value == '':
        return None
    if not isinstance(value, str):
        raise ValueError('invalid timestamp')
    try:
        dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        try:
            dt = parsedate_to_datetime(value)
        except (ValueError, TypeError, OverflowError) as exc:
            raise ValueError('invalid timestamp') from exc
    if dt.tzinfo is None:
        raise ValueError('timestamp needs timezone')
    return dt.astimezone(timezone.utc).isoformat()


@dataclass(frozen=True)
class Item:
    source: str
    url: str
    title: str
    published_at: str | None = None
    submitted_at: str | None = None
    author: str = ''
    version: str = ''
    description: str = ''
    external_id: str = ''
    channel_provenance: tuple = ()

    def __post_init__(self):
        object.__setattr__(self, 'url', canonical_url(self.url))
        for field in ('source', 'title', 'author', 'version', 'description', 'external_id'):
            object.__setattr__(self, field, clean_text(getattr(self, field),limit=MAX_PUBLICATION_CHARS if field=='description' else 20000))
        if not self.title or not self.source:
            raise ValueError('missing title or source')
        for field in ('published_at', 'submitted_at'):
            object.__setattr__(self, field, timestamp(getattr(self, field)))

    @property
    def identity(self):
        return hashlib.sha256((self.url + '\0' + self.version).encode()).hexdigest()


def parse_feed(body, source, *, base_url=None, warnings=None, arxiv=False):
    if not isinstance(body, bytes) or len(body) > MAX_BYTES:
        raise ValueError('invalid feed size')
    if expat.version_info < (2, 7, 2):
        raise ValueError('Expat >=2.7.2 required for untrusted XML')
    builder = TreeBuilder()
    parser = expat.ParserCreate(namespace_separator='}')
    depth = count = 0

    def name(tag):
        return '{' + tag if '}' in tag else tag

    def start(tag, attrs):
        nonlocal depth, count
        depth += 1
        count += 1
        if depth > 32 or count > 5000:
            reject('feed complexity limit')
        builder.start(name(tag), {name(k): v for k, v in attrs.items()})

    def end(tag):
        nonlocal depth
        builder.end(name(tag))
        depth -= 1

    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.CharacterDataHandler = builder.data
    parser.StartDoctypeDeclHandler = lambda *args: reject('DTD forbidden')
    parser.EntityDeclHandler = lambda *args: reject('entities forbidden')
    parser.ExternalEntityRefHandler = lambda *args: reject('external entity forbidden')
    try:
        parser.Parse(body, True)
        root = builder.close()
    except expat.ExpatError as exc:
        raise ValueError('invalid XML') from exc
    local = lambda tag: tag.rsplit('}', 1)[-1]
    rss_one = root.tag == '{http://www.w3.org/1999/02/22-rdf-syntax-ns#}RDF'
    if local(root.tag) not in ('rss', 'feed') and not rss_one:
        raise ValueError('unsupported feed format')
    entries = [e for e in root.iter() if local(e.tag) in ('item', 'entry')]
    if len(entries) > 100:
        entries = entries[:100]
        if warnings is not None:
            warnings.append('feed entries truncated')
    def content_field(element):
        if local(element.tag) in ('script','style'):
            return ''
        parts=[element.text or '']
        for child in element:
            block=local(child.tag) in ('p','div','br','pre','li','h1','h2','h3')
            parts.extend(['\n\n' if block else '',content_field(child),'\n\n' if block else '',child.tail or ''])
        if local(element.tag)=='a' and element.get('href','').startswith('https://'):
            try:parts.append(' ('+canonical_url(element.get('href'))+')')
            except ValueError:pass
        return ''.join(parts)

    items = []
    for e in entries:
        fields = {local(c.tag): (content_field(c) if local(c.tag) in ('content','encoded','description','summary') else ''.join(c.itertext())).strip() for c in e}
        url = fields.get('link')
        if not url and local(e.tag)=='item':
            guid=next((child for child in e if local(child.tag)=='guid'),None)
            if guid is not None and guid.get('isPermaLink','true').lower()=='true':
                candidate=fields.get('guid','')
                if candidate.startswith('https://'):url=candidate
        if local(e.tag) == 'entry':
            links = [c for c in e if local(c.tag) == 'link' and c.get('rel', 'alternate') == 'alternate']
            url = links[0].get('href') if links else None
        try:
            if arxiv and isinstance(url, str) and re.fullmatch(r'http://arxiv\.org/abs/[A-Za-z0-9./_-]+', url):
                url = 'https' + url[4:]
            if not url:
                raise ValueError('entry lacks original URL')
            items.append(Item(source, urljoin(base_url, url) if base_url else url, fields.get('title', ''), fields.get('pubDate') or fields.get('published') or fields.get('date'), author=fields.get('author') or fields.get('creator',''), description=publication_text(fields.get('encoded') or fields.get('content') or fields.get('description') or fields.get('summary') or ''), external_id=fields.get('guid') or fields.get('id') or ''))
        except ValueError:
            if warnings is not None:
                warnings.append('invalid entry skipped')
    return items


def parse_json_feed(body, source, *, base_url=None, warnings=None):
    feed = parse_json(body)
    if (not isinstance(feed, dict) or feed.get('version') not in
            ('https://jsonfeed.org/version/1', 'https://jsonfeed.org/version/1.1')
            or not isinstance(feed.get('items'), list) or len(feed['items']) > 100):
        raise ValueError('invalid JSON Feed')
    pending = [(feed, 0)]
    nodes = 0
    while pending:
        value, depth = pending.pop()
        nodes += 1
        if depth > 32 or nodes > 10000:
            raise ValueError('JSON Feed complexity limit')
        if isinstance(value, (dict, list)):
            children = value.values() if isinstance(value, dict) else value
            if len(children) > 10000 - len(pending):
                raise ValueError('JSON Feed complexity limit')
            pending.extend((child, depth + 1) for child in children)
    items = []
    for entry in feed['items']:
        try:
            if not isinstance(entry, dict) or not isinstance(entry.get('id'), str) or not entry['id']:
                raise ValueError('invalid JSON Feed item')
            author = entry.get('author', {})
            if 'authors' in entry:
                if not isinstance(entry['authors'], list):
                    raise ValueError('invalid JSON Feed authors')
                author = next(iter(entry['authors']), {})
            if not isinstance(author, dict):
                raise ValueError('invalid JSON Feed author')
            description = publication_text(entry.get('content_text') or entry.get('content_html') or entry.get('summary') or '')
            items.append(Item(source, entry.get('url') or entry.get('external_url'), entry.get('title') or description[:200],
                              entry.get('date_published'), author=author.get('name', ''), description=description,
                              external_id=entry['id']))
        except ValueError:
            if warnings is not None:
                warnings.append('invalid entry skipped')
    return items


def rows(body):
    value = parse_json(body)
    if not isinstance(value, list) or len(value) > 100:
        raise ValueError('expected at most 100 records')
    return value


def parse_releases(body, source):
    items = []
    for row in rows(body):
        if not isinstance(row, dict):
            raise ValueError('invalid release')
        if row.get('draft') is True:
            continue
        if not isinstance(row.get('tag_name'), str) or not row['tag_name']:
            raise ValueError('release lacks version')
        author = row.get('author') or {}
        if not isinstance(author, dict): raise ValueError('invalid release author')
        body = row.get('body') or ''
        if not isinstance(body, str): raise ValueError('invalid release text')
        items.append(Item(source, row.get('html_url'), row.get('name') or row['tag_name'], row.get('published_at'), version=row['tag_name'], author=author.get('login') or '', description=excerpt(body[:20000]), external_id='release:' + str(row.get('id', row['tag_name']))))
    return items


def parse_hn(body, source):
    items = []
    for row in rows(body):
        if row is None:
            continue
        if not isinstance(row, dict):
            raise ValueError('invalid HN item')
        if row.get('deleted') or row.get('dead') or row.get('type') != 'story':
            continue
        ident = row.get('id')
        if type(ident) is not int or ident < 1 or type(row.get('time')) is not int:
            raise ValueError('invalid HN identity/time')
        try:
            submitted = datetime.fromtimestamp(row['time'], timezone.utc).isoformat()
        except (ValueError, OverflowError, OSError) as exc:
            raise ValueError('invalid HN time') from exc
        items.append(Item(source, row.get('url') or f'https://news.ycombinator.com/item?id={ident}', row.get('title', ''), submitted_at=submitted, author=row.get('by', ''), external_id=f'hn:{ident}'))
    return items


def markdown(value):
    return re.sub(r'([\\`*_{}\[\]()<>#!|])', r'\\\1', clean_text(value).replace('\n', ' ').replace('\t', ' '))


def ranked_items(items, keywords, *, limit=7):
    dedup = {}
    for item in items:
        previous=dedup.get(item.identity)
        if previous is None or len(item.description)>len(previous.description):
            dedup[item.identity]=item
    return sorted(dedup.values(), key=lambda i: (-sum(k.lower() in (i.title + ' ' + i.description).lower() for k in keywords), -(datetime.fromisoformat(i.published_at or i.submitted_at).timestamp() if i.published_at or i.submitted_at else 0), i.identity))[:limit]


def render_report(items, keywords, *, fixture=False):
    ordered = ranked_items(items, keywords)
    lines = ['# Radar briefing', '', 'SYNTHETIC FIXTURES — not current news.' if fixture else 'Source metadata; no independent verification or AI summary.', '']
    if not ordered:
        lines.append('No items. Coverage failures must be reviewed separately.')
    for item in ordered[:7]:
        # Angle destination avoids Markdown delimiters inside source URLs.
        lines.extend([f'- [{markdown(item.title)}](<{item.url}>)', f'  Source: {markdown(item.source)}; author: {markdown(item.author) or "unknown"}; publication: {item.published_at or "unknown"}; submission: {item.submitted_at or "unknown"}.', '  Evidence: synthetic fixture.' if fixture else '  Evidence: source statement only.'])
        if item.description:
            lines.append('  Source excerpt: ' + markdown(item.description[:500]))
    return '\n'.join(lines) + '\n'


class Store:
    def __init__(self, path):
        self.path = Path(path)
        if self.path.is_symlink() or self.path.parent.is_symlink():
            raise ValueError('unsafe data path')
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        # Do not change permissions on existing user directories.
        st = self.path.parent.stat()
        if st.st_uid != os.getuid() or st.st_mode & 0o077:
            raise ValueError('data directory must be private (0700)')
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        try:
            file_stat = os.fstat(fd)
            if not stat.S_ISREG(file_stat.st_mode) or file_stat.st_uid != os.getuid() or file_stat.st_nlink != 1 or file_stat.st_mode & 0o077:
                raise ValueError('database must be a private owned regular file')
        finally:
            os.close(fd)
        self.con = sqlite3.connect(self.path, timeout=5)
        self.con.execute('PRAGMA foreign_keys=ON')
        self.con.execute('PRAGMA busy_timeout=5000')
        version = self.con.execute('PRAGMA user_version').fetchone()[0]
        if version not in (0, 1, 2, 3):
            self.con.close()
            raise ValueError('unsupported database version')
        with self.con:
            self.con.execute('CREATE TABLE IF NOT EXISTS items (identity TEXT PRIMARY KEY, url TEXT NOT NULL, title TEXT NOT NULL, source TEXT NOT NULL, published_at TEXT, submitted_at TEXT, retrieved_at TEXT NOT NULL, version TEXT NOT NULL)')
            self.con.execute('CREATE TABLE IF NOT EXISTS reports (id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, markdown TEXT NOT NULL)')
            columns = {r[1] for r in self.con.execute('PRAGMA table_info(items)')}
            for column in ('author', 'description', 'first_retrieved_at'):
                if column not in columns:
                    self.con.execute(f"ALTER TABLE items ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")
            self.con.execute("UPDATE items SET first_retrieved_at=retrieved_at WHERE first_retrieved_at=''")
            self.con.execute('CREATE TABLE IF NOT EXISTS observations (identity TEXT NOT NULL REFERENCES items(identity), source TEXT NOT NULL, title TEXT NOT NULL, author TEXT NOT NULL, published_at TEXT, submitted_at TEXT, description TEXT NOT NULL, first_retrieved_at TEXT NOT NULL, retrieved_at TEXT NOT NULL, PRIMARY KEY(identity,source))')
            if 'external_id' not in {r[1] for r in self.con.execute('PRAGMA table_info(observations)')}:
                self.con.execute("CREATE TABLE observations_v3 (identity TEXT NOT NULL REFERENCES items(identity), source TEXT NOT NULL, title TEXT NOT NULL, author TEXT NOT NULL, published_at TEXT, submitted_at TEXT, description TEXT NOT NULL, first_retrieved_at TEXT NOT NULL, retrieved_at TEXT NOT NULL, external_id TEXT NOT NULL, PRIMARY KEY(identity,source,external_id))")
                self.con.execute("INSERT INTO observations_v3 SELECT identity,source,title,author,published_at,submitted_at,description,first_retrieved_at,retrieved_at,'' FROM observations")
                self.con.execute('DROP TABLE observations')
                self.con.execute('ALTER TABLE observations_v3 RENAME TO observations')
            self.con.execute('CREATE TABLE IF NOT EXISTS observation_channels (identity TEXT, source TEXT, external_id TEXT, channel TEXT, record_id TEXT, author_channel INTEGER NOT NULL, PRIMARY KEY(identity,source,external_id,channel,record_id), FOREIGN KEY(identity,source,external_id) REFERENCES observations(identity,source,external_id))')
            if version < 3:
                self.con.execute("INSERT OR IGNORE INTO observations SELECT identity,source,title,author,published_at,submitted_at,description,first_retrieved_at,retrieved_at,'' FROM items")
            self.con.execute('PRAGMA user_version=3')

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.con.close()

    def save_items(self, items, *, transactional=True):
        added = duplicate = 0
        now = datetime.now(timezone.utc).isoformat()
        with self.con if transactional else nullcontext():
            for item in items:
                exists = self.con.execute('SELECT 1 FROM items WHERE identity=?', (item.identity,)).fetchone() is not None
                self.con.execute('INSERT INTO items(identity,url,title,source,published_at,submitted_at,retrieved_at,version,author,description,first_retrieved_at) VALUES (?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(identity) DO UPDATE SET title=excluded.title,source=excluded.source,author=excluded.author,description=excluded.description,published_at=excluded.published_at,submitted_at=excluded.submitted_at,retrieved_at=excluded.retrieved_at', (item.identity, item.url, item.title, item.source, item.published_at, item.submitted_at, now, item.version, item.author, item.description, now))
                self.con.execute('INSERT INTO observations VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT(identity,source,external_id) DO UPDATE SET title=excluded.title,author=excluded.author,published_at=excluded.published_at,submitted_at=excluded.submitted_at,description=excluded.description,retrieved_at=excluded.retrieved_at', (item.identity, item.source, item.title, item.author, item.published_at, item.submitted_at, item.description, now, now, item.external_id))
                self.con.executemany('INSERT OR REPLACE INTO observation_channels VALUES (?,?,?,?,?,?)',
                                     ((item.identity, item.source, item.external_id, channel, record, author)
                                      for channel, record, author in item.channel_provenance))
                added += not exists
                duplicate += exists
        return added, duplicate

    def save(self, items, report, *, transactional=True):
        with self.con if transactional else nullcontext():
            added, duplicate = self.save_items(items, transactional=False)
            now = datetime.now(timezone.utc).isoformat()
            self.con.execute('INSERT INTO reports(created_at,markdown) VALUES (?,?)', (now, report))
        return added, duplicate
