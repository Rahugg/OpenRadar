"""All endpoints, records and responses created below are synthetic test fixtures."""
import copy
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import socket
from datetime import date

from radar.app import Application
from radar.channels import (editorial_channel, matrix_blocks, matrix_record_policies,
                            policy_state, publication_channel, resolve_channels)
from radar.collect import Response
from radar.config import validate_bundle
from radar.core import Item
from radar.editorial import relevant_publication

ROOT = Path(__file__).resolve().parents[1]
FEED = json.dumps({'version': 'https://jsonfeed.org/version/1.1', 'title': 'Fixture',
                   'items': [{'id': 'one', 'url': 'https://item.example/story', 'title': 'Agent release',
                              'date_published': '2026-12-01T00:00:00Z', 'content_text': 'Example.'}]}).encode()


def channel(ident, endpoint, records, **updates):
    return {'id': ident, 'endpoint': endpoint, 'adapter_id': 'json_feed', 'record_ids': records,
            'author_record_ids': [], 'access': 'public_allowed', 'auth_required': False,
            'policy_evidence': ['https://policy.example/fixture'], 'identity_evidence': [],
            'priority': 'secondary', 'minimum_poll_seconds': 21600, 'rotation_group': 'fixture', **updates}


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for path in ('schemas', 'presets'):
            shutil.copytree(ROOT / path, self.root / path)
        (self.root / 'docs').mkdir()
        shutil.copyfile(ROOT / 'docs/source-access-matrix.json', self.root / 'docs/source-access-matrix.json')
        self.preset = self.root / 'presets/ai-engineering'
        self.now = 1796083200
        self.calls = []
        deny = patch.object(socket.socket, 'connect', side_effect=AssertionError('real networking forbidden'))
        deny.start()
        self.addCleanup(deny.stop)

    def write(self, channels, directory=None):
        ((directory or self.preset) / 'channels.json').write_text(json.dumps({'schema_version': 1, 'entries': channels}))

    def wire(self, url, headers):
        self.calls.append((url, self.now))
        if url.endswith('/robots.txt'):
            return Response(200, {'content-type': 'text/plain'}, b'User-agent: *\nAllow: /\n')
        return Response(200, {'content-type': 'application/feed+json'}, FEED)

    def sleep(self, seconds):
        self.now += seconds

    def app(self, **limits):
        # Temporary fixture repositories have no real-world qualification
        # history. Give only their exact, synthetic, policy-eligible plans
        # explicit receipts so tests of allowed dispatch remain meaningful.
        bundle = validate_bundle(self.preset, self.root)
        matrix = json.loads((self.root / 'docs/source-access-matrix.json').read_text())
        records = matrix['records']
        plans = resolve_channels(bundle, bundle, matrix_blocks(records),
                                 record_policies=matrix_record_policies(records))
        checked_on = date(2026, 12, 9).isoformat()
        eligible = [plan for plan in plans.values()
                    if editorial_channel('ai-engineering', plan) and policy_state(plan) is None]
        entries = [{
            'source': plan['id'], 'endpoint': plan['endpoint'], 'adapter': plan['adapter_id'],
            'fingerprint': plan['fingerprint'], 'substantive_dated_items': 1,
            'sample': {'url': 'https://item.example/story',
                       'published_at': checked_on + 'T00:00:00+00:00',
                       'title': 'Synthetic fixture publication', 'provided_text_characters': 100},
            'scope': 'Synthetic test receipt for this exact endpoint and adapter only.',
            'access_basis': 'public_allowed',
            'identity_evidence': ['https://identity.example/fixture'],
            'policy_evidence': ['https://policy.example/fixture'],
            'reviewed_on': checked_on,
        } for plan in eligible]
        self.root.joinpath('docs/publication-qualifications.json').write_text(json.dumps({
            'schema_version': 1, 'checked_on': checked_on,
            'evidence': 'synthetic tests only; no source was contacted',
            'entries': entries,
            'reconciliation': {
                'review_date': checked_on, 'eligible_plan_denominator': len(eligible),
                'requests_authorized_maximum': len(eligible), 'requests_used': len(eligible),
                'qualified_count': len(eligible), 'not_qualified_count': 0,
                'unrecorded_outcomes': [],
            },
        }))
        return Application(self.root / 'data', self.root, now=lambda: self.now, sleep=self.sleep,
                           jitter=lambda: 0, transport=self.wire, **limits)

    def test_imported_custom_person_feed_stays_unqualified_and_unapproved(self):
        reviewed_bundle = validate_bundle(self.preset, self.root)
        person_id = next(
            record[7:]
            for row in reviewed_bundle['channels']['entries']
            for record in row['record_ids']
            if record.startswith('people:')
        )
        reviewed_channel_id = next(
            row['id'] for row in reviewed_bundle['channels']['entries']
            if f'people:{person_id}' in row['record_ids']
        )
        custom = self.root / 'presets/author-fixture'
        shutil.copytree(self.preset, custom)
        radar_path = custom / 'radar.yaml'
        radar = json.loads(radar_path.read_text())
        radar.update(id='author-fixture', name='Author fixture',
                     topics=['Stellar evolution'], keywords=['spectroscopy'])
        radar_path.write_text(json.dumps(radar))
        people_path = custom / 'people.yaml'
        people = json.loads(people_path.read_text())
        person = next(row for row in people['entries'] if row['id'] == person_id)
        endpoint = 'https://author.example/publications.atom'
        person['channels'] = [{'kind': 'atom', 'url': endpoint, 'collection_endpoint': endpoint}]
        people_path.write_text(json.dumps(people))

        bundle = validate_bundle(custom, self.root)
        plans = resolve_channels(bundle, bundle, {})
        generated = plans[f'p-{person_id}-0']
        reviewed = plans[reviewed_channel_id]
        self.assertIn(f'people:{person_id}', reviewed['record_ids'])
        self.assertEqual(generated['endpoint'], endpoint)
        self.assertEqual(generated['adapter_id'], 'atom')
        self.assertEqual(generated['record_ids'], ['people:' + person_id])
        self.assertEqual(generated['author_record_ids'], ['people:' + person_id])
        self.assertEqual(generated['access'], 'policy_unknown')

        with self.app() as app:
            app.import_preset(custom)
            channels, states = app.channel_snapshot('author-fixture')
            imported_ids = {row['id'] for row in channels}
            self.assertIn(reviewed_channel_id, imported_ids)
            self.assertIn(f'p-{person_id}-0', imported_ids)
            imported = next(row for row in channels if row['id'] == f'p-{person_id}-0')
            self.assertEqual(imported['endpoint'], endpoint)
            self.assertEqual(imported['adapter_id'], 'atom')
            self.assertEqual(imported['record_ids'], ['people:' + person_id])
            self.assertEqual(imported['author_record_ids'], ['people:' + person_id])
            self.assertEqual(states[imported['id']]['state'], 'policy_unknown')
            self.assertEqual(states[imported['id']]['approval_state'], 'not_approved')
            coverage = app.people_coverage('author-fixture')
            person_coverage = next(row for row in coverage['people'] if row['id'] == person_id)
            coverage_channel = next(row for row in person_coverage['channels']
                                    if row['id'] == f'p-{person_id}-0')
            self.assertEqual(coverage_channel['endpoint'], endpoint)
            self.assertEqual(coverage_channel['state'], 'policy_unknown')
            self.assertEqual(coverage_channel['approval_state'], 'not_approved')
            self.assertNotIn(coverage_channel['id'], person_coverage['eligible_channels'])
            self.assertNotIn(coverage_channel['id'], person_coverage['approved_channels'])
            self.assertEqual(app.attempts, 0)
            self.assertFalse(self.calls)

    def test_non_ai_bundle_plans_project_and_source_channels_with_inert_discovery(self):
        custom = self.root / 'presets/astronomy'
        shutil.copytree(self.preset, custom)
        radar_path = custom / 'radar.yaml'
        radar = json.loads(radar_path.read_text())
        radar.update(id='astronomy', name='Astronomy', description='Astronomy research',
                     topics=['Stellar evolution'], keywords=['spectroscopy'],
                     exclude=['sponsored'])
        radar_path.write_text(json.dumps(radar))
        (custom / 'identity-baseline.json').unlink()
        report_guidance = 'Prefer observations about synthetic stellar evolution.'
        (custom / 'report.md').write_text(report_guidance)

        people_path = custom / 'people.yaml'
        people = json.loads(people_path.read_text())
        person = dict(people['entries'][0])
        person.update(id='observatory-author', name='Observatory Author',
                      x_handle='observatory_author',
                      profile_url='https://x.com/observatory_author',
                      category='stellar-astronomy')
        person_endpoint = 'https://observatory.example/author.atom'
        person['channels'] = [{
            'kind': 'atom', 'url': person_endpoint,
            'collection_endpoint': person_endpoint,
        }]
        people['entries'] = [person]
        people_path.write_text(json.dumps(people))

        projects_path = custom / 'projects.yaml'
        projects = json.loads(projects_path.read_text())
        project = next(row for row in projects['entries'] if row['id'] == 'openai-codex')
        project.update(name='Observatory Research', kind='github_repository',
                       repository='fixture/observatory', url='https://github.com/fixture/observatory')
        projects['entries'] = [project]
        projects_path.write_text(json.dumps(projects))

        sources_path = custom / 'sources.yaml'
        sources = json.loads(sources_path.read_text())
        source = next(row for row in sources['entries'] if row['id'] == 'src-059')
        source.update(id='observatory-news', name='Observatory News', verification='verified',
                      enabled=False, collection_endpoint=None)
        sources['entries'] = [source]
        sources_path.write_text(json.dumps(sources))
        discovery_path = custom / 'discovery.yaml'
        discovery = json.loads(discovery_path.read_text())
        discovery['entries'] = [{'id': 'observatory-directory', 'name': 'Observatory directory',
                                 'kind': 'directory', 'url': 'https://directory.example/observatories',
                                 'collection_endpoint': 'https://directory.example/feed.xml',
                                 'verification': 'verified', 'enabled': True}]
        discovery_path.write_text(json.dumps(discovery))
        (custom / 'channels.json').write_text(json.dumps({'schema_version': 1, 'entries': []}))
        no_endpoint_bundle = validate_bundle(custom, self.root)
        no_endpoint_plans = resolve_channels(no_endpoint_bundle, no_endpoint_bundle, {})
        self.assertFalse(any(
            'sources:observatory-news' in row['record_ids']
            for row in no_endpoint_plans.values()
        ))
        source['collection_endpoint'] = 'https://hacker-news.firebaseio.com/v0/newstories.json'
        sources_path.write_text(json.dumps(sources))
        custom_channel_endpoint = 'https://observatory.example/news.json'
        custom_channel = channel(
            'observatory-news-json', custom_channel_endpoint,
            ['sources:observatory-news'],
        )

        bundle = validate_bundle(custom, self.root)
        plans = resolve_channels(bundle, bundle, {})
        plan = plans['pr-openai-codex-releases']
        source_plan = plans['s-observatory-news-hn']

        self.assertEqual(bundle['radar']['topics'], ['Stellar evolution'])
        self.assertEqual(bundle['people']['entries'][0]['id'], 'observatory-author')
        self.assertEqual(bundle['report_template'], report_guidance)
        item = Item('fixture', 'https://observatory.example/stellar', 'Stellar evolution update')
        self.assertTrue(relevant_publication('astronomy', bundle['radar'], item))
        without_topic = {**bundle['radar'], 'topics': []}
        self.assertFalse(relevant_publication('astronomy', without_topic, item))
        self.assertEqual(bundle['projects']['entries'][0]['repository'], 'fixture/observatory')
        discovery_entry = bundle['discovery']['entries'][0]
        self.assertEqual(discovery_entry['id'], 'observatory-directory')
        self.assertEqual(discovery_entry['collection_endpoint'], 'https://directory.example/feed.xml')
        self.assertTrue(discovery_entry['enabled'])
        self.assertEqual(plan['record_ids'], ['projects:openai-codex'])
        self.assertTrue(editorial_channel('astronomy', plan))
        self.assertTrue(publication_channel('astronomy', plan))
        discovery_record = 'discovery:observatory-directory'
        self.assertFalse(any(
            discovery_record in row['record_ids']
            or row['endpoint'] == discovery_entry['collection_endpoint']
            for row in plans.values()
        ))
        self.assertEqual(plan['endpoint'], 'https://api.github.com/repos/fixture/observatory/releases?per_page=5')
        self.assertEqual(source_plan['endpoint'], 'https://hacker-news.firebaseio.com/v0/newstories.json')
        self.assertEqual(source_plan['adapter_id'], 'hn')
        self.assertEqual(source_plan['record_ids'], ['sources:observatory-news'])
        self.assertEqual(source_plan['access'], 'policy_unknown')
        self.assertTrue(source_plan['wired'])

        # Exercise the imported runtime path. Registry data may define a candidate
        # plan, but it cannot inherit approval or start collection by itself.
        self.write([custom_channel], custom)
        with self.app() as app:
            app.import_preset(custom)
            channels, states = app.channel_snapshot('astronomy')
            self.assertIn('pr-openai-codex-releases', {row['id'] for row in channels})
            self.assertIn('s-observatory-news-hn', {row['id'] for row in channels})
            imported_source = next(row for row in channels if row['id'] == 's-observatory-news-hn')
            self.assertEqual(imported_source['endpoint'], 'https://hacker-news.firebaseio.com/v0/newstories.json')
            self.assertEqual(imported_source['record_ids'], ['sources:observatory-news'])
            self.assertFalse(any(
                discovery_record in row['record_ids']
                or row['endpoint'] == discovery_entry['collection_endpoint']
                for row in channels
            ))
            self.assertEqual(states['pr-openai-codex-releases']['state'], 'policy_unknown')
            self.assertEqual(states['pr-openai-codex-releases']['approval_state'], 'not_approved')
            self.assertEqual(states['s-observatory-news-hn']['state'], 'policy_unknown')
            self.assertEqual(states['s-observatory-news-hn']['approval_state'], 'not_approved')
            imported_custom_channel = next(row for row in channels if row['id'] == custom_channel['id'])
            self.assertEqual(imported_custom_channel['endpoint'], custom_channel_endpoint)
            self.assertEqual(imported_custom_channel['record_ids'], ['sources:observatory-news'])
            self.assertEqual(states[custom_channel['id']]['state'], 'policy_unknown')
            self.assertEqual(states[custom_channel['id']]['approval_state'], 'not_approved')
            person_channel_id = 'p-observatory-author-0'
            self.assertIn(person_channel_id, {row['id'] for row in channels})
            person_channel = next(row for row in channels if row['id'] == person_channel_id)
            self.assertEqual(person_channel['endpoint'], person_endpoint)
            self.assertEqual(person_channel['record_ids'], ['people:observatory-author'])
            self.assertEqual(person_channel['author_record_ids'], ['people:observatory-author'])
            self.assertEqual(states[person_channel_id]['state'], 'policy_unknown')
            self.assertEqual(states[person_channel_id]['approval_state'], 'not_approved')
            people_coverage = app.people_coverage('astronomy')
            author_coverage = next(row for row in people_coverage['people']
                                   if row['id'] == 'observatory-author')
            self.assertIn(person_channel_id,
                          {row['id'] for row in author_coverage['channels']})
            self.assertFalse(self.calls)

            coverage = app.preset_coverage('astronomy')
            self.assertEqual(coverage['registries']['sources'], {
                'total': 1, 'resolved': 1, 'discovery_only': 0, 'invalid_or_unresolved': 0,
            })
            self.assertEqual(coverage['registries']['projects'], {
                'total': 1, 'resolved': 1, 'discovery_only': 0, 'invalid_or_unresolved': 0,
            })
            self.assertEqual(coverage['registries']['discovery'], {
                'total': 1, 'resolved': 1, 'discovery_only': 1, 'invalid_or_unresolved': 0,
            })
            custom_plan_ids = {
                'pr-openai-codex-releases', 's-observatory-news-hn', custom_channel['id'],
            }
            for plan_id in custom_plan_ids:
                self.assertEqual(states[plan_id]['state'], 'policy_unknown')
                self.assertEqual(states[plan_id]['approval_state'], 'not_approved')
                self.assertEqual(app.gate(plan_id), 'policy_unknown')
                self.assertNotIn(plan_id, app.approved())
            self.assertEqual(app.attempts, 0)
            self.assertFalse(self.calls)

            item = Item('observatory-news', 'https://observatory.example/stellar',
                        'Stellar evolution observation',
                        '2026-12-01T00:00:00+00:00',
                        description='A synthetic stellar evolution observation.')
            inference_guidance = []

            def capture(con, ident, eligible, **kwargs):
                inference_guidance.append(kwargs['report_instructions'])
                return {'mode': 'none', 'executive_summary': '', 'claims': [],
                        'fallback_used': False}

            selection = {'truncated': False, 'editorial_noise': 0, 'exclusions': [],
                         'outside_selection': 0}
            with (patch('radar.articles._select_inputs',
                        return_value=([item], [], selection)),
                  patch('radar.articles.summarize_with_evidence', side_effect=capture)):
                app.digest('astronomy', language='en')
            self.assertEqual(inference_guidance, [report_guidance])
            self.assertFalse(self.calls)

            # Aggregate preset approval may persist this custom plan's row,
            # but the collection gate must still deny its policy-unknown URL.
            review = app.preset_review('astronomy')
            self.assertIn(custom_channel['id'], {row['id'] for row in review['eligible_channels']})
            app.approve_preset('astronomy', review['fingerprint'])
            self.assertIn(custom_channel['id'], app.approved())
            self.assertEqual(app.gate(custom_channel['id']), 'policy_unknown')
            result = app.run('astronomy', sources=[custom_channel['id']])
            outcome = next(row for row in result['coverage'] if row['source'] == custom_channel['id'])
            self.assertEqual(outcome['state'], 'policy_unknown')
            self.assertEqual(outcome['attempts'], 0)
            self.assertEqual(app.attempts, 0)
            self.assertFalse(self.calls)

    def test_custom_file_mapping_survives_import_export_and_reloads(self):
        """Declared component names must drive both the loader and exporter."""
        with self.app() as app:
            files = {
                'people': 'authors.yml', 'sources': 'publishers.yaml',
                'projects': 'repositories.yml', 'discovery': 'leads.yaml',
                'channels': 'routes.json', 'report': 'briefing.md',
            }
            radar_path = self.preset / 'radar.yaml'
            radar = json.loads(radar_path.read_text())
            radar.update(id='mapping-fixture', name='Mapping fixture', files=files)
            radar_path.write_text(json.dumps(radar))
            for kind, name in files.items():
                if kind == 'report':
                    (self.preset / 'report.md').rename(self.preset / name)
                elif kind == 'channels':
                    (self.preset / 'channels.json').rename(self.preset / name)
                else:
                    (self.preset / f'{kind}.yaml').rename(self.preset / name)
            (self.preset / 'identity-baseline.json').unlink()
            bundle = validate_bundle(self.preset, self.root)
            self.assertEqual(bundle['radar']['files'], files)
            app.import_preset(self.preset)
            exported = self.root / 'mapping-export'
            app.export('mapping-fixture', exported)
            reloaded = validate_bundle(exported, self.root)

        self.assertEqual(reloaded['radar']['files'], files)
        self.assertEqual(reloaded['people'], bundle['people'])
        self.assertEqual(reloaded['channels'], bundle['channels'])
        self.assertEqual(reloaded['report_template'], bundle['report_template'])

    def test_custom_report_component_reaches_digest_inference(self):
        """The imported report file must affect the custom radar's runtime prompt."""
        custom = self.root / 'presets/briefing-fixture'
        shutil.copytree(self.preset, custom)
        radar_path = custom / 'radar.yaml'
        radar = json.loads(radar_path.read_text())
        radar.update(id='briefing-fixture', name='Briefing fixture',
                     topics=['Stellar evolution'], keywords=['stellar evolution'])
        radar_path.write_text(json.dumps(radar))
        (custom / 'identity-baseline.json').unlink()
        instruction = 'Prefer observations about synthetic stellar evolution.'
        (custom / 'report.md').write_text(instruction)

        with self.app() as app:
            app.import_preset(custom)
            item = Item('fixture-source', 'https://publication.example/stellar-evolution',
                        'Stellar evolution observation', '2026-12-01T00:00:00+00:00',
                        description='A synthetic stellar evolution observation fixture.')
            received = []

            def capture(con, ident, eligible, **kwargs):
                received.append(kwargs['report_instructions'])
                return {'mode': 'none', 'executive_summary': '', 'claims': [],
                        'fallback_used': False}

            selection = {'truncated': False, 'editorial_noise': 0, 'exclusions': [],
                         'outside_selection': 0}
            with (patch('radar.articles._select_inputs', return_value=([item], [], selection)),
                  patch('radar.articles.summarize_with_evidence', side_effect=capture)):
                app.digest('briefing-fixture', language='en')

        self.assertEqual(received, [instruction])

    def test_custom_preset_run_filters_before_inference_and_uses_report_guidance(self):
        custom = self.root / 'presets/runtime-selection-fixture'
        shutil.copytree(self.preset, custom)
        radar_path = custom / 'radar.yaml'
        radar = json.loads(radar_path.read_text())
        radar.update(id='runtime-selection-fixture', name='Runtime selection fixture',
                     topics=['stellar evolution'], keywords=['stellar evolution'],
                     exclude=['sponsored'])
        radar_path.write_text(json.dumps(radar))
        (custom / 'identity-baseline.json').unlink()
        guidance = 'Use only the source excerpt and call out uncertainty.'
        (custom / 'report.md').write_text(guidance)

        match = Item('simon', 'https://fixture.example/matching',
                     'Stellar evolution observation',
                     published_at='2026-12-01T00:00:00+00:00',
                     description='A new stellar evolution observation from the source.')
        unrelated = Item('simon', 'https://fixture.example/unrelated',
                         'Quantum sensor calibration',
                         published_at='2026-12-01T00:00:00+00:00',
                         description='A report about sensor calibration.')
        excluded = Item('simon', 'https://fixture.example/excluded',
                        'Sponsored stellar evolution update',
                        published_at='2026-12-01T00:00:00+00:00',
                        description='A sponsored stellar evolution observation.')
        inference_inputs = []

        def collect_fixture(reader, sources, **kwargs):
            self.assertEqual(list(sources), ['simon'])
            self.assertEqual(reader.plans['simon']['endpoint'],
                             'https://simonwillison.net/atom/everything/')
            self.assertIsNone(reader.gate('simon'))
            self.assertIn('simon', reader.approved())
            return [match, unrelated, excluded], [{
                'source': 'simon', 'state': 'fetched', 'endpoint': reader.plans['simon']['endpoint'],
                'channels': ['simon'], 'record_ids': reader.plans['simon']['record_ids'],
                'author_record_ids': reader.plans['simon']['author_record_ids'],
                'attempts': 0, 'scheduled': True, 'parsed': True,
            }]

        def capture_summary(con, ident, items, **kwargs):
            inference_inputs.append((ident, [item.title for item in items], kwargs['report_instructions']))
            return {'mode': 'none', 'executive_summary': '', 'claims': [], 'fallback_used': False}

        with self.app() as app:
            app.import_preset(custom)
            app.approve('simon')
            with (patch('radar.app.collect_selected', side_effect=collect_fixture) as collected,
                  patch('radar.app.summarize_with_evidence', side_effect=capture_summary) as summarize):
                result = app.run('runtime-selection-fixture', sources=['simon'])

            collected.assert_called_once()
            summarize.assert_called_once()
            self.assertEqual(app.attempts, 0)
            self.assertEqual(self.calls, [])

        self.assertEqual(inference_inputs, [(
            'runtime-selection-fixture', [match.title], guidance,
        )])
        self.assertIn(match.title, result['report'])
        self.assertNotIn(unrelated.title, result['report'])
        self.assertNotIn(excluded.title, result['report'])
        self.assertEqual(result['context']['filtered'], {
            'outside_window': 0, 'undated': 0, 'excluded': 1,
            'irrelevant': 1, 'already_reported': 0,
        })

    def test_imported_exact_channel_requires_local_approval_before_fetch(self):
        custom = self.root / 'presets/imported-channel-fixture'
        shutil.copytree(self.preset, custom)
        radar_path = custom / 'radar.yaml'
        radar = json.loads(radar_path.read_text())
        radar.update(id='imported-channel-fixture', name='Imported channel fixture')
        radar_path.write_text(json.dumps(radar))
        (custom / 'identity-baseline.json').unlink()
        endpoint = 'https://api.github.com/repos/openai/codex/releases?per_page=5'
        requests = []

        def transport(url, headers):
            requests.append(url)
            if url.endswith('/robots.txt'):
                if url != 'https://api.github.com/robots.txt':
                    raise AssertionError('unexpected robots host')
                return Response(200, {'content-type': 'text/plain'}, b'User-agent: *\nAllow: /\n')
            if url != endpoint:
                raise AssertionError('unexpected non-robots endpoint')
            return Response(200, {'content-type': 'application/json'}, b'[]')

        with Application(self.root / 'imported-data', self.root, now=lambda: self.now,
                         sleep=self.sleep, jitter=lambda: 0, transport=transport) as app:
            app.import_preset(custom)
            plan = app.plans['github-codex']
            self.assertEqual(plan['access'], 'public_allowed')
            self.assertNotIn('github-codex', app.approved())

            before_approval = app.run('imported-channel-fixture', sources=['github-codex'])
            self.assertEqual(before_approval['attempts'], 0)
            self.assertEqual(requests, [])
            self.assertEqual(before_approval['coverage'][0]['state'], 'disabled')
            _, states = app.channel_snapshot('imported-channel-fixture')
            self.assertEqual(states['github-codex']['approval_state'], 'not_approved')

            app.approve('github-codex')
            after_approval = app.run('imported-channel-fixture', sources=['github-codex'])

        robots = [url for url in requests if url.endswith('/robots.txt')]
        non_robots = [url for url in requests if not url.endswith('/robots.txt')]
        self.assertTrue(all(url == 'https://api.github.com/robots.txt' for url in robots))
        self.assertEqual(non_robots, [endpoint])
        self.assertGreater(after_approval['attempts'], 0)
        self.assertEqual(after_approval['coverage'][0]['state'], 'fetched')

    def test_catalog_and_discovery_additions_require_fresh_exact_preset_review(self):
        custom = self.root / 'presets/preset-state-fixture'
        shutil.copytree(self.preset, custom)
        radar_path = custom / 'radar.yaml'
        radar = json.loads(radar_path.read_text())
        radar.update(id='preset-state-fixture', name='Preset state fixture')
        radar_path.write_text(json.dumps(radar))

        discovery_path = custom / 'discovery.yaml'
        discovery = json.loads(discovery_path.read_text())
        discovery['entries'].append({
            'id': 'new-observatory-directory', 'name': 'New observatory directory',
            'kind': 'directory', 'url': 'https://directory.example/new',
            'collection_endpoint': 'https://directory.example/new/feed.xml',
            'verification': 'verified', 'enabled': True,
        })
        discovery_path.write_text(json.dumps(discovery))

        projects_path = custom / 'projects.yaml'
        projects = json.loads(projects_path.read_text())
        project = dict(next(row for row in projects['entries'] if row['id'] == 'openai-codex'))
        project.update(id='observatory-tool', name='fixture/observatory',
                       url='https://github.com/fixture/observatory',
                       repository='fixture/observatory', verification='verified', enabled=True)
        projects['entries'].append(project)
        projects_path.write_text(json.dumps(projects))

        with self.app() as app:
            app.import_preset(custom)
            discovery_id = 'discovery:new-observatory-directory'
            self.assertNotIn(discovery_id, {
                record for plan in app.plans.values() for record in plan['record_ids']
            })
            catalog_plan = app.plans['pr-observatory-tool-releases']
            self.assertEqual(catalog_plan['record_ids'], ['projects:observatory-tool'])
            self.assertEqual(catalog_plan['access'], 'policy_unknown')
            self.assertEqual(app.gate(catalog_plan['id']), 'policy_unknown')
            self.assertFalse(app.approved())
            self.assertEqual(app.attempts, 0)
            self.assertFalse(self.calls)

            stale_review = app.preset_review('preset-state-fixture')
            selected = next(plan for plan in stale_review['eligible_channels']
                            if plan['id'] == 'github-codex')
            before_approval = app.run('preset-state-fixture', sources=[selected['id']])
            self.assertEqual(before_approval['attempts'], 0)
            self.assertEqual(before_approval['coverage'][0]['state'], 'disabled')
            self.assertEqual(app.attempts, 0)
            self.assertFalse(self.calls)

            # Change catalog state after review. The previous review must no
            # longer authorize this exact plan.
            discovery['entries'].append({
                'id': 'second-observatory-directory', 'name': 'Second observatory directory',
                'kind': 'directory', 'url': 'https://directory.example/second',
                'collection_endpoint': 'https://directory.example/second/feed.xml',
                'verification': 'verified', 'enabled': True,
            })
            discovery_path.write_text(json.dumps(discovery))
            app.import_preset(custom, replace=True)
            self.assertFalse(app.approved())
            with self.assertRaisesRegex(ValueError, 'preset sources changed'):
                app.approve_preset('preset-state-fixture', stale_review['fingerprint'])
            self.assertEqual(app.attempts, 0)
            self.assertFalse(self.calls)

            current_review = app.preset_review('preset-state-fixture')
            current_selected = next(plan for plan in current_review['eligible_channels']
                                    if plan['id'] == selected['id'])
            self.assertEqual(current_selected['fingerprint'], selected['fingerprint'])
            app.approve_preset('preset-state-fixture', current_review['fingerprint'])
            self.assertIn(selected['id'], app.approved())
            self.assertNotIn(discovery_id, app.approved())
            self.assertEqual(app.gate(catalog_plan['id']), 'policy_unknown')

            def reviewed_transport(url, headers):
                self.calls.append((url, self.now))
                if url.endswith('/robots.txt'):
                    return Response(200, {'content-type': 'text/plain'}, b'User-agent: *\nAllow: /\n')
                self.assertEqual(url, selected['endpoint'])
                return Response(200, {'content-type': 'application/json'}, b'[]')

            app.transport = reviewed_transport
            after_approval = app.run('preset-state-fixture', sources=[selected['id']])

            self.assertGreater(after_approval['attempts'], 0)
            self.assertEqual(after_approval['coverage'][0]['state'], 'fetched')
            requested = [url for url, _ in self.calls if not url.endswith('/robots.txt')]
            self.assertEqual(requested, [selected['endpoint']])

    def test_project_candidates_need_exact_access_matrix_approval(self):
        bundle = validate_bundle(self.preset, self.root)
        matrix = json.loads((self.root / 'docs/source-access-matrix.json').read_text())
        policies = matrix_record_policies(matrix['records'])
        plans = resolve_channels(bundle, bundle, {}, record_policies=policies)
        generated = [plan for ident, plan in plans.items() if ident.startswith('pr-')]
        self.assertEqual(len(generated), 7)
        self.assertTrue(all(plan['access'] == 'policy_unknown' for plan in generated))
        self.assertTrue(all(plan['wired'] for plan in generated))

    def test_all_206_associations_rotate_with_restarts_and_shared_budgets(self):
        records = [f'{kind}:{r["id"]}' for kind in ('people','sources','projects','discovery')
                   for r in json.loads((self.preset / (kind + '.yaml')).read_text())['entries']]
        entries = [channel(f'c{i:03}', f'https://sub{i%3}.service{i%6}.example/feed/{i}', [record],
                           priority='core' if i % 5 == 0 else 'secondary') for i, record in enumerate(records)]
        self.write(entries)
        with self.app() as app:
            self.assertFalse(app.approved())
            for c in entries:
                app.approve(c['id'])
        seen = set()
        for day in range(6):
            with self.app(run_limit=50) as app:
                offset = len(self.calls)
                result = app.run('ai-engineering', list(app.plans))
                visited = [row for row in result['coverage'] if row['state'] == 'fetched']
                seen.update(record for row in visited for record in row['record_ids'])
                self.assertGreaterEqual(len(result['coverage']), 206)
                self.assertLessEqual(result['attempts'], 50)
                self.assertEqual(result['attempts'], len(self.calls) - offset)
                self.assertLessEqual(max(n for n, in app.con.execute(
                    'SELECT count(*) FROM attempts WHERE at>? GROUP BY service', (self.now-86400,))), 20)
                if day == 0:
                    self.assertEqual(visited[0]['priority'], 'core')
                    self.assertIn('deferred_budget', {r['state'] for r in result['coverage']})
            self.now += 86405
        self.assertEqual(seen, set(records))

    def test_untrusted_import_cannot_claim_policy_or_share_prior_approval(self):
        row = channel('shared', 'https://feed.example/items', ['sources:src-001'])
        self.write([row])
        with self.app() as app:
            app.approve('shared')
            app.run('ai-engineering', list(app.plans))
            exported = self.root / 'exported'
            app.export('ai-engineering', exported)
            self.assertTrue((exported / 'channels.json').exists())
            self.write([{**row, 'endpoint': 'https://unreviewed.example/items'}], exported)
            app.import_preset(exported, replace=True)
            self.calls.clear()
            result = app.run('ai-engineering', list(app.plans))
            shared = next(row for row in result['coverage'] if row['source'] == 'shared')
            self.assertEqual(shared['state'], 'policy_unknown')
            with self.assertRaises(ValueError):
                app.approve('shared')
            self.assertEqual(self.calls, [])

    def test_changed_bundled_endpoint_invalidates_approval_and_old_raw_cache(self):
        row = channel('change', 'https://feed.example/original', ['sources:src-001'])
        self.write([row])
        with self.app() as app:
            app.approve('change')
            app.run('ai-engineering', list(app.plans))
        self.write([{**row, 'endpoint': 'https://feed.example/replacement'}])
        with self.app() as app:
            changed = next(row for row in app.run('ai-engineering', list(app.plans))['coverage']
                           if row['source'] == 'change')
            self.assertEqual(changed['state'], 'disabled')
            self.assertFalse(app.approved())
            self.assertFalse(app.con.execute('SELECT 1 FROM fetch_cache WHERE url=? AND body IS NOT NULL',
                                             (row['endpoint'],)).fetchone())

    def test_shared_endpoint_parsed_once_with_distinct_author_evidence(self):
        url = 'https://feed.example/shared'
        rows = [channel('alpha', url, ['people:simonw'], author_record_ids=['people:simonw'],
                        identity_evidence=['https://author.example/profile']),
                channel('beta', url, ['projects:openai-codex'])]
        self.write(rows)
        with self.app() as app:
            for row in rows: app.approve(row['id'])
            result = app.run('ai-engineering', list(app.plans))
            result['coverage'] = [row for row in result['coverage'] if row['endpoint'] == url]
            self.assertEqual([u for u,t in self.calls].count(url), 1)
            self.assertEqual(len(result['coverage']), 1)
            status = result['coverage'][0]
            self.assertEqual(set(status['record_ids']), {'people:simonw','projects:openai-codex'})
            self.assertEqual(status['author_record_ids'], ['people:simonw'])
            self.assertEqual(result['context']['endpoint_counts']['parsed'], 1)
            self.assertEqual(app.run('ai-engineering', list(app.plans))['context']['endpoint_counts']['cached'], 1)
            channels, states = app.channel_snapshot('ai-engineering')
            self.assertEqual(states['beta']['state'], 'cached')
            self.assertIsNotNone(states['beta']['last_successful_collection_at'])

    def test_unwired_pending_restricted_and_auth_channels_never_fetch(self):
        rows = [channel('missing', 'https://feed.example/page', ['sources:src-001'], adapter_id='structured_page'),
                channel('pending', 'https://feed.example/pending', ['sources:src-002'], access='policy_unknown'),
                channel('blocked', 'https://www.reddit.com/r/ClaudeCode/', ['sources:src-031']),
                channel('optional', 'https://feed.example/auth', ['sources:src-003'], access='authorized_optional', auth_required=True)]
        self.write(rows)
        with self.app() as app:
            for row in rows:
                with self.assertRaises(ValueError): app.approve(row['id'])
            result = app.run('ai-engineering', list(app.plans))
            custom = [row for row in result['coverage'] if row['source'] in {r['id'] for r in rows}]
            self.assertEqual({r['state'] for r in custom},
                             {'not_implemented','policy_unknown','restricted','auth_required'})
            self.assertFalse(self.calls)

    def test_service_and_unsubstantiated_author_fields_are_rejected(self):
        row = channel('bad', 'https://feed.example/rss', ['people:simonw'])
        for add in ({'service': 'fresh-bucket'}, {'wired': True}, {'author_record_ids': ['people:simonw']},
                    {'minimum_poll_seconds': 1}):
            self.write([{**row, **add}])
            with self.subTest(add=add), self.assertRaises(ValueError):
                validate_bundle(self.preset, self.root)

    def test_robots_denial_pacing_and_invalid_utf8_fail_closed(self):
        row = channel('feed', 'https://feed.example/list', ['sources:src-001'])
        self.write([row])
        for body in (b'User-agent: *\nCrawl-delay: 3600', b'User-agent: *\nDisallow: /', b'\xff'):
            with self.subTest(body=body), self.app() as app:
                app.approve('feed')
                with patch.object(app, 'transport', return_value=Response(200, {'content-type': 'text/plain'}, body)) as wire:
                    status = next(row for row in app.run('ai-engineering', list(app.plans))['coverage']
                                  if row['source'] == 'feed')
                self.assertEqual(status['state'], 'restricted')
                self.assertEqual(wire.call_args.args[0], 'https://feed.example/robots.txt')
                self.assertEqual(wire.call_count, 1)
                self.now += 86405

    def test_consecutive_failures_across_distinct_urls_share_a_service_circuit(self):
        rows = [channel(f'repo{i}', f'https://api.github.com/repos/fixture/r{i}/releases?per_page=20',
                        ['sources:src-066'], adapter_id='releases') for i in range(4)]
        self.write(rows)
        with self.app() as app:
            app.duplicate('ai-engineering','other')
            app.select_channels('other')
            for row in rows: app.approve(row['id'])
            with patch.object(app, 'transport', side_effect=TimeoutError()):
                result = app.run('other')
            custom = [row for row in result['coverage'] if row['endpoint'] in {
                row['endpoint'] for row in rows
            }]
            self.assertEqual([r['state'] for r in custom], ['failed'] * 3 + ['cooldown'])
        with self.app() as app:
            app.select_channels('other')
            self.assertEqual(app.fetch('repo3').state, 'cooldown')
            self.assertEqual(app.attempts, 0)

    def test_exact_url_gate_precedes_dns_even_on_a_reviewed_host(self):
        from radar.net import fetch_https
        allowed = {'https://feed.example/exact'}
        for wrong in ('https://feed.example/other', 'https://feed.example/exact?override=yes'):
            with self.assertRaises(ValueError):
                fetch_https(wrong, {}, allowed_urls=allowed, resolver=lambda h: self.fail('DNS before URL gate'))

    def test_json_feed_versions_and_arxiv_original_links(self):
        from radar.channels import ADAPTERS
        for version in ('1','1.1'):
            doc = json.loads(FEED)
            doc['version'] = 'https://jsonfeed.org/version/' + version
            doc['items'].append({'id': 'unsafe', 'url': 'http://local.example/x', 'title': 'Bad'})
            warnings = []
            items = ADAPTERS['json_feed'](json.dumps(doc).encode(), 'source', warnings=warnings)
            self.assertEqual([i.title for i in items], ['Agent release'])
            self.assertEqual(len(warnings), 1)
        arxiv = b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Fixture</title><link rel="alternate" href="http://arxiv.org/abs/2601.00001"/><author><name>Ada</name></author></entry></feed>'
        items = ADAPTERS['arxiv_atom'](arxiv, 'fixture', warnings=[])
        self.assertEqual([i.url for i in items], ['https://arxiv.org/abs/2601.00001'])
        self.assertEqual(items[0].author, 'Ada')

    def test_provenance_persists_per_observation_and_alias(self):
        url = 'https://feed.example/shared'
        rows = [channel('writer', url, ['people:simonw'], author_record_ids=['people:simonw'],
                        identity_evidence=['https://author.example/profile']),
                channel('project', url, ['projects:openai-codex'])]
        self.write(rows)
        with self.app() as app:
            for row in rows: app.approve(row['id'])
            app.run('ai-engineering', list(app.plans))
        with self.app() as app:
            links = app.con.execute('SELECT channel,record_id,author_channel FROM observation_channels').fetchall()
            self.assertEqual(set(links), {('writer', 'people:simonw', 1), ('project', 'projects:openai-codex', 0)})

    def test_no_same_endpoint_denial_bypass_via_another_alias(self):
        url = 'https://feed.example/shared'
        rows = [channel('allowed', url, ['sources:src-001']),
                channel('restricted', url, ['sources:src-002'], access='restricted')]
        self.write(rows)
        with self.app() as app:
            with self.assertRaises(ValueError): app.approve('allowed')
            self.assertEqual(app.run('ai-engineering', list(app.plans))['attempts'], 0)

    def test_shared_service_quota_includes_sibling_hosts_and_robots(self):
        self.write([channel('a', 'https://a.publisher.example/feed', ['sources:src-001']),
                    channel('b', 'https://b.publisher.example/feed', ['sources:src-002'])])
        with self.app(service_limit=2) as app:
            app.approve('a')
            app.approve('b')
            result = app.run('ai-engineering', list(app.plans))
            custom = [row for row in result['coverage'] if row['endpoint'] in {
                'https://a.publisher.example/feed', 'https://b.publisher.example/feed'
            }]
            self.assertEqual([r['state'] for r in custom], ['fetched', 'deferred_budget'])
            self.assertEqual(len(self.calls), 2)
            self.assertEqual(app.con.execute('SELECT DISTINCT service FROM attempts').fetchall(), [('publisher.example',)])

    def test_malformed_or_excessively_nested_json_feed_never_leaks_diagnostics(self):
        row = channel('bad', 'https://feed.example/list', ['sources:src-001'])
        self.write([row])
        doc = json.loads(FEED)
        branch = []
        doc['extension'] = branch
        for _ in range(37):
            branch.append([])
            branch = branch[0]
        with self.app() as app:
            app.approve('bad')
            responses = [Response(200, {'content-type': 'text/plain'}, b'User-agent: *\nAllow: /'),
                         Response(200, {'content-type': 'application/feed+json',
                                        'etag': '"nested-json-v1"',
                                        'last-modified': 'Tue, 09 Dec 2026 00:00:00 GMT'},
                                  json.dumps(doc).encode())]
            with patch.object(app, 'transport', side_effect=responses) as transport:
                row = next(row for row in app.run('ai-engineering', list(app.plans))['coverage']
                           if row['source'] == 'bad')
                endpoint = app.plans['bad']['endpoint']
                cache = app.con.execute(
                    'SELECT body,etag,modified FROM fetch_cache WHERE url=?', (endpoint,)
                ).fetchone()
                self.assertEqual(cache, (None, None, None))
                again = next(row for row in app.run('ai-engineering', list(app.plans))['coverage']
                             if row['source'] == 'bad')
                self.assertEqual(again['state'], 'stale')
                self.assertEqual(transport.call_count, 2)
            self.assertEqual((row['state'], row['error_code']), ('failed_parse', 'invalid_source_payload'))

    def test_legacy_name_only_approval_and_unbound_body_require_new_review(self):
        import sqlite3
        data = self.root / 'data'
        data.mkdir(mode=0o700)
        db = data / 'radar.sqlite3'
        db.touch(mode=0o600)
        row = channel('same', 'https://feed.example/items', ['sources:src-001'])
        self.write([row])
        con = sqlite3.connect(db)
        try:
            with con:
                con.execute('CREATE TABLE approvals(source TEXT PRIMARY KEY, approved_at REAL)')
                con.execute("INSERT INTO approvals VALUES ('same',0)")
                con.execute('CREATE TABLE fetch_cache(url TEXT PRIMARY KEY, body BLOB, etag TEXT, modified TEXT, fresh_until REAL)')
                con.execute('INSERT INTO fetch_cache VALUES (?,?,?,?,?)', (row['endpoint'], FEED, 'old', None, self.now+999))
        finally:
            con.close()
        with self.app() as app:
            self.assertEqual(app.approved(), [])
            self.assertEqual(app.run('ai-engineering', list(app.plans))['attempts'], 0)
            self.assertEqual(app.con.execute('SELECT body,etag FROM fetch_cache').fetchone(), (None, None))

    def test_exact_reviewed_import_starts_disabled_and_can_be_locally_approved(self):
        row = channel('known', 'https://feed.example/list', ['sources:src-001'])
        self.write([row])
        with self.app() as app:
            app.approve('known')
            exported = self.root / 'copy'
            app.export('ai-engineering', exported)
            app.import_preset(exported, replace=True)
            known = next(row for row in app.run('ai-engineering', list(app.plans))['coverage']
                         if row['source'] == 'known')
            self.assertEqual(known['state'], 'disabled')
            app.approve('known')
        with self.app() as app:
            known = next(row for row in app.run('ai-engineering', list(app.plans))['coverage']
                         if row['source'] == 'known')
            self.assertEqual(known['state'], 'fetched')
