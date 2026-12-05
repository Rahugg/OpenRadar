"""Synthetic public events and temporary data only; no live networking."""
import copy
import contextlib
import hashlib
import io
import json
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from radar.app import Application
from radar.channels import ADAPTERS, registry_fingerprints
from radar.delivery import _handle_bot_action
from radar.net import Response

ENDPOINT='https://api.github.com/users/fixture-author/events/public?per_page=10'
BSKY_ENDPOINT=('https://public.api.bsky.app/xrpc/app.bsky.feed.getAuthorFeed?actor=thorstenball.com'
               '&limit=10&filter=posts_and_replies_only&includePins=false')


def technical_run(app,sources):
    """Retained activity adapter is tested in a custom radar, not the newspaper."""
    if not any(r['id']=='technical' for r in app.list_radars()):
        app.duplicate('ai-engineering','technical')
    app.select_channels('technical')
    for source in sources:app.approve(source)
    return app.run('technical',sources)


def event(kind='PushEvent', **updates):
    return {'id':'1001','type':kind,'public':True,'actor':{'login':'fixture-author'},
            'repo':{'name':'fixture/project'},'created_at':'2026-12-02T01:00:00Z',
            'payload':{'head':'a'*40,'before':'b'*40,'ref':'refs/heads/main'},**updates}


def bsky_post(handle='thorstenball.com', did='did:plc:thorsten', rkey='3lq5abc123456',
              text='A post about software', created_at='2026-12-02T01:00:00Z'):
    return {'post': {
        'uri':f'at://{did}/app.bsky.feed.post/{rkey}',
        'cid':'bafyrei-fixture',
        'author':{'did':did,'handle':handle},
        'record':{'text':text,'createdAt':created_at},
        'indexedAt':'2026-12-02T01:01:00Z',
    }}


class BlueskyParserTests(unittest.TestCase):
    def parse(self, feed):
        return ADAPTERS['bsky_author_feed'](
            json.dumps({'feed':feed}).encode(), 'people:thorstenball',
            base_url=BSKY_ENDPOINT, warnings=[])

    def test_original_posts_keep_author_time_and_safe_permalink(self):
        post=bsky_post()
        rows=[post, {'post':bsky_post(rkey='3lq5abc123457'), 'reason':{'by':{}}}]
        item=self.parse(rows)[0]
        self.assertEqual(item.author,'thorstenball.com')
        self.assertEqual(item.published_at,'2026-12-02T01:00:00+00:00')
        self.assertEqual(item.url,'https://bsky.app/profile/thorstenball.com/post/3lq5abc123456')
        self.assertEqual(item.external_id,'bsky-post:at://did:plc:thorsten/app.bsky.feed.post/3lq5abc123456')
        self.assertEqual(item.description,'A post about software')

    def test_mismatched_authors_are_skipped_and_media_only_posts_are_not_articles(self):
        warnings=[]
        feed=[bsky_post(handle='other.example',did='did:plc:other'),
              bsky_post(rkey='3lq5abc123457',text='')]
        items=ADAPTERS['bsky_author_feed'](
            json.dumps({'feed':feed}).encode(), 'people:thorstenball',
            base_url=BSKY_ENDPOINT, warnings=warnings)
        self.assertEqual(items,[])
        self.assertEqual(warnings,['invalid_bluesky_author_feed_entry'])

    def test_endpoint_and_page_bounds_are_enforced(self):
        with self.assertRaises(ValueError):
            ADAPTERS['bsky_author_feed'](
                b'{"feed":[]}', 'people:thorstenball',
                base_url=BSKY_ENDPOINT.replace('limit=10','limit=11'))
        with self.assertRaises(ValueError):
            self.parse([bsky_post(rkey=f'3lq5abc1234{i:02d}') for i in range(11)])


class ActivityParserTests(unittest.TestCase):
    def parse(self, events):
        return ADAPTERS['github_activity'](json.dumps(events).encode(),'people:fixture',base_url=ENDPOINT,warnings=[])

    def test_original_activity_has_actor_event_time_and_stable_identity(self):
        item=self.parse([event()])[0]
        self.assertEqual(item.author,'fixture-author')
        self.assertIn('pushed',item.title)
        self.assertIn('GitHub activity',item.title)
        self.assertEqual(item.published_at,'2026-12-02T01:00:00+00:00')
        self.assertEqual(item.external_id,'github-event:1001')
        self.assertEqual(item.url,'https://github.com/fixture/project/compare/'+('b'*40)+'...'+('a'*40))
        self.assertEqual(self.parse([event()])[0].identity,item.identity)
        self.assertNotEqual(self.parse([event(id='1002')])[0].identity,item.identity)
        self.assertIn('not proof of authorship',item.description)

    def test_public_exact_actor_only_no_social_noise_or_arbitrary_urls(self):
        rows=[event(public=False),event(actor={'login':'someone-else'}),event('WatchEvent'),
              event(repo={'name':'fixture/../bad'}),event(payload={'head':'bad'}),
              event('ReleaseEvent',payload={'action':'published','release':{'html_url':'https://evil.example/', 'tag_name':'v1'}})]
        self.assertEqual(self.parse(rows),[])
        self.assertEqual(len(self.parse([event(actor={'login':'Fixture-Author'})])),1)

    def test_pr_creation_release_and_issue_are_bounded_and_labeled(self):
        pr=event('PullRequestEvent',payload={'action':'opened','number':12,'pull_request':{'title':'Agent evaluator','user':{'login':'fixture-author'}}})
        release=event('ReleaseEvent',id=1003,payload={'action':'published','release':{'html_url':'https://github.com/fixture/project/releases/tag/v1','tag_name':'v1','name':'Release'}})
        issue=event('IssuesEvent',id='1004',payload={'action':'opened','issue':{'number':3,'title':'Agent evaluation failure'}})
        items=self.parse([pr,release,issue])
        self.assertEqual(len(items),3)
        self.assertEqual(items[0].url,'https://github.com/fixture/project/pull/12')
        self.assertIn('opened PR',items[0].title)
        self.assertIn('published release',items[1].title)
        self.assertEqual(items[2].url,'https://github.com/fixture/project/issues/3')
        for rows in ([event()]*11,{'unexpected':'object'},[None]):
            with self.subTest(rows=rows),self.assertRaises(ValueError):self.parse(rows)
        with self.assertRaises(ValueError):
            ADAPTERS['github_activity'](b'[]','fixture',base_url=ENDPOINT.replace('/public',''))


class PeopleRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.data=Path(self.tmp.name)/'data'
        deny=patch.object(socket.socket,'connect',side_effect=AssertionError('live network forbidden'))
        deny.start();self.addCleanup(deny.stop)

    def app(self,**kwargs):return Application(self.data,**kwargs)

    def test_people_audit_lists_all_originals_without_fetching_or_approval(self):
        with self.app() as app:
            data=app.people_coverage('ai-engineering')
            self.assertEqual(data['total'],101)
            self.assertGreaterEqual(data['eligible_people'],2)
            self.assertEqual(data['approved_people'],0)
            self.assertEqual(data['observed_people'],0)
            self.assertEqual(app.attempts,0)
            self.assertFalse(app.approved())
            gaps=[r for r in data['people'] if not r['eligible_channels']]
            self.assertTrue(gaps)
            self.assertTrue(all(r['reason'] for r in gaps))
            review=app.people_review('ai-engineering')
            self.assertTrue(all(p['author_record_ids'] for p in review['channels']))
            self.assertNotIn('github-codex',{p['id'] for p in review['channels']})

    def test_durable_research_accounts_for_budget_and_every_original_person(self):
        root=Path(__file__).resolve().parents[1]
        if not (root/'docs/people-research-2026-12-02.json').is_file() or not (root/'docs/review/people-research-followup-2026-12-02.json').is_file():
            self.skipTest('private people-research audit records are not part of the public repository')
        ledger=json.loads((root/'docs/people-research-2026-12-02.json').read_text())
        followup=json.loads((root/'docs/review/people-research-followup-2026-12-02.json').read_text())
        people=json.loads((root/'presets/ai-engineering/people.yaml').read_text())['entries']
        original={r['baseline_id'] for r in json.loads((root/'presets/ai-engineering/identity-baseline.json').read_text())['records'] if r['registry']=='people'}
        self.assertEqual({r['record_id'] for r in ledger['people_findings']},original)
        self.assertTrue(original <= {'people:'+p['id'] for p in people})
        self.assertEqual(len(ledger['documents']),120)
        self.assertEqual(len({d['url'] for d in ledger['documents']}),120)
        self.assertLessEqual(len(ledger['search_queries']),30)
        self.assertEqual(len(ledger['batches']),6)
        for batch in range(1,7):self.assertEqual(sum(d['batch']==batch for d in ledger['documents']),20)
        self.assertTrue(all(p['enabled'] is False for p in ledger['people_findings']))
        self.assertEqual(followup['totals']['document_attempts_used'],58)
        self.assertEqual(len(followup['documents']),52)
        self.assertEqual(followup['totals']['search_queries_used'],30)
        self.assertLessEqual(followup['totals']['search_queries_used'],followup['authorization']['maximum_search_queries'])
        self.assertEqual([b['document_attempts'] for b in followup['batches']],[20,20,10,8])
        self.assertEqual([sum(d['batch']==batch for d in followup['documents']) for batch in range(1,5)],[14,20,10,8])
        self.assertEqual(sum(d['batch']==3 for d in followup['documents']),10)
        followup_docs={d['url'] for d in followup['documents']}
        self.assertTrue({'https://github.com/mrnugget','https://github.com/andrewyng','https://github.com/levelsio',
                         'https://github.com/gergelyorosz','https://github.com/charlierguo','https://github.com/ray-amjad'} <= followup_docs)
        self.assertIn('https://github.com/bluesky-social/atproto/blob/9318bf15b89c4a4c8a070c7e5034d796383cff94/packages/api/lexicons/app/bsky/feed/getAuthorFeed.json',followup_docs)
        self.assertTrue({'https://martinfowler.com/','https://martinfowler.com/robots.txt',
                         'https://birgitta.info/','https://birgitta.info/robots.txt',
                         'https://github.com/paul-gauthier','https://github.com/gerred',
                         'https://gerred.org/','https://gerred.org/robots.txt'} <= followup_docs)
        self.assertEqual(followup['totals']['candidate_feeds_added'],4)
        self.assertEqual(followup['totals']['live_source_smokes'],0)
        self.assertEqual(followup['totals']['runtime_approvals_changed'],0)
        self.assertEqual(followup['totals']['request_budgets_changed'],0)
        self.assertEqual(followup['totals']['cooldowns_changed'],0)
        batch4=json.loads((root/'docs/review/final-execution/batch4-research.json').read_text())
        self.assertEqual(batch4['document_attempts'],8)
        self.assertEqual({row['url'] for row in batch4['attempts']},
                         {d['url'] for d in followup['documents'] if d['batch']==4})
        matrix=json.loads((root/'docs/source-access-matrix.json').read_text())
        matrix_records={row['record_id']:row for row in matrix['records']}
        channels=json.loads((root/'presets/ai-engineering/channels.json').read_text())['entries']
        endpoints={row['endpoint'] for row in channels}
        self.assertEqual(matrix_records['sources:src-014']['canonical_endpoint'],'https://martinfowler.com/feed.atom')
        self.assertEqual(matrix_records['sources:src-015']['canonical_endpoint'],'https://birgitta.info/feed.xml')
        self.assertIn('https://martinfowler.com/feed.atom',endpoints)
        self.assertIn('https://birgitta.info/feed.xml',endpoints)
        self.assertEqual(matrix_records['people:candidate-paul-gauthier']['identity_status'],'unverified')
        documents=ledger['documents']+followup['documents']
        with self.app() as app:
            added={'person-github-mrnugget','person-github-andrewyng','person-github-levelsio',
                   'person-github-gergelyorosz','person-github-charlierguo','person-github-ray-amjad',
                   'person-bsky-thorstenball'}
            self.assertTrue(added <= set(app.plans))
            self.assertFalse(app.approved())
            self.assertEqual(app.attempts,0)
            bsky=app.plans['person-bsky-thorstenball']
            self.assertTrue(bsky['wired'])
            self.assertEqual(bsky['access'],'public_allowed')
            self.assertFalse(bsky['auth_required'])
            self.assertIn('https://github.com/mrnugget',bsky['identity_evidence'])
            self.assertIn('https://public.api.bsky.app/',bsky['endpoint'])
            for plan in app.plans.values():
                if plan['adapter_id']!='github_activity':continue
                login=plan['endpoint'].split('/users/',1)[1].split('/',1)[0]
                profile='https://github.com/'+login
                self.assertEqual(plan['endpoint'],'https://api.github.com/users/'+login+'/events/public?per_page=10')
                self.assertIn(profile,plan['identity_evidence'])
                self.assertTrue(any(d['url']==profile and d['outcome'] in {'opened','opened_primary_page','opened_primary_profile'} for d in documents))

    def test_bsky_author_feed_runs_only_after_local_approval(self):
        calls=[]
        response={'feed':[bsky_post()]}
        def wire(url,headers):
            calls.append(url)
            return Response(200,{'content-type':'application/json','etag':'fixture'},
                            json.dumps(response).encode())
        with self.app(transport=wire) as app:
            ident='person-bsky-thorstenball'
            self.assertNotIn(ident,app.approved())
            self.assertEqual(app.attempts,0)
            app.approve(ident)
            result=app.run('ai-engineering',[ident])
            self.assertEqual(calls,[BSKY_ENDPOINT])
            self.assertEqual(result['attempts'],1)
            self.assertEqual(result['coverage'][0]['state'],'fetched')
            self.assertEqual(result['coverage'][0]['items'],1)
            self.assertEqual(app.con.execute('SELECT DISTINCT service FROM attempts').fetchall(),[('bsky.app',)])

    def test_all_author_endpoints_rotate_under_unchanged_shared_twenty_per_day(self):
        now=[1796176800.0];seen=set();calls=[]
        def wire(url,headers):
            calls.append(url);login=url.split('/users/')[1].split('/')[0]
            return Response(200,{'content-type':'application/json'},json.dumps([event(actor={'login':login},repo={'name':'fixture/Codex'})]).encode())
        for day in range(4):
            with self.app(service_limit=20,now=lambda:now[0],sleep=lambda s:now.__setitem__(0,now[0]+s),jitter=lambda:0,transport=wire) as app:
                authors=[i for i,p in app.plans.items() if p['adapter_id']=='github_activity']
                if day==0:
                    for ident in authors:app.approve(ident)
                before=len(calls);result=technical_run(app,authors)
                self.assertLessEqual(len(calls)-before,20)
                seen.update(r['source'] for r in result['coverage'] if r['state']=='fetched')
                self.assertLessEqual(app.con.execute('SELECT count(*) FROM attempts WHERE service=? AND at>?',('github',now[0]-86400)).fetchone()[0],20)
            now[0]+=86401
        self.assertEqual(seen,set(authors))

    def test_group_confirmation_is_bound_to_exact_radar_and_content(self):
        with self.app() as app:
            review=app.people_review('ai-engineering')
            app.create('other','Other',['agent'])
            with self.assertRaises(ValueError):app.approve_people('other',review['fingerprint'])
            app.select_channels('ai-engineering')
            ident=review['channels'][0]['id'];plan=app.plans[ident]
            old=copy.deepcopy(app.reviewed['channels'])
            next(p for p in app.reviewed['channels']['entries'] if p['id']==ident)['endpoint'] += '&changed=yes'
            with self.assertRaises(ValueError):app.approve_people('ai-engineering',review['fingerprint'])
            self.assertFalse(app.approved())
            app.reviewed['channels']=old
            app.cooldown('github',app.now()+10000)
            app.con.execute('INSERT INTO service_blocks(service,state,owner) VALUES (?,?,?)',('github','restricted',plan['endpoint']));app.con.commit()
            before=app.con.execute('SELECT * FROM cooldowns').fetchall()
            count=app.approve_people('ai-engineering',review['fingerprint'])
            self.assertGreaterEqual(count,2)
            self.assertEqual(app.approve_people('ai-engineering',review['fingerprint']),0)
            self.assertEqual(app.con.execute('SELECT * FROM cooldowns').fetchall(),before)
            self.assertTrue(app.con.execute('SELECT 1 FROM service_blocks').fetchone())
            self.assertEqual(app.attempts,0)
            self.assertNotIn('hn',app.approved())

    def test_telegram_review_never_activates_without_fingerprint_confirmation(self):
        with self.app() as app:
            text,buttons=_handle_bot_action(app,'people:0',chat_id='synthetic')
            self.assertIn('/101',text)
            self.assertIn('GitHub',text)
            text,buttons=_handle_bot_action(app,'people-review',chat_id='synthetic')
            self.assertIn('https://public.api.bsky.app/',text)
            self.assertFalse(app.approved())
            confirm=buttons['inline_keyboard'][0][0]['callback_data']
            self.assertTrue(confirm.startswith('people-confirm:'))
            self.assertLessEqual(len(confirm.encode()),64)
            _handle_bot_action(app,confirm,chat_id='synthetic')
            self.assertGreaterEqual(len(app.approved()),2)
            self.assertEqual(app.attempts,0)

    def test_public_activity_uses_shared_governor_cache_and_author_provenance(self):
        calls=[];clock=[1796176800.0]
        def wire(url,headers):
            calls.append(url)
            login=url.split('/users/')[1].split('/')[0]
            return Response(200,{'content-type':'application/json','etag':'synthetic'},json.dumps([event(actor={'login':login})]).encode())
        with self.app(now=lambda:clock[0],sleep=lambda s:clock.__setitem__(0,clock[0]+s),jitter=lambda:0,transport=wire,service_limit=2) as app:
            sources=[p['id'] for p in app.plans.values() if p['adapter_id']=='github_activity'][:3]
            result=technical_run(app,sources)
            self.assertEqual(result['attempts'],2)
            self.assertIn('deferred_budget',{r['state'] for r in result['coverage']})
            self.assertEqual(len(calls),2)
            self.assertTrue(all('/events/public?per_page=10' in u for u in calls))
            self.assertEqual(app.con.execute('SELECT DISTINCT service FROM attempts').fetchall(),[('github',)])
            self.assertTrue(app.con.execute('SELECT 1 FROM observation_channels WHERE author_channel=1').fetchone())
            served=[row['source'] for row in result['coverage'] if row['state']=='fetched']
            self.assertEqual(len(served),2)
            result=technical_run(app,served)
            self.assertEqual(result['attempts'],0)
            self.assertEqual(result['context']['endpoint_counts']['cached'],2)

class FreePresetApprovalTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name) / 'data'

    def app(self, **kwargs):
        return Application(self.data, **kwargs)

    def test_free_group_includes_projects_and_authors_without_policy_unknown_sources(self):
        with tempfile.TemporaryDirectory() as tmp, Application(Path(tmp)/'data') as app:
            review=app.free_source_review('ai-engineering')
            ids={p['id'] for p in review['channels']}
            self.assertNotIn('github-codex',ids)
            self.assertNotIn('hn',ids)
            self.assertIn('stripe-dev-rss',ids)
            self.assertFalse(any(i.startswith('person-github-') for i in ids))
            self.assertNotIn('person-rss-bruce-schneier',ids)
            self.assertIn('person-rss-birgitta',ids)
            self.assertTrue(all(p['access']=='public_allowed' and p['auth_required'] is False and p['wired'] for p in review['channels']))
            self.assertIn('armin-ronacher-atom',ids)
            self.assertNotIn('latent-space-articles',ids)
            with self.assertRaises(ValueError):app.approve_free_sources('ai-engineering',app.people_review('ai-engineering')['fingerprint'])
            app.cooldown('github',app.now()+3600)
            app.con.execute('INSERT INTO service_blocks(service,state,owner) VALUES (?,?,?)',('github','restricted','synthetic'));app.con.commit()
            before=app.con.execute('SELECT * FROM cooldowns').fetchall()
            self.assertEqual(app.approve_free_sources('ai-engineering',review['fingerprint']),len(ids))
            self.assertEqual(app.approve_free_sources('ai-engineering',review['fingerprint']),0)
            self.assertEqual(app.con.execute('SELECT * FROM cooldowns').fetchall(),before)
            self.assertTrue(app.con.execute('SELECT 1 FROM service_blocks').fetchone())
            self.assertEqual(app.attempts,0)

    def test_preset_approval_is_review_bound_persistent_and_preserves_exclusions(self):
        with self.app() as app:
            review = app.preset_review('ai-engineering')
            self.assertGreater(len(review['eligible_channels']), 0)
            self.assertFalse(app.approved())
            with self.assertRaises(ValueError):
                app.approve_preset('ai-engineering', 'stale-review')
            excluded = 'simon'
            self.assertIn(excluded, {p['id'] for p in review['eligible_channels']})
            app.approve_preset('ai-engineering', review['fingerprint'])
            app.disable(excluded)
            self.assertNotIn(excluded, app.approved())

            bundle = json.loads(app.con.execute(
                'SELECT bundle FROM radars WHERE id=?', ('ai-engineering',)
            ).fetchone()[0])
            record_id = 'sources:src-008'
            template = copy.deepcopy(app.plans['simon'])
            template['id'] = 'future-resolved-codex'
            template['record_ids'] = [record_id]
            template['author_record_ids'] = []
            template.pop('fingerprint')
            template['fingerprint'] = hashlib.sha256(
                json.dumps(template, sort_keys=True).encode()
            ).hexdigest()
            plans = {**app.plans, template['id']: template}
            app.bind('ai-engineering', plans, record_fingerprints=registry_fingerprints(bundle))
            self.assertNotIn(template['id'], app.approved())
            self.assertNotIn(excluded, app.approved())

        with self.app() as app:
            self.assertNotIn(excluded, app.approved())
            app.select_channels('ai-engineering')
            self.assertNotIn(excluded, app.approved())

    def test_preset_approval_does_not_follow_changed_record_identity(self):
        with self.app() as app:
            review = app.preset_review('ai-engineering')
            app.approve_preset('ai-engineering', review['fingerprint'])
            bundle = json.loads(app.con.execute(
                'SELECT bundle FROM radars WHERE id=?', ('ai-engineering',)
            ).fetchone()[0])
            plan = copy.deepcopy(app.plans['simon'])
            plan['id'] = 'changed-record-channel'
            plan['record_ids'] = ['sources:src-008']
            plan['author_record_ids'] = []
            plan.pop('fingerprint')
            plan['fingerprint'] = hashlib.sha256(
                json.dumps(plan, sort_keys=True).encode()
            ).hexdigest()
            changed = registry_fingerprints(bundle)
            changed['sources:src-008'] = 'changed'
            app.bind('ai-engineering', {**app.plans, plan['id']: plan},
                     record_fingerprints=changed)
            self.assertNotIn(plan['id'], app.approved())

    def test_preset_grants_are_revoked_when_associated_record_changes(self):
        with self.app() as app:
            review = app.preset_review('ai-engineering')
            app.approve_preset('ai-engineering', review['fingerprint'])
            self.assertIn('simon', app.approved())
            bundle = json.loads(app.con.execute(
                'SELECT bundle FROM radars WHERE id=?', ('ai-engineering',)
            ).fetchone()[0])
            project = next(row for row in bundle['sources']['entries']
                           if row['id'] == 'src-008')
            project['notes'] = 'edited after preset approval'
            with app.con:
                app.con.execute('UPDATE radars SET bundle=? WHERE id=?',
                                (json.dumps(bundle), 'ai-engineering'))
            app.select_channels('ai-engineering')
            self.assertNotIn('simon', app.approved())

    def test_telegram_preset_review_requires_fingerprint_confirmation(self):
        with self.app() as app:
            text, keyboard = _handle_bot_action(app, 'preset-review', chat_id='synthetic')
            self.assertIn('eligible now', text)
            self.assertFalse(app.approved())
            confirmation = keyboard['inline_keyboard'][0][0]['callback_data']
            self.assertTrue(confirmation.startswith('preset-confirm:'))
            _handle_bot_action(app, 'preset-confirm:stale', chat_id='synthetic')
            self.assertFalse(app.approved())
            _handle_bot_action(app, confirmation, chat_id='synthetic')
            self.assertGreater(len(app.approved()), 0)

    def test_approved_preset_channel_makes_a_real_synthetic_collection_request(self):
        calls = []

        def transport(url, headers):
            calls.append(url)
            return Response(200, {'content-type': 'application/json'}, b'[]')

        with self.app(transport=transport) as app:
            review = app.preset_review('ai-engineering')
            app.approve_preset('ai-engineering', review['fingerprint'])
            author = next(ident for ident, plan in app.plans.items()
                          if plan['adapter_id'] == 'github_activity')
            result = technical_run(app,[author])
            self.assertEqual(result['attempts'], 1)
            self.assertEqual(calls, [app.plans[author]['endpoint']])

    def test_cli_preset_approval_uses_exact_review_fingerprint(self):
        from radar.cli import main
        with self.app() as app:
            fingerprint = app.preset_review('ai-engineering')['fingerprint']
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            status = main([
                'source', 'approve-preset', '--radar', 'ai-engineering',
                '--review', fingerprint, '--yes', '--data-dir', str(self.data),
            ])
        self.assertEqual(status, 0)
        self.assertIn('Saved preset approval', output.getvalue())
        with self.app() as app:
            self.assertGreater(len(app.approved()), 0)
