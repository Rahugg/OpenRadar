"""Explicitly scoped linked publications. Permission is separate from RSS access."""
import hashlib
import re
from html.parser import HTMLParser
from urllib.parse import urlsplit, urljoin

from radar.core import MAX_BYTES, MAX_PUBLICATION_CHARS, Item, canonical_url, clean_text

DENIED_SEGMENTS={'admin','account','login','logout','signin','signup','oauth','graphql','api','settings'}


def valid_paths(paths):
    return isinstance(paths,list) and 1<=len(paths)<=8 and all(
        isinstance(path,str) and 2<=len(path)<=120 and path.endswith('/') and
        re.fullmatch(r'/[A-Za-z0-9/_-]+/',path) and '//' not in path and
        not any(segment in DENIED_SEGMENTS for segment in path.split('/')) for path in paths) and len(set(paths))==len(paths)


def scope_allows(plan, target):
    try:
        url=canonical_url(target);parts=urlsplit(url);feed=urlsplit(plan['endpoint'])
    except (ValueError,TypeError):return False
    paths=plan.get('article_paths',[])
    return bool(valid_paths(paths) and plan.get('article_policy_evidence') and url==target and url!=plan['endpoint']
        and parts.netloc==feed.netloc and not parts.query and not parts.fragment and '%' not in parts.path
        and '\\' not in parts.path and not any(p in {'.','..'}|DENIED_SEGMENTS for p in parts.path.split('/'))
        and any(parts.path.startswith(prefix) and len(parts.path)>len(prefix) for prefix in paths))


def initialize(con):
    with con:
        con.execute('CREATE TABLE IF NOT EXISTS article_scope_proofs ('
            'radar TEXT, source TEXT, fingerprint TEXT, parent TEXT, url TEXT, depth INTEGER NOT NULL, '
            'PRIMARY KEY(radar,source,fingerprint,parent,url))')
        con.execute('CREATE TABLE IF NOT EXISTS linked_article_checks ('
            'radar TEXT, source TEXT, fingerprint TEXT, url TEXT, state TEXT NOT NULL, '
            'checked_at REAL NOT NULL, next_at REAL, error_code TEXT, '
            'PRIMARY KEY(radar,source,fingerprint,url))')


def authorize(reader, source, url):
    plan=reader.plans[source]
    if not scope_allows(plan,url):raise ValueError('article outside explicitly reviewed paths')
    initialize(reader.con)
    proof=reader.con.execute('SELECT 1 FROM article_scope_proofs WHERE radar=? AND source=? AND fingerprint=? AND url=? AND depth<=2',
                            (reader.scope,source,plan['fingerprint'],url)).fetchone()
    if not proof:raise ValueError('article was not explicitly linked by collected approved material')


def remember(reader, item, url, *, depth=0):
    """A model response is never an eligible parent observation."""
    initialize(reader.con)
    if depth>2:return
    parents=[ch for ch,_,_ in item.channel_provenance if ch in reader.plans and ch in reader.approved() and reader.gate(ch) is None]
    if not parents:return
    marks=','.join('?' for _ in parents)
    observed=reader.con.execute('SELECT 1 FROM items i JOIN observations o ON i.identity=o.identity '
        'JOIN observation_channels c ON c.identity=o.identity AND c.source=o.source AND c.external_id=o.external_id '
        f'WHERE i.url=? AND o.source=? AND o.external_id=? AND c.channel IN ({marks}) LIMIT 1',
        (item.url,item.source,item.external_id,*parents)).fetchone()
    if not observed:return
    for source,plan in reader.plans.items():
        if source not in reader.approved() or reader.gate(source) is not None or not scope_allows(plan,url):continue
        with reader.con:
            reader.con.execute('INSERT OR IGNORE INTO article_scope_proofs VALUES (?,?,?,?,?,?)',
                (reader.scope,source,plan['fingerprint'],item.url,url,depth))


def parse_article(body, source, url, *, fallback_title='', fallback_date=None):
    """Read public article/main text only. No JS, cookies, forms or paywall steps."""
    if not isinstance(body,bytes) or len(body)>MAX_BYTES:raise ValueError('article response size')
    text=body.decode('utf-8',errors='strict')
    class Article(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.stack=[];self.article=[];self.main=[];self.headings=[];self.author='';self.date=None;self.canonical=None
        def handle_starttag(self,tag,attrs):
            a=dict(attrs)
            if len(self.stack)>64:raise ValueError('article complexity')
            if tag=='meta':
                key=a.get('property') or a.get('name')
                if key=='author':self.author=a.get('content','')
                if key in ('article:published_time','datePublished'):self.date=a.get('content')
                if key=='og:url':self.canonical=a.get('content')
            if tag=='link' and a.get('rel')=='canonical':self.canonical=a.get('href')
            if tag in ('meta','link','img','input','br','hr','source','wbr'):return
            self.stack.append(tag)
            if tag in ('p','div','li','pre','h1','h2','h3'):
                if 'article' in self.stack:self.article.append('\n\n')
                if 'main' in self.stack:self.main.append('\n\n')
            if tag=='time' and 'article' in self.stack and not self.date:self.date=a.get('datetime')
            if tag=='a' and ('article' in self.stack or 'main' in self.stack):
                href=urljoin(url,a.get('href',''))
                if href.startswith('https://'):
                    try:self.handle_data(' ('+canonical_url(href)+') ')
                    except ValueError:pass
        def handle_endtag(self,tag):
            if tag in self.stack:
                index=len(self.stack)-1-self.stack[::-1].index(tag)
                self.stack=self.stack[:index]
        def handle_data(self,data):
            if any(tag in self.stack for tag in ('script','style','nav','footer','header','aside','form','svg')):return
            if 'article' in self.stack:self.article.append(data)
            if 'main' in self.stack:self.main.append(data)
            if 'h1' in self.stack and ('article' in self.stack or 'main' in self.stack):self.headings.append(data)
    parser=Article();parser.feed(text);parser.close()
    if parser.canonical and canonical_url(urljoin(url,parser.canonical))!=url:raise ValueError('article canonical identity mismatch')
    raw=clean_text(''.join(parser.article or parser.main),limit=MAX_PUBLICATION_CHARS)
    content='\n\n'.join(' '.join(part.split()) for part in raw.split('\n\n') if part.strip())
    if len(content)<80 or re.search(r'subscribe to (?:continue|read)|sign in to continue|log ?in to continue',content,re.I):
        raise ValueError('article unavailable or access gated')
    title=' '.join(parser.headings).strip() or fallback_title
    if not title:raise ValueError('article title unavailable')
    return Item(source,url,title,parser.date or fallback_date,author=parser.author,
                description=content,external_id='article:'+hashlib.sha256(url.encode()).hexdigest())


def collect_linked(reader, *, start, end, limit=4):
    """Resume current-window observed links, one page/service per pass.

    Failures are retained per URL. Feed coverage and article coverage stay separate.
    No recursion, new approvals, redirects, or model-generated destinations.
    """
    from dataclasses import replace
    from datetime import datetime, timezone
    initialize(reader.con)
    lower=datetime.fromtimestamp(start,timezone.utc).isoformat()
    upper=datetime.fromtimestamp(end,timezone.utc).isoformat()
    rows=reader.con.execute('SELECT DISTINCT p.source,p.fingerprint,p.url,c.state,c.next_at '
        'FROM article_scope_proofs p JOIN items i ON i.url=p.parent JOIN observations o ON o.identity=i.identity '
        'LEFT JOIN linked_article_checks c ON c.radar=p.radar AND c.source=p.source AND c.fingerprint=p.fingerprint AND c.url=p.url '
        'WHERE p.radar=? AND COALESCE(o.published_at,o.submitted_at)>=? AND COALESCE(o.published_at,o.submitted_at)<=? '
        'ORDER BY COALESCE(c.checked_at,0),p.source,p.url LIMIT 2001',(reader.scope,lower,upper)).fetchall()
    outcomes=[];items=[];services=set();processed=0;pending=0;deadlines=[];before=reader.attempts
    for source,fp,url,state,next_at in rows[:2000]:
        plan=reader.plans.get(source)
        if not plan or plan['fingerprint']!=fp or source not in reader.approved() or reader.gate(source) is not None:continue
        if state in ('fetched','cached','unchanged','restricted','stale','invalid'):
            outcomes.append({'source':source,'url':url,'state':state,'next_at':next_at})
            continue
        if next_at and next_at>reader.now():
            pending+=1;deadlines.append(next_at);continue
        if processed>=limit or plan['service'] in services:
            pending+=1;deadlines.append(reader.now()+30);continue
        services.add(plan['service']);processed+=1
        result=reader.fetch(source,article_url=url)
        state=result.state;error=result.error_code;next_at=result.next_at
        if state in ('fetched','cached','unchanged'):
            try:
                item=parse_article(result.body,plan['record_ids'][0],url)
                # A publisher's link does not prove the linked article's author.
                item=replace(item,channel_provenance=tuple((source,record,False) for record in plan['record_ids']))
                reader.store.save_items([item]);items.append(item)
            except (ValueError,UnicodeError):state='invalid';error='article_parse_failed'
        elif state not in ('restricted','stale'):
            pending+=1
            if next_at is not None:deadlines.append(max(next_at,reader.now()+5))
        with reader.con:
            reader.con.execute('INSERT OR REPLACE INTO linked_article_checks VALUES (?,?,?,?,?,?,?,?)',
                (reader.scope,source,fp,url,state,reader.now(),next_at,error))
        outcomes.append({'source':source,'url':url,'state':state,'error_code':error,'next_at':next_at})
    return items,{'outcomes':outcomes,'pending':pending,'truncated':len(rows)>2000,
                  'next_at':min(deadlines) if deadlines else None,'attempts':reader.attempts-before}


def pending_summary(reader, *, start, end):
    """Read pending linked-publication work without dispatching article requests."""
    from datetime import datetime, timezone
    initialize(reader.con)
    lower=datetime.fromtimestamp(start,timezone.utc).isoformat()
    upper=datetime.fromtimestamp(end,timezone.utc).isoformat()
    rows=reader.con.execute('SELECT DISTINCT p.source,p.fingerprint,p.url,c.state,c.next_at '
        'FROM article_scope_proofs p JOIN items i ON i.url=p.parent '
        'JOIN observations o ON o.identity=i.identity '
        'LEFT JOIN linked_article_checks c ON c.radar=p.radar AND c.source=p.source AND c.fingerprint=p.fingerprint AND c.url=p.url '
        'WHERE p.radar=? AND COALESCE(o.published_at,o.submitted_at)>=? AND COALESCE(o.published_at,o.submitted_at)<=? '
        'ORDER BY COALESCE(c.checked_at,0),p.source,p.url LIMIT 2001',
        (reader.scope,lower,upper)).fetchall()
    pending=0;deadlines=[]
    for source,fingerprint,_url,state,next_at in rows[:2000]:
        plan=reader.plans.get(source)
        if not plan or plan.get('fingerprint')!=fingerprint or source not in reader.approved() or reader.gate(source) is not None:
            continue
        if state in ('fetched','cached','unchanged','restricted','stale','invalid'):
            continue
        if next_at and next_at>reader.now():
            pending+=1;deadlines.append(next_at)
        else:
            pending+=1;deadlines.append(reader.now()+30)
    return {'outcomes':[],'pending':pending,'truncated':len(rows)>2000,
            'next_at':min(deadlines) if deadlines else None,'attempts':0}
