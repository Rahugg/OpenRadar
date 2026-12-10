import json
import sys
import unittest
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

from audit_people_coverage import (  # noqa: E402
    audit,
    bundled_registry,
    classify_person,
    research_metadata,
    validate_seed_research_rows,
)


class PeopleSourceCoverageReportTests(unittest.TestCase):
    def test_shreya_primary_site_link_and_article_do_not_qualify_x_channel(self):
        report = audit(ROOT)
        shreya = next(row for row in report['people'] if row['person_id'] == 'people:sh_reya')
        self.assertEqual(shreya['terminal_research_status'], 'inconclusive')
        self.assertTrue(shreya['queries_executed'])
        identity = next(item for item in shreya['evidence']
                        if item.get('evidence_type') == 'opened_primary_identity_page')
        self.assertEqual(identity['url'], 'https://www.sh-reya.com/')
        self.assertIn('twitter.com/sh_reya', identity['scope'])
        article = next(item for item in shreya['evidence']
                       if item.get('url') == 'https://www.sh-reya.com/blog/ai-qual-analysis/')
        self.assertEqual(article['evidence_type'], 'opened_first_party_dated_substantive_publication')
        self.assertEqual(article['publication_date'], '2026-05-21')
        self.assertIn('451 tweets', article['scope'])
        self.assertIn('does not establish that this article was cross-posted', article['scope'])
        self.assertFalse(any(channel['publication_qualified'] for channel in shreya['channels']))
        matrix = json.loads((ROOT / 'docs/source-access-matrix.json').read_text())
        source = next(row for row in matrix['records'] if row['record_id'] == 'people:sh_reya')
        self.assertEqual(source['status'], 'pending')
        self.assertFalse(source['enabled'])
        self.assertIsNone(source['canonical_endpoint'])
        self.assertIsNone(source['authorized_retrieval_method'])

    def test_theo_dated_first_party_article_does_not_qualify_channel(self):
        report = audit(ROOT)
        theo = next(row for row in report['people'] if row['person_id'] == 'people:theo')
        self.assertEqual(theo['terminal_research_status'], 'inconclusive')
        article = next(item for item in theo['evidence']
                       if item.get('url') == 'https://t3.gg/blog/post/what-is-a-harness/')
        self.assertEqual(article['evidence_type'], 'opened_first_party_dated_substantive_publication')
        self.assertEqual(article['observed_on'], '2026-12-09')
        self.assertEqual(article['publication_date'], '2026-10-22')
        self.assertIn('no explicit byline', article['scope'])
        self.assertIn('not exact post authorship', article['scope'])
        self.assertFalse(any(channel['publication_qualified'] for channel in theo['channels']))
        matrix = json.loads((ROOT / 'docs/source-access-matrix.json').read_text())
        source = next(row for row in matrix['records'] if row['record_id'] == 'people:theo')
        self.assertEqual(source['status'], 'pending')
        self.assertFalse(source['enabled'])
        self.assertIsNone(source['canonical_endpoint'])
        self.assertIsNone(source['authorized_retrieval_method'])

    def test_lee_robinson_article_evidence_does_not_qualify_a_feed(self):
        report = audit(ROOT)
        lee = next(row for row in report['people'] if row['person_id'] == 'people:leerob')
        self.assertEqual(lee['terminal_research_status'], 'inconclusive')
        site = next(row for row in lee['evidence']
                    if row.get('evidence_type') == 'opened_first_party_author_site')
        self.assertEqual(site['url'], 'https://leerob.com/')
        self.assertIn('links the seeded handle @leerob', site['scope'])
        article = next(row for row in lee['evidence']
                       if row.get('evidence_type') == 'opened_first_party_authored_publication')
        self.assertEqual(article['source_matrix_record_id'], 'people:leerob')
        self.assertEqual(article['observed_on'], '2026-12-09')
        self.assertEqual(article['publication_date'], '2026-07')
        self.assertIn('July 2026 · Lee Robinson', article['scope'])
        self.assertIn('does not establish recurring coverage', article['scope'])
        self.assertFalse(any(channel['publication_qualified'] for channel in lee['channels']))
        matrix = json.loads((ROOT / 'docs/source-access-matrix.json').read_text())
        source = next(row for row in matrix['records'] if row['record_id'] == 'people:leerob')
        self.assertIsNone(source['canonical_endpoint'])
        self.assertIsNone(source['authorized_retrieval_method'])
        self.assertFalse(source['enabled'])

    def test_dax_old_first_party_publication_does_not_imply_current_coverage(self):
        report = audit(ROOT)
        dax = next(row for row in report['people'] if row['person_id'] == 'people:thdxr')
        self.assertEqual(dax['terminal_research_status'], 'inconclusive')
        self.assertEqual(dax['identity_status'], 'verified')
        site = next(row for row in dax['evidence']
                    if row.get('evidence_type') == 'opened_first_party_author_site')
        self.assertEqual(site['url'], 'https://thdxr.com/')
        self.assertIn('links the seeded handle @thdxr', site['scope'])
        article = next(row for row in dax['evidence']
                       if row.get('evidence_type') == 'opened_first_party_authored_publication')
        self.assertEqual(article['source_matrix_record_id'], 'people:thdxr')
        self.assertEqual(article['observed_on'], '2026-12-09')
        self.assertEqual(article['publication_date'], '2021-10-20')
        self.assertIn('signed Dax Raad', article['scope'])
        self.assertIn('no current coverage', article['scope'])
        self.assertIn('no feed endpoint, terms, robots policy, or collection permission reviewed', article['scope'])
        self.assertFalse(any(channel['publication_qualified'] for channel in dax['channels']))

    def test_steipete_recent_personal_post_closes_only_the_dated_work_gap(self):
        report = audit(ROOT)
        person = next(row for row in report['people']
                      if row['person_id'] == 'people:steipete')
        evidence = next(row for row in person['evidence']
                        if row['evidence_type'] == 'opened_first_party_dated_work')
        self.assertEqual(evidence['url'], 'https://steipete.me/posts/2026/openclaw')
        self.assertEqual(evidence['publication_date'], '2026-02-14')
        self.assertEqual(evidence['observed_on'], '2026-12-09')
        self.assertEqual(evidence['source_matrix_record_id'], 'people:steipete')
        self.assertIn('signs it “Peter.”', evidence['scope'])
        self.assertIn('does not establish RSS contents', evidence['scope'])
        self.assertIn('or channel qualification', evidence['scope'])
        self.assertEqual(person['terminal_research_status'],
                         'verified_publication_channels')
        self.assertTrue(person['queries_executed'])
        qualified = {channel['channel_id'] for channel in person['channels']
                     if channel['publication_qualified']}
        self.assertEqual(qualified, {'person-bsky-steipete', 'peter-steinberger-rss'})
        self.assertTrue(all(channel['runtime_admission'] ==
                            'qualification_only_not_activation'
                            for channel in person['channels']))

        matrix = json.loads((ROOT / 'docs/source-access-matrix.json').read_text())
        source = next(row for row in matrix['records'] if row['record_id'] == 'people:steipete')
        self.assertEqual(source['research_status'], 'opened_first_party_dated_work')
        self.assertEqual(source['status'], 'pending')
        self.assertFalse(source['enabled'])
        self.assertTrue(any('does not establish complete recurring coverage' in gap
                            for gap in source['missing_evidence']))

    def test_simon_newsletter_republication_records_one_shared_origin_pair(self):
        report = audit(ROOT)
        person = next(row for row in report['people']
                      if row['person_id'] == 'people:simonw')
        evidence = next(row for row in person['evidence']
                        if row.get('evidence_type') ==
                        'opened_first_party_newsletter_republication')
        self.assertEqual(evidence['source_matrix_record_id'], 'people:simonw')
        self.assertEqual(evidence['observed_on'], '2026-12-09')
        self.assertEqual(
            evidence['url'],
            'https://simonw.substack.com/p/a-web-app-for-running-live-transcription',
        )
        self.assertIn('one shared-origin republication pair', evidence['scope'])
        self.assertIn('does not establish broader newsletter coverage', evidence['scope'])
        channel = next(row for row in person['channels'] if row['channel_id'] == 'simon')
        self.assertEqual(channel['lineage']['state'], 'shared_origin_observed')
        relationship = channel['lineage']['relationships'][0]
        self.assertEqual(relationship['kind'], 'newsletter_reprint_with_additional_content')
        self.assertEqual(relationship['publication_url'],
                         'https://simonwillison.net/2026/Dec/7/transcribe-2/')
        self.assertEqual(relationship['related_publication_url'], evidence['url'])
        self.assertEqual(relationship['observed_on'], '2026-12-09')
        self.assertIn('not a configured collection channel', relationship['detail'])
        self.assertIn('not independent corroboration', relationship['detail'])
        self.assertEqual(relationship['publication_date'], '2026-12-07')
        self.assertEqual(relationship['evidence_urls'], [
            'https://simonwillison.net/newsletters/2026/',
            'https://simonwillison.net/2026/Dec/7/transcribe-2/',
            evidence['url'],
        ])
        self.assertEqual(len(channel['lineage']['relationships']), 1)
        matrix = json.loads((ROOT / 'docs/source-access-matrix.json').read_text())
        source = next(row for row in matrix['records'] if row['record_id'] == 'people:simonw')
        self.assertEqual(channel['lineage'], source['publication_lineage'][0])
        self.assertFalse(any('substack.com' in row['endpoint'] for row in person['channels']))
        self.assertTrue(channel['publication_qualified'])
        self.assertEqual(channel['runtime_admission'], 'qualification_only_not_activation')

    def test_nathan_lambert_publication_evidence_keeps_substack_unapproved(self):
        report = audit(ROOT)
        nathan = next(row for row in report['people']
                      if row['person_id'] == 'people:natolambert')
        # The existing Bluesky channel is independently qualified; this
        # documentary observation must not qualify Interconnects.
        self.assertEqual(nathan['terminal_research_status'],
                         'verified_publication_channels')
        self.assertTrue(nathan['queries_executed'])
        identity = next(item for item in nathan['evidence']
                        if item['evidence_type'] ==
                        'opened_first_party_author_publication_identity')
        self.assertEqual(identity['observed_on'], '2026-12-09')
        self.assertIn('founded and operated by Nathan Lambert', identity['scope'])
        self.assertIn('seeded X handle @natolambert', identity['scope'])
        publication = next(item for item in nathan['evidence']
                           if item['url'].endswith('/was-i-wrong-about-open-models-and'))
        self.assertEqual(publication['publication_date'], '2026-10-30')
        self.assertEqual(publication['access_class'], 'public_page_opened')
        self.assertIn('not recurring coverage', publication['scope'])
        self.assertTrue(any(channel['channel_id'] == 'person-bsky-natolambert'
                            and channel['publication_qualified']
                            for channel in nathan['channels']))
        self.assertFalse(any('interconnects.ai' in channel['endpoint']
                             for channel in nathan['channels']))
        source = next(item for item in nathan['alternative_channels']
                      if item['url'] == 'https://www.interconnects.ai/')
        self.assertEqual(source['status'], 'proposed_unapproved')
        self.assertIsNone(source['authorized_retrieval_method'])

    def test_dated_author_publications_preserve_existing_channel_eligibility(self):
        expected = {
            'people:rasbt': {
                'terminal_status': 'verified_publication_channels',
                'url': 'https://magazine.sebastianraschka.com/p/understanding-positional-embeddings',
                'publication_date': '2026-11-15',
                'evidence_kind': 'opened_first_party_authored_publication',
                'channel_qualification': [('person-github-rasbt', False),
                                          ('person-rss-rasbt', True)],
                'detail': 'byline Sebastian Raschka, PhD',
            },
            'people:chipro': {
                'terminal_status': 'inconclusive',
                'url': 'https://huyenchip.com/2025/01/16/ai-engineering-pitfalls.html',
                'publication_date': '2025-01-16',
                'evidence_kind': 'opened_first_party_authored_publication',
                'channel_qualification': [('person-github-chipro', False)],
                'detail': 'byline Chip Huyen',
            },
            'people:jeremyphoward': {
                'terminal_status': 'verified_publication_channels',
                'url': 'https://www.fast.ai/posts/2026-11-16-solveit-launch/',
                'publication_date': '2026-11-16',
                'evidence_kind': 'opened_first_party_coauthored_publication',
                'channel_qualification': [('person-bsky-jeremyphoward', True),
                                          ('person-github-jeremyphoward', False)],
                'detail': 'Jeremy Howard and Rachel Thomas as coauthors',
            },
        }
        report = audit(ROOT)
        matrix = json.loads((ROOT / 'docs/source-access-matrix.json').read_text())
        source_rows = {row['record_id']: row for row in matrix['records']}
        for person_id, facts in expected.items():
            with self.subTest(person_id=person_id):
                person = next(row for row in report['people']
                              if row['person_id'] == person_id)
                source = source_rows[person_id]
                evidence = next(row for row in person['evidence']
                                if row['url'] == facts['url'])
                self.assertTrue(person['baseline_member'])
                self.assertEqual(person['terminal_research_status'],
                                 facts['terminal_status'])
                self.assertEqual(person['research_status'],
                                 'opened_dated_substantive_publication')
                self.assertIs(person['queries_executed'], True)
                self.assertEqual(evidence['evidence_type'], facts['evidence_kind'])
                self.assertEqual(evidence['observed_on'], '2026-12-09')
                self.assertEqual(evidence['publication_date'], facts['publication_date'])
                self.assertIn(facts['detail'], evidence['scope'])
                self.assertEqual(
                    [(channel['channel_id'], channel['publication_qualified'])
                     for channel in person['channels']],
                    facts['channel_qualification'],
                )
                self.assertEqual(source['status'], 'pending')
                self.assertFalse(source['enabled'])
                self.assertIsNone(source['canonical_endpoint'])
                self.assertIsNone(source['authorized_retrieval_method'])
                self.assertNotIn('Recent dated original contribution',
                                 source['missing_evidence'])
                self.assertIn('Source-specific retrieval policy and actual parsed endpoint',
                              source['missing_evidence'])

        chip = next(row for row in report['people'] if row['person_id'] == 'people:chipro')
        identity = next(item for item in chip['evidence']
                        if item['evidence_type'] ==
                        'opened_first_party_identity_and_channel_link')
        self.assertIn('links the seeded @chipro account', identity['scope'])

    def test_research_metadata_preserves_true_and_missing_query_states(self):
        self.assertIs(research_metadata({'queries_executed': True})['queries_executed'], True)
        self.assertIsNone(research_metadata({})['queries_executed'])
        source = {
            'queries_executed': False,
            'research_complete': None,
            'no_verified_free_channel_evidence': None,
            'alternative_channels': [
                {'url': 'https://example.org/feed', 'status': 'policy_pending',
                 'authorized_retrieval_method': 'rss'},
            ],
        }
        metadata = research_metadata(source)
        self.assertIs(metadata['research_complete'], None)
        self.assertIsNone(metadata['no_verified_free_channel_evidence'])
        self.assertEqual(metadata['alternative_channels'], source['alternative_channels'])

    def test_terminal_status_requires_actual_dated_evidence(self):
        self.assertEqual(classify_person(
            qualified=False, candidate_channels=False, research_evidence=False,
        ), 'not_researched')
        self.assertEqual(classify_person(
            qualified=False, candidate_channels=False, research_evidence=True,
        ), 'inconclusive')
        self.assertEqual(classify_person(
            qualified=False, candidate_channels=True, research_evidence=True,
        ), 'inconclusive')
        self.assertEqual(classify_person(
            qualified=True, candidate_channels=True, research_evidence=False,
        ), 'verified_publication_channels')
        self.assertEqual(classify_person(
            qualified=False, candidate_channels=False, research_evidence=True,
            explicit_no_free_channel_evidence=True,
        ), 'no_verified_free_channel')

    def test_seed_reconciliation_rejects_missing_or_duplicate_research_rows(self):
        rows = [
            {'record_id': 'people:seed-a', 'registry': 'people'},
            {'record_id': 'people:seed-b', 'registry': 'people'},
            {'record_id': 'people:addition', 'registry': 'people'},
            {'record_id': 'sources:org', 'registry': 'sources'},
        ]
        validate_seed_research_rows(['people:seed-a', 'people:seed-b'], rows)
        with self.assertRaisesRegex(ValueError, 'missing research matrix rows'):
            validate_seed_research_rows(['people:seed-a', 'people:seed-b'], rows[:1])
        with self.assertRaisesRegex(ValueError, 'duplicate people research matrix identity'):
            validate_seed_research_rows(['people:seed-a'], rows + [rows[0]])

    def test_report_reconciles_seed_and_additions_with_qualification_receipts(self):
        report = audit(ROOT)
        matrix = json.loads((ROOT / 'docs/source-access-matrix.json').read_text())
        source_rows = {row['record_id']: row for row in matrix['records']}
        self.assertEqual(report['checked_on'], '2026-12-05')
        self.assertEqual(report['latest_row_evidence_observed_on'], '2026-12-09')
        self.assertEqual(report['denominator'], {
            'original_seed_people': 92, 'additional_people': 9,
        })
        self.assertEqual(report['status_counts'], {
            'verified_publication_channels': 19,
            'no_verified_free_channel': 0,
            'inconclusive': 72,
            'not_researched': 1,
        })
        self.assertEqual(sum(report['status_counts'].values()), 92)
        self.assertEqual(len(report['people']), 92)
        self.assertEqual(len({row['person_id'] for row in report['people']}), 92)
        bundle, _, _ = bundled_registry(ROOT)
        catalog_people = {f"people:{row['id']}" for row in bundle['people']['entries']}
        seed_people = {row['person_id'] for row in report['people']}
        self.assertEqual(report['additional_people_ids'], sorted(catalog_people - seed_people))
        self.assertEqual(set(report['additional_people_ids']) & seed_people, set())
        self.assertEqual(
            report['denominator']['additional_people'],
            len(report['additional_people_ids']),
        )
        self.assertEqual(report['identity_reconciliation']['seed_people_reconciled'], {
            'count': 92, 'total': 92,
        })
        self.assertEqual(report['identity_reconciliation']['unexplained_seed_people'], [])

        for person in report['people']:
            source = source_rows[person['person_id']]
            self.assertEqual(person['queries_executed'], source.get('queries_executed'))
            self.assertEqual(person['research_complete'], source.get('research_complete'))
            self.assertEqual(person['no_verified_free_channel_evidence'],
                             source.get('no_verified_free_channel_evidence'))
            self.assertEqual(person['alternative_channels'], source.get('alternative_channels', []))
            self.assertEqual(person['evidence_gaps'], source.get('missing_evidence', []))
            self.assertEqual(person['next_research_queries'],
                             source.get('next_research_queries', []))
            evidence = person['evidence']
            self.assertIn('queries_executed', person)
            self.assertIsInstance(person['evidence_gaps'], list)
            self.assertIsInstance(person['next_research_queries'], list)
            if person['terminal_research_status'] in {
                'no_verified_free_channel', 'inconclusive',
            }:
                self.assertTrue(evidence, person['person_id'])

            for item in evidence:
                self.assertTrue(item['url'])
                self.assertTrue(item['evidence_type'])
                self.assertTrue(item['observed_on'])
                self.assertEqual(item['source_matrix_record_id'], person['person_id'])
                date.fromisoformat(item['observed_on'])
            if person['terminal_research_status'] == 'verified_publication_channels':
                self.assertTrue(any(channel.get('qualification') for channel in person['channels']))
            for channel in person['channels']:
                self.assertTrue(channel['person_id'])
                self.assertTrue(channel['publication_scope'])
                self.assertTrue(channel['channel_id'])
                self.assertIsInstance(channel['associated_record_ids'], list)
                lineage = channel['lineage']
                expected = next((item for item in source.get('publication_lineage', [])
                                 if item.get('channel_id') == channel['channel_id']), None)
                if expected:
                    self.assertEqual(lineage, expected)
                else:
                    self.assertEqual(lineage['state'], 'not_recorded')
                    self.assertEqual(lineage['relationships'], [])
                    self.assertIn('do not contain publication-pair', lineage['reason'])

        ak = next(person for person in report['people']
                  if person['person_id'] == 'people:_akhaliq')
        self.assertIs(ak['queries_executed'], True)
        self.assertEqual(ak['terminal_research_status'], 'inconclusive')
        self.assertEqual(ak['identity_status'], 'verified')
        ak_profile = next(item for item in ak['evidence']
                          if item['url'] == 'https://huggingface.co/akhaliq')
        self.assertEqual(ak_profile['evidence_type'], 'opened_primary_profile_crosslink')
        self.assertEqual(ak_profile['observed_on'], '2026-12-09')
        self.assertIn('do not establish substantive authorship', ak_profile['scope'])
        self.assertFalse(ak['channels'])

        geoffrey = next(person for person in report['people']
                         if person['person_id'] == 'people:geoffreyhuntley')
        self.assertEqual(geoffrey['terminal_research_status'], 'inconclusive')
        article = next(item for item in geoffrey['evidence']
                       if item['url'] == 'https://ghuntley.com/answer/')
        self.assertEqual(article['evidence_type'], 'opened_primary_page')
        self.assertEqual(article['observed_on'], '2026-12-07')
        self.assertEqual(article['publication_date'], '2026-11-12')
        self.assertEqual(article['access_class'], 'public_page_opened')
        self.assertEqual(article['retrieval_method'], 'browser_open')
        self.assertIn('Single article page inspected', article['retrieval_scope'])
        self.assertIn('does not establish RSS membership or collection permission',
                      article['scope'])
        self.assertIn('Confirm the exact advertised feed and access', geoffrey['reason'])
        self.assertFalse(any(channel.get('qualification') for channel in geoffrey['channels']))

        hamel = next(person for person in report['people']
                     if person['person_id'] == 'people:hamelhusain')
        self.assertEqual(hamel['terminal_research_status'], 'inconclusive')
        article = next(item for item in hamel['evidence']
                       if item['url'] == 'https://hamel.dev/blog/posts/decision-model-evals/')
        self.assertEqual(article['evidence_type'], 'opened_primary_page')
        self.assertEqual(article['observed_on'], '2026-12-07')
        self.assertEqual(article['publication_date'], '2026-10-20')
        self.assertEqual(article['access_class'], 'public_page_opened')
        self.assertEqual(article['retrieval_method'], 'browser_open')
        self.assertIn('no feed contents', article['retrieval_scope'])
        self.assertIn('Antaripa Saha', article['scope'])
        self.assertIn('not feed membership or collection permission', article['scope'])
        self.assertIn('no feed contents, API terms, or collection terms reviewed',
                      article['retrieval_scope'])
        self.assertIn('Verify the exact advertised publication endpoint', hamel['reason'])
        self.assertFalse(any(channel.get('qualification') for channel in hamel['channels']))

        addy = next(person for person in report['people']
                    if person['person_id'] == 'people:addyosmani')
        self.assertEqual(addy['terminal_research_status'], 'inconclusive')
        article = next(item for item in addy['evidence']
                       if item['url'] == 'https://addyosmani.com/blog/brownfield-agentic-engineering/')
        self.assertEqual(article['evidence_type'], 'opened_primary_page')
        self.assertEqual(article['observed_on'], '2026-12-07')
        self.assertEqual(article['publication_date'], '2026-09-14')
        self.assertEqual(article['access_class'], 'public_page_opened')
        self.assertEqual(article['retrieval_method'], 'browser_open')
        self.assertIn('no separate byline', article['scope'])
        self.assertIn('authorship is supported by its placement on Addy Osmani’s own site',
                      article['scope'])
        self.assertIn('matching “Personal Blog” listing', article['scope'])
        self.assertIn('Does not establish RSS availability or collection permission',
                      article['scope'])
        self.assertIn('no feed contents', article['retrieval_scope'])
        self.assertIn('API terms, or collection terms reviewed', article['retrieval_scope'])
        self.assertIn('no feed endpoint or collection policy verified', addy['reason'])
        self.assertFalse(any(channel.get('qualification') for channel in addy['channels']))

        charity = next(person for person in report['people']
                       if person['person_id'] == 'people:mipsytipsy')
        self.assertEqual(charity['terminal_research_status'], 'inconclusive')
        self.assertEqual(charity['research_status'],
                         'primary_author_publication_observed_seed_identity_unverified')
        self.assertEqual(charity['identity_status'], 'unverified')
        article = next(item for item in charity['evidence']
                       if item['url'] == 'https://charity.wtf/p/confessions-of-an-unrepentant-slop?embedding_publication_id=872881')
        self.assertEqual(article['evidence_type'], 'opened_primary_page')
        self.assertEqual(article['observed_on'], '2026-12-09')
        self.assertEqual(article['publication_date'], '2026-09-14')
        self.assertEqual(article['access_class'], 'public_page_opened')
        self.assertEqual(article['retrieval_method'], 'browser_open')
        self.assertIn('not identity linkage to the seeded X handle', article['scope'])
        self.assertIn('No feed contents or access-policy authorization reviewed',
                      article['retrieval_scope'])
        self.assertFalse(any(channel.get('qualification') for channel in charity['channels']))

        kent = next(person for person in report['people']
                    if person['person_id'] == 'people:kentbeck')
        self.assertEqual(kent['terminal_research_status'], 'inconclusive')
        self.assertEqual(kent['research_status'], 'first_party_author_publication_observed')
        self.assertIn('Recent TDD/agent work remains unverified', kent['reason'])
        article = next(item for item in kent['evidence']
                       if item['url'] == 'https://newsletter.kentbeck.com/p/baking-a-model'
                       and item['evidence_type'] == 'opened_primary_page')
        self.assertEqual(article['observed_on'], '2026-12-09')
        self.assertEqual(article['publication_date'], '2026-08-14')
        self.assertEqual(article['access_class'], 'public_page_opened')
        self.assertEqual(article['retrieval_method'], 'browser_open')
        self.assertIn('does not establish feed membership or collection permission', article['scope'])
        self.assertIn('No feed contents, subscription access, terms, or collection policy reviewed',
                      article['retrieval_scope'])
        self.assertFalse(any(channel.get('qualification') for channel in kent['channels']))

        poteto = next(person for person in report['people']
                      if person['person_id'] == 'people:poteto')
        self.assertEqual(poteto['terminal_research_status'], 'inconclusive')
        talk = next(item for item in poteto['evidence']
                    if item['url'] == 'https://ai.engineer/code/2026/talks/lauren-tan')
        self.assertEqual(talk['evidence_type'], 'opened_primary_event_page')
        self.assertEqual(talk['observed_on'], '2026-12-09')
        self.assertEqual(talk['publication_date'], '2026-11-11')
        self.assertIn('editorial summary is not treated as her authored prose', talk['scope'])
        self.assertEqual(talk['access_class'], 'public_page_opened')
        self.assertIn('No transcript or publishing-feed policy was reviewed',
                      talk['retrieval_scope'])
        self.assertTrue(poteto['queries_executed'])
        self.assertIsNone(poteto['research_complete'])
        self.assertFalse(any(channel['publication_qualified'] for channel in poteto['channels']))

        harper = next(person for person in report['people']
                      if person['person_id'] == 'people:harper')
        self.assertEqual(harper['terminal_research_status'], 'inconclusive')
        self.assertEqual(harper['research_status'], 'unavailable_with_snippet')
        self.assertEqual(harper['identity_status'], 'verified')
        unavailable = next(item for item in harper['evidence']
                           if item['url'] == 'https://harper.blog/')
        self.assertEqual(unavailable['evidence_type'], 'unavailable')
        self.assertEqual(unavailable['observed_on'], '2026-12-01')
        self.assertEqual(unavailable['scope'], 'Reader 403; stopped.')
        self.assertIsNone(harper['research_complete'])
        self.assertIsNone(harper['no_verified_free_channel_evidence'])
        self.assertEqual(harper['evidence_gaps'], [
            'Find independently accessible first-party dated original work; preserve host read failure.'
        ])
        github_activity = next(channel for channel in harper['channels']
                               if channel['adapter'] == 'github_activity')
        self.assertFalse(github_activity['publication_qualified'])
        self.assertEqual(github_activity['runtime_admission'], 'qualification_only_not_activation')

        matt = next(person for person in report['people']
                    if person['person_id'] == 'people:mattpocockuk')
        pending_feed = next(row for row in matt['alternative_channels']
                            if row.get('status') == 'policy_pending')
        self.assertEqual(pending_feed['url'], 'https://www.aihero.dev/rss.xml')
        self.assertEqual(pending_feed['authorized_retrieval_method'], 'rss')
        self.assertIn('no new live smoke or runtime approval', pending_feed['validation'])
        pending_channel_rows = [channel for channel in matt['channels']
                                if channel['endpoint'] == pending_feed['url']]
        self.assertTrue(pending_channel_rows)
        self.assertTrue(all(not channel['publication_qualified'] and
                            not channel.get('qualification')
                            for channel in pending_channel_rows))

        declared_channels = {
            row['id']: row for row in json.loads(
                (ROOT / 'presets/ai-engineering/channels.json').read_text()
            )['entries']
        }
        qualification_receipts = {
            row['source']: row for row in json.loads(
                (ROOT / 'docs/publication-qualifications.json').read_text()
            )['entries']
        }
        for person in report['people']:
            for channel in person['channels']:
                declared = declared_channels[channel['channel_id']]
                self.assertEqual(channel['person_id'], person['person_id'])
                self.assertIn(person['person_id'], declared['author_record_ids'])
                self.assertEqual(channel['endpoint'], declared['endpoint'])
                self.assertEqual(channel['adapter'], declared['adapter_id'])
                self.assertEqual(channel['associated_record_ids'], sorted(declared['record_ids']))
                if channel['publication_qualified']:
                    receipt = qualification_receipts[channel['channel_id']]
                    self.assertEqual(receipt['endpoint'], channel['endpoint'])
                    self.assertEqual(receipt['adapter'], channel['adapter'])
                    self.assertEqual(channel['qualification']['fingerprint'], receipt['fingerprint'])
                    self.assertEqual(channel['qualification']['evidence_url'], receipt['sample']['url'])
                    self.assertTrue(any(
                        item.get('channel_id') == channel['channel_id']
                        and item.get('source_matrix_record_id') == person['person_id']
                        and item['url'] == receipt['sample']['url']
                        for item in person['evidence']
                    ))

        qualified = [channel for person in report['people'] for channel in person['channels']
                     if channel['publication_qualified']]
        self.assertEqual(report['channel_coverage']['qualified_publication_channels'], len(qualified))
        self.assertEqual(
            report['channel_coverage']['seed_people_with_qualified_publication_channel'],
            sum(any(channel['publication_qualified'] for channel in person['channels'])
                for person in report['people']),
        )
        self.assertTrue(all(channel['runtime_admission'] == 'qualification_only_not_activation'
                            for person in report['people'] for channel in person['channels']))

    def test_source_inventory_preserves_distinct_recorded_outcomes_without_admission(self):
        report = audit(ROOT)
        matrix = json.loads((ROOT / 'docs/source-access-matrix.json').read_text())
        source_rows = [row for row in matrix['records'] if row['registry'] == 'sources']
        inventory = report['source_inventory']
        self.assertEqual(inventory['matrix_record_count'], len(source_rows))
        self.assertEqual(inventory['status_counts'], dict(sorted(Counter(
            row.get('status', 'not_recorded') for row in source_rows
        ).items())))
        records = {row['source_record_id']: row for row in inventory['records']}
        expected_kind_counts = Counter(row.get('kind') or 'not_classified' for row in records.values())
        expected_kind_status = {}
        for row in records.values():
            kind = row.get('kind') or 'not_classified'
            status = row.get('status') or 'not_recorded'
            expected_kind_status.setdefault(kind, Counter())[status] += 1
        self.assertEqual(inventory['kind_counts'], dict(sorted(expected_kind_counts.items())))
        self.assertEqual(inventory['kind_status_counts'], {
            kind: dict(sorted(counts.items()))
            for kind, counts in sorted(expected_kind_status.items())
        })
        self.assertEqual(sum(inventory['kind_counts'].values()), inventory['matrix_record_count'])

        netflix = records['sources:src-netflix-tech']
        self.assertEqual(netflix['status'], 'unavailable')
        self.assertEqual(netflix['access_status'], 'unavailable')
        self.assertEqual(netflix['intended_data'], 'Original tools, AI methods/comparisons and substantive backend/engineering publications')
        self.assertEqual(netflix['authorized_retrieval_method'], 'Public publisher RSS subscription only')
        self.assertEqual(netflix['robots_terms_api_restrictions'], 'Reviewed offered syndication only; runtime robots/denials still gate. No arbitrary HTML crawling.')
        self.assertEqual(netflix['identity_scope'], 'Named publisher; no automatic social-profile binding')
        self.assertFalse(netflix['enabled'])
        redirect = next(row for row in netflix['validation_evidence']
                        if row['evidence_kind'] == 'bounded_runtime_smoke')
        self.assertIn('http_redirect_rejected', redirect['scope'])
        self.assertIn('no alternate-route bypass', netflix['missing_evidence'][0])

        swiggy = records['sources:src-swiggy-bytes']
        self.assertEqual(swiggy['status'], 'pending')
        self.assertEqual(swiggy['access_status'], 'policy_unknown')
        self.assertEqual(swiggy['identity_status'], 'unverified')
        self.assertIsNone(swiggy['authorized_retrieval_method'])
        self.assertEqual(swiggy['cost'], 'No paid access authorized')
        self.assertFalse(swiggy['enabled'])
        self.assertIn('page could not be read', swiggy['validation_evidence'][0]['scope'])

        birgitta = records['sources:src-015']
        robots = next(row for row in birgitta['validation_evidence']
                      if row['evidence_kind'] == 'reader_http_status')
        self.assertIn('HTTP 404', robots['scope'])
        self.assertIn('does not establish permission', robots['scope'])
        self.assertTrue(all(not row['enabled'] for row in inventory['records']))

        ncsc = records['sources:src-ncsc']
        self.assertEqual(ncsc['status'], 'pending')
        self.assertEqual(ncsc['access_status'], 'policy_unknown')
        self.assertIsNone(ncsc['canonical_endpoint'])
        self.assertIsNone(ncsc['authorized_retrieval_method'])
        self.assertFalse(ncsc['enabled'])
        advisory = next(row for row in ncsc['validation_evidence']
                        if row['evidence_kind'] == 'opened_official_advisory_record')
        self.assertEqual(advisory['checked_on'], '2026-12-09')
        self.assertEqual(advisory['publication_date'], '2023-11-27')
        self.assertIn('NCSC, CISA and 21 other agencies', advisory['scope'])
        self.assertIn('not a recurring source endpoint', advisory['scope'])

        hn = records['sources:src-059']
        self.assertEqual(hn['status'], 'pending')
        self.assertFalse(hn['enabled'])
        self.assertEqual(hn['canonical_endpoint'],
                         'https://hacker-news.firebaseio.com/v0/newstories.json')
        api_docs = next(row for row in hn['validation_evidence']
                        if row['evidence_kind'] ==
                        'opened_official_api_documentation')
        self.assertEqual(api_docs['checked_on'], '2026-12-01')
        self.assertIn('up to 500 top/new story IDs', api_docs['scope'])
        self.assertIn('submission creation, not original article publication',
                      api_docs['scope'])
        self.assertIn('does not establish current live reachability', api_docs['scope'])
        self.assertIn('no feed/API request', api_docs['retrieval_scope'])

        hn_search = records['sources:src-060']
        self.assertEqual(hn_search['status'], 'pending')
        self.assertFalse(hn_search['enabled'])
        self.assertIsNone(hn_search['canonical_endpoint'])
        self.assertIsNone(hn_search['authorized_retrieval_method'])
        lineage = hn_search['data_lineage']
        self.assertEqual(lineage['relation'], 'derived_index_of')
        self.assertEqual(lineage['source_record_ids'], ['sources:src-059'])
        self.assertIn('not an independent publication source', lineage['scope'])
        report_hn_search = next(row for row in inventory['records']
                                if row['source_record_id'] == 'sources:src-060')
        self.assertEqual(report_hn_search['data_lineage'], lineage)
        self.assertEqual(report_hn_search['status'], 'pending')
        self.assertFalse(report_hn_search['enabled'])

        lobsters = records['sources:src-061']
        self.assertEqual(lobsters['status'], 'pending')
        self.assertFalse(lobsters['enabled'])
        self.assertEqual(lobsters['canonical_endpoint'], 'https://lobste.rs/rss')
        self.assertIsNone(lobsters['authorized_retrieval_method'])
        self.assertEqual(lobsters['research_status'], 'documentary_review')
        feed_docs = next(row for row in lobsters['validation_evidence']
                         if row['evidence_kind'] ==
                         'opened_official_community_feed_documentation')
        self.assertEqual(feed_docs['checked_on'], '2026-12-10')
        self.assertIn('public site-wide and per-tag RSS feeds', feed_docs['scope'])
        self.assertIn('submitters choose tags', feed_docs['scope'])
        self.assertIn('does not establish permission to republish', feed_docs['scope'])
        self.assertIn('RSS endpoint was linked/documented but not requested',
                      feed_docs['retrieval_scope'])

        metr = records['sources:src-metr']
        self.assertEqual(metr['status'], 'pending')
        self.assertEqual(metr['access_status'], 'policy_unknown')
        self.assertEqual(metr['intended_data'],
                         'Original METR independent evaluations and research on AI capabilities and risks')
        self.assertIsNone(metr['canonical_endpoint'])
        self.assertIsNone(metr['authorized_retrieval_method'])
        self.assertFalse(metr['enabled'])
        evaluation = next(row for row in metr['validation_evidence']
                          if row['evidence_kind'] == 'opened_first_party_independent_evaluation')
        self.assertEqual(evaluation['checked_on'], '2026-12-09')
        self.assertEqual(evaluation['publication_date'], '2026-11-05')
        self.assertIn('self-described as independent', evaluation['scope'])
        self.assertIn('unilateral redaction rights', evaluation['scope'])
        self.assertIn('did not request or receive samples of unreleased models', evaluation['scope'])
        methodology = next(row for row in metr['validation_evidence']
                           if row['evidence_kind'] ==
                           'opened_first_party_evaluation_methodology_and_limits')
        self.assertEqual(methodology['checked_on'], '2026-12-09')
        self.assertIn('no longer actively updated', methodology['scope'])
        self.assertIn('over 100 software tasks', methodology['scope'])
        self.assertIn('measurements above 16 hours are unreliable', methodology['scope'])
        self.assertIn('comprehensive model coverage is not promised', methodology['scope'])
        self.assertIn('license is stated for the data and plots only', methodology['scope'])
        self.assertIn('does not establish feed/API terms or collection permission',
                      methodology['scope'])

        nist = records['sources:src-nist-genai-eval']
        self.assertEqual(nist['status'], 'pending')
        self.assertEqual(nist['access_status'], 'policy_unknown')
        self.assertFalse(nist['enabled'])
        self.assertIsNone(nist['canonical_endpoint'])
        self.assertIsNone(nist['authorized_retrieval_method'])
        program = next(row for row in nist['validation_evidence']
                       if row['evidence_kind'] ==
                       'opened_official_government_genai_evaluation_program')
        self.assertEqual(program['checked_on'], '2026-12-09')
        self.assertEqual(program['publication_date'], '2025-09-29')
        self.assertIn('administered by the Technology Test and Evaluation Division',
                      program['scope'])
        self.assertIn('Code Challenge 2025', program['scope'])
        self.assertIn('does not present specific evaluation results', program['scope'])
        self.assertIn('No feed/API, terms, challenge-platform access, or collection permission',
                      program['scope'])

        aisi = records['sources:src-aisi-frontier-trends']
        self.assertEqual(aisi['status'], 'pending')
        self.assertEqual(aisi['access_status'], 'policy_unknown')
        self.assertFalse(aisi['enabled'])
        self.assertIsNone(aisi['canonical_endpoint'])
        self.assertIsNone(aisi['authorized_retrieval_method'])
        report_evidence = next(row for row in aisi['validation_evidence']
                               if row['evidence_kind'] ==
                               'opened_official_government_frontier_ai_evaluation_report')
        self.assertIn('more than 30 frontier systems', report_evidence['scope'])
        self.assertIn('not a forecast or model/developer comparison',
                      report_evidence['scope'])
        self.assertIn('not independent replication', report_evidence['scope'])
        factsheet = next(row for row in aisi['validation_evidence']
                         if row['evidence_kind'] ==
                         'opened_official_government_report_factsheet')
        self.assertEqual(factsheet['publication_date'], '2025-12-18')
        self.assertIn('does not establish independent replication', factsheet['scope'])

        google_security = records['sources:src-google-security']
        self.assertEqual(google_security['status'], 'pending')
        self.assertEqual(google_security['access_status'], 'public_allowed')
        self.assertFalse(google_security['enabled'])
        helpbench = next(row for row in google_security['validation_evidence']
                         if row['evidence_kind'] ==
                         'opened_first_party_joint_research_publication')
        self.assertEqual(helpbench['checked_on'], '2026-12-09')
        self.assertEqual(helpbench['publication_date'], '2026-11-17')
        self.assertIn('450-question benchmark', helpbench['scope'])
        self.assertIn('not an independent evaluation of Google', helpbench['scope'])
        preprint = next(row for row in google_security['validation_evidence']
                        if row['evidence_kind'] == 'opened_joint_research_preprint')
        self.assertEqual(preprint['publication_date'], '2026-06-23')
        self.assertIn('University College London and Google affiliations', preprint['scope'])
        self.assertIn('labels this copy a preprint', preprint['scope'])

    def test_cisa_roadmap_inventory_preserves_historical_plan_and_access_limits(self):
        report = audit(ROOT)
        source = next(row for row in report['source_inventory']['records']
                      if row['source_record_id'] == 'sources:src-cisa-ai-roadmap')
        self.assertEqual(source['kind'], 'official_site')
        self.assertEqual(source['status'], 'pending')
        self.assertEqual(source['access_status'], 'policy_unknown')
        self.assertFalse(source['enabled'])
        self.assertIsNone(source['canonical_endpoint'])
        self.assertIsNone(source['authorized_retrieval_method'])
        evidence = next(item for item in source['validation_evidence']
                        if item['evidence_kind'] ==
                        'opened_official_government_ai_security_roadmap')
        self.assertEqual(evidence['checked_on'], '2026-12-09')
        self.assertEqual(evidence['publication_date'], '2023-11')
        self.assertIn('2023–2024 AI Roadmap', evidence['scope'])
        self.assertIn('past planning period', evidence['scope'])
        self.assertIn('not evidence that each action occurred', evidence['scope'])
        self.assertIn('no feed/API, terms, or collection permission', evidence['scope'])
        guidance = next(item for item in source['validation_evidence']
                        if item['evidence_kind'] ==
                        'opened_official_multilateral_secure_by_design_guidance')
        self.assertEqual(guidance['checked_on'], '2026-12-09')
        self.assertEqual(guidance['publication_date'], '2023-10')
        self.assertIn('names CISA and partner government cybersecurity agencies',
                      guidance['scope'])
        self.assertIn('principles apply to AI software systems and models', guidance['scope'])
        self.assertIn('or current feed coverage', guidance['scope'])
        self.assertIn('no feed/API, terms, or collection permission', guidance['scope'])
        playbook = next(item for item in source['validation_evidence']
                        if item['evidence_kind'] ==
                        'opened_official_ai_cybersecurity_information_sharing_playbook')
        self.assertEqual(playbook['checked_on'], '2026-12-09')
        self.assertEqual(playbook['publication_date'], '2025-01-14')
        self.assertIn('CISA led its development', playbook['scope'])
        self.assertIn('voluntary sharing of AI-related incident and vulnerability',
                      playbook['scope'])
        self.assertIn('does not grant permission to collect CISA publications',
                      playbook['scope'])
        self.assertIn('does not create public requirements', playbook['scope'])
        self.assertIn('no feed/API, terms, or collection permission', playbook['scope'])
        catalog = json.loads((ROOT / 'presets/ai-engineering/sources.yaml').read_text())
        self.assertTrue(any(row['id'] == 'src-cisa-ai-roadmap' and not row['enabled']
                            and row['collection_endpoint'] is None
                            for row in catalog['entries']))
        self.assertEqual(report['source_inventory']['matrix_record_count'], 95)

    def test_trail_of_bits_patching_article_records_practitioner_limits(self):
        report = audit(ROOT)
        source = next(row for row in report['source_inventory']['records']
                      if row['source_record_id'] == 'sources:src-trailofbits')
        self.assertEqual(source['status'], 'pending')
        self.assertEqual(source['access_status'], 'policy_unknown')
        self.assertFalse(source['enabled'])
        self.assertIsNone(source['authorized_retrieval_method'])
        evidence = next(item for item in source['validation_evidence']
                        if item['evidence_kind'] ==
                        'opened_first_party_practitioner_evaluation_review')
        self.assertEqual(evidence['checked_on'], '2026-12-09')
        self.assertEqual(evidence['publication_date'], '2026-09-15')
        self.assertIn('2,634 of 3,067 patches', evidence['scope'])
        self.assertIn('does not establish a complete repair', evidence['scope'])
        self.assertIn('joint initiative with OpenAI', evidence['scope'])
        self.assertIn('not independent replication', evidence['scope'])
        self.assertIn('collection permission were not reviewed', evidence['scope'])

    def test_microsoft_research_agentrx_records_first_party_evaluation_limits(self):
        report = audit(ROOT)
        source = next(row for row in report['source_inventory']['records']
                      if row['source_record_id'] == 'sources:src-microsoft-research')
        self.assertEqual(source['status'], 'pending')
        self.assertEqual(source['access_status'], 'policy_unknown')
        self.assertFalse(source['enabled'])
        self.assertEqual(source['canonical_endpoint'], 'https://www.microsoft.com/en-us/research/feed/')
        self.assertIsNone(source['authorized_retrieval_method'])
        evidence = next(item for item in source['validation_evidence']
                        if item['evidence_kind'] ==
                        'opened_first_party_corporate_research_evaluation')
        self.assertEqual(evidence['checked_on'], '2026-12-09')
        self.assertEqual(evidence['publication_date'], '2026-03-12')
        self.assertIn('115 manually annotated failed trajectories', evidence['scope'])
        self.assertIn('not an independent evaluation', evidence['scope'])
        self.assertIn('no feed/API policy or collection permission', evidence['scope'])

    def test_thariq_first_party_personal_site_does_not_qualify_channel(self):
        report = audit(ROOT)
        thariq = next(row for row in report['people'] if row['person_id'] == 'people:trq212')
        self.assertEqual(thariq['terminal_research_status'], 'inconclusive')
        self.assertTrue(thariq['queries_executed'])
        self.assertTrue(any(
            item['url'] == 'https://www.thariq.io/blog/repetition/'
            and item['publication_date'] == '2026-11-27'
            and 'not evidence of AI engineering' in item['scope']
            for item in thariq['evidence']
        ))
        self.assertTrue(all(not channel['publication_qualified'] for channel in thariq['channels']))
        site = next(item for item in thariq['alternative_channels']
                    if item['url'] == 'https://www.thariq.io/')
        self.assertEqual(site['status'], 'proposed_unapproved')
        self.assertIsNone(site['authorized_retrieval_method'])

    def test_amanda_askell_first_party_publication_keeps_channel_gaps_open(self):
        report = audit(ROOT)
        amanda = next(row for row in report['people'] if row['person_id'] == 'people:amandaaskell')
        self.assertEqual(amanda['terminal_research_status'], 'inconclusive')
        self.assertEqual(amanda['research_status'], 'query_executed_primary_verification_pending')
        self.assertEqual(amanda['identity_status'], 'unverified')
        self.assertTrue(amanda['queries_executed'])
        self.assertIsNone(amanda['no_verified_free_channel_evidence'])
        publication = next(item for item in amanda['evidence']
                           if item['url'].endswith('/claudes-constitution.pdf')
                           and item['evidence_type'] == 'opened_primary_author_publication')
        self.assertEqual(publication['evidence_type'], 'opened_primary_author_publication')
        self.assertEqual(publication['publication_date'], '2026-01-21')
        self.assertEqual(publication['observed_on'], '2026-12-09')
        self.assertIn('primary author', publication['scope'])
        self.assertIn('not evidence of AI-engineering publication-channel coverage', publication['scope'])
        self.assertTrue(all(not channel['publication_qualified'] for channel in amanda['channels']))

        matrix = json.loads((ROOT / 'docs/source-access-matrix.json').read_text())
        source = next(row for row in matrix['records'] if row['record_id'] == 'people:amandaaskell')
        self.assertIsNone(source['authorized_retrieval_method'])
        self.assertFalse(source['enabled'])
        self.assertEqual(source['alternative_channels'], [])
        self.assertIn('seeded X handle @AmandaAskell', source['identity_scope'])

    def test_epoch_benchmark_review_role_and_conflict_limits_are_reported(self):
        report = audit(ROOT)
        source = next(row for row in report['source_inventory']['records']
                      if row['source_record_id'] == 'sources:src-epoch-ai')
        review = next(item for item in source['validation_evidence']
                      if item['evidence_kind'] ==
                      'opened_first_party_independent_benchmark_review_methodology')

        self.assertEqual(source['status'], 'pending')
        self.assertFalse(source['enabled'])
        self.assertIsNone(source['canonical_endpoint'])
        self.assertEqual(review['checked_on'], '2026-12-09')
        self.assertIn('external AI benchmarks', review['scope'])
        self.assertIn('conflict of interest', review['scope'])
        self.assertIn('does not establish methodological independence', review['scope'])
        self.assertIn('collection permission', review['scope'])

    def test_ncsc_assessment_records_official_role_and_classified_evidence_limits(self):
        report = audit(ROOT)
        source = next(row for row in report['source_inventory']['records']
                      if row['source_record_id'] == 'sources:src-ncsc')
        assessment = next(item for item in source['validation_evidence']
                          if item['evidence_kind'] == 'opened_official_threat_assessment')

        self.assertEqual(source['status'], 'pending')
        self.assertFalse(source['enabled'])
        self.assertEqual(assessment['publication_date'], '2026-11-03')
        self.assertIn('NCSC Assessment combines classified intelligence', assessment['scope'])
        self.assertIn('not predictions', assessment['scope'])
        self.assertIn('not access to underlying classified evidence', assessment['scope'])
        self.assertIn('collection permission', assessment['scope'])

        joint = next(item for item in source['validation_evidence']
                     if item['evidence_kind'] ==
                     'opened_official_joint_evaluation_assessment')
        self.assertEqual(joint['checked_on'], '2026-12-09')
        self.assertEqual(joint['publication_date'], '2026-12-01')
        self.assertIn('conducted by the AI Security Institute working with NCSC',
                      joint['scope'])
        self.assertIn('not a perfect live-enterprise simulation', joint['scope'])
        self.assertIn('not independent replication', joint['scope'])
        self.assertEqual(source['status'], 'pending')
        self.assertFalse(source['enabled'])
        self.assertIsNone(source['authorized_retrieval_method'])
        self.assertIn('collection permission', joint['scope'])

    def test_kent_dodds_dated_agent_engineering_article_keeps_feed_unqualified(self):
        report = audit(ROOT)
        person = next(row for row in report['people']
                      if row['person_id'] == 'people:kentcdodds')
        article = next(item for item in person['evidence']
                       if item['evidence_type'] ==
                       'opened_first_party_dated_substantive_publication')
        matrix = json.loads((ROOT / 'docs/source-access-matrix.json').read_text())
        source = next(row for row in matrix['records']
                      if row['record_id'] == 'people:kentcdodds')

        self.assertEqual(person['terminal_research_status'], 'inconclusive')
        self.assertEqual(person['research_status'], 'opened_primary_dated_substantive_work')
        self.assertEqual(article['publication_date'], '2026-09-24')
        self.assertEqual(article['source_matrix_record_id'], 'people:kentcdodds')
        self.assertIn('Written by Kent C. Dodds', article['scope'])
        self.assertIn('no recurring feed coverage', article['scope'])
        self.assertIsNone(source['canonical_endpoint'])
        self.assertIsNone(source['authorized_retrieval_method'])
        self.assertFalse(source['enabled'])
        self.assertTrue(all(not channel['publication_qualified']
                            for channel in person['channels']))

    def test_clement_delangue_first_party_testimony_keeps_channel_gaps_open(self):
        report = audit(ROOT)
        clement = next(row for row in report['people']
                       if row['person_id'] == 'people:clementdelangue')
        self.assertEqual(clement['terminal_research_status'], 'inconclusive')
        self.assertEqual(clement['research_status'], 'query_executed_primary_verification_pending')
        self.assertEqual(clement['identity_status'], 'unverified')
        self.assertTrue(clement['queries_executed'])
        statement = next(item for item in clement['evidence']
                         if item['url'].endswith('/clem_ai_insight_forum.pdf')
                         and item['evidence_type'] == 'opened_primary_author_publication')
        self.assertEqual(statement['publication_date'], '2023-09-13')
        self.assertEqual(statement['observed_on'], '2026-12-09')
        self.assertIn('Written Opening Statement of Clement Delangue', statement['scope'])
        self.assertIn('not evidence of current engineering-publication coverage', statement['scope'])
        self.assertTrue(all(not channel['publication_qualified'] for channel in clement['channels']))

        matrix = json.loads((ROOT / 'docs/source-access-matrix.json').read_text())
        source = next(row for row in matrix['records'] if row['record_id'] == 'people:clementdelangue')
        self.assertIsNone(source['authorized_retrieval_method'])
        self.assertFalse(source['enabled'])
        self.assertEqual(source['alternative_channels'], [])
        self.assertIn('seeded X handle @ClementDelangue', source['identity_scope'])

    def test_cat_wu_first_party_acknowledgement_keeps_identity_and_channel_gaps_open(self):
        report = audit(ROOT)
        cat = next(row for row in report['people'] if row['person_id'] == 'people:catwu')
        self.assertEqual(cat['terminal_research_status'], 'inconclusive')
        self.assertEqual(cat['research_status'], 'query_executed_primary_verification_pending')
        self.assertEqual(cat['identity_status'], 'unverified')
        self.assertTrue(cat['queries_executed'])
        evidence = next(item for item in cat['evidence']
                        if item['url'] == 'https://www.anthropic.com/research/claude-code-expertise'
                        and item['evidence_type'] == 'first_party_engineering_research_acknowledgement')
        self.assertEqual(evidence['publication_date'], '2026-06-16')
        self.assertEqual(evidence['observed_on'], '2026-12-09')
        self.assertIn('does not specify Cat Wu', evidence['scope'])
        self.assertIn('seeded X handle @catwu', evidence['scope'])
        self.assertTrue(all(not channel['publication_qualified'] for channel in cat['channels']))

        matrix = json.loads((ROOT / 'docs/source-access-matrix.json').read_text())
        source = next(row for row in matrix['records'] if row['record_id'] == 'people:catwu')
        redirect = next(item for item in source['validation_evidence']
                        if item['evidence_kind'] ==
                        'opened_primary_slug_redirects_to_different_authored_article')
        self.assertEqual(redirect['checked_on'], '2026-12-09')
        self.assertEqual(redirect['publication_date'], '2026-04-29')
        self.assertIn('attributes its first-person article to Jess Yan', redirect['scope'])
        self.assertIn('does not substantiate Cat Wu authorship', redirect['scope'])
        self.assertIn('does not establish that a separate Cat Wu article never existed',
                      redirect['scope'])
        self.assertIsNone(source['authorized_retrieval_method'])
        self.assertFalse(source['enabled'])
        self.assertEqual(source['alternative_channels'], [])


    def test_gergely_dated_publication_keeps_paywall_and_admission_limits(self):
        report = audit(ROOT)
        row = next(person for person in report['people']
                   if person['person_id'] == 'people:gergelyorosz')
        evidence = next(item for item in row['evidence']
                        if item['evidence_type'] ==
                        'opened_first_party_dated_work_with_access_limit')

        self.assertEqual(row['terminal_research_status'], 'inconclusive')
        self.assertEqual(row['research_status'], 'opened_first_party_dated_work')
        self.assertEqual(evidence['publication_date'], '2026-10-06')
        self.assertEqual(evidence['source_matrix_record_id'], 'people:gergelyorosz')
        self.assertEqual(evidence['access_class'], 'public_page_with_paid_bonus_content')
        self.assertIn('not free access to the full article', evidence['scope'])
        self.assertIn('feed/API policy', evidence['scope'])
        self.assertTrue(all(not channel['publication_qualified']
                            for channel in row['channels']))


if __name__ == '__main__':
    unittest.main()
