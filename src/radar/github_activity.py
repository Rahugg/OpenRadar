"""Bounded public technical events, never a complete author publication feed."""
import re
from urllib.parse import urlsplit

from radar.core import Item, canonical_url, excerpt, rows

LOGIN = r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?'


def activity_login(endpoint):
    parts = urlsplit(endpoint or '')
    match = re.fullmatch('/users/(' + LOGIN + ')/events/public', parts.path)
    if (parts.scheme != 'https' or parts.netloc != 'api.github.com' or not match
            or parts.query != 'per_page=10' or parts.fragment):
        raise ValueError('expected bounded public GitHub activity endpoint')
    return match[1]


def parse_activity(body, source, *, base_url=None, warnings=None):
    login = activity_login(base_url)
    events = rows(body)
    if len(events) > 10:
        raise ValueError('public activity exceeds reviewed page size')
    items = []
    for event in events:
        if not isinstance(event, dict):
            raise ValueError('invalid public event')
        try:
            if event.get('public') is not True:
                continue
            actor = event.get('actor')
            if not isinstance(actor, dict) or not isinstance(actor.get('login'), str) or actor['login'].lower() != login.lower():
                raise ValueError('event actor mismatch')
            ident = event.get('id')
            if type(ident) not in (str, int) or not re.fullmatch(r'[0-9]{1,24}', str(ident)):
                raise ValueError('invalid event id')
            repo = event.get('repo', {}).get('name')
            if not isinstance(repo, str) or not re.fullmatch(LOGIN + r'/[A-Za-z0-9_.-]{1,100}', repo) or repo.split('/')[1] in ('.', '..'):
                raise ValueError('invalid event repository')
            payload = event.get('payload')
            if not isinstance(payload, dict):
                raise ValueError('invalid event payload')
            url = 'https://github.com/' + repo
            kind, action = event.get('type'), payload.get('action')
            detail = ''
            if kind == 'PushEvent':
                head, before = payload.get('head'), payload.get('before')
                if not isinstance(head, str) or not re.fullmatch('[a-fA-F0-9]{40}', head) or head == '0' * 40:
                    raise ValueError('invalid pushed commit')
                if isinstance(before, str) and re.fullmatch('[a-fA-F0-9]{40}', before) and before != '0' * 40:
                    url += '/compare/' + before + '...' + head
                else:
                    url += '/commit/' + head
                label = 'pushed code'
            elif kind in ('PullRequestEvent', 'IssuesEvent', 'DiscussionEvent'):
                keys = {'PullRequestEvent': ('pull_request', 'pull', 'PR', {'opened', 'closed', 'merged'}),
                        'IssuesEvent': ('issue', 'issues', 'issue', {'opened'}),
                        'DiscussionEvent': ('discussion', 'discussions', 'discussion', {'created'})}
                key, path, noun, actions = keys[kind]
                if action not in actions:
                    continue
                target = payload.get(key, {})
                number = payload.get('number', target.get('number'))
                if type(number) is not int or not 0 < number < 10**12:
                    raise ValueError('invalid event target')
                url += '/' + path + '/' + str(number)
                label, detail = action + ' ' + noun, target.get('title', '')
            elif kind == 'ReleaseEvent' and action == 'published':
                target = payload.get('release', {})
                release_url = canonical_url(target.get('html_url'))
                if not release_url.startswith(url + '/releases/tag/') or urlsplit(release_url).query:
                    raise ValueError('release URL outside event repository')
                url, label = release_url, 'published release'
                detail = target.get('name') or target.get('tag_name') or ''
            else:
                # Stars, forks, follows and unknown types do not make news.
                continue
            if not isinstance(detail, str):
                raise ValueError('invalid activity title')
            if not event.get('created_at'):
                raise ValueError('event timestamp missing')
            body = target.get('body', '') if kind in ('PullRequestEvent', 'IssuesEvent', 'DiscussionEvent') else ''
            if not isinstance(body, str):
                raise ValueError('invalid activity body')
            excerpted_body = excerpt(body[:10000]) if body else ''
            description = (
                excerpted_body + '\n\nGitHub activity is not proof of authorship of all linked code or discussion.'
                if excerpted_body else
                'GitHub activity metadata only; this event does not include substantive publication text. '
                'Actor identity is not proof of authorship of linked code or discussion.'
            )
            title = f'[GitHub activity] {login} {label} · {repo}'
            if detail:
                title += ': ' + excerpt(detail[:20000])
            items.append(Item(source, url, title, event['created_at'], author=login,
                              version='event:' + str(ident), external_id='github-event:' + str(ident),
                              description=description))
        except (ValueError, TypeError, AttributeError):
            if warnings is not None:
                warnings.append('invalid_public_activity_entry')
    return items
