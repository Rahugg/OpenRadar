"""Broad AI topics and Russian editorial fidelity; synthetic data only."""
import json
import unittest
from radar.core import Item


class EditorialScopeTests(unittest.TestCase):
    def test_security_and_methods_are_relevant_without_coding_brand_names(self):
        from radar.editorial import relevance_terms, category
        terms=relevance_terms('ai-engineering',{'keywords':[],'topics':[]})
        text='Joint statement on transition to post-quantum cryptography'
        self.assertTrue(any(t.lower() in text.lower() for t in terms))
        self.assertEqual(category([Item('fixture','https://example.org/a',text,description='Migrate cryptographic systems to PQC.')]),'security')
        self.assertEqual(relevance_terms('custom',{'keywords':['mine'],'topics':['custom']}),['mine','custom'])

    def test_categories_avoid_substring_collisions_and_prioritize_safety(self):
        from radar.editorial import category
        def item(t):return Item('fixture','https://example.org/a',t,description='Original publication.')
        self.assertEqual(category([item('Prompt injection attack against a coding agent')]),'security')
        self.assertEqual(category([item('A new model architecture and benchmark')]),'research')
        self.assertEqual(category([item('An agent tool for local inference')]),'tools')
        self.assertEqual(category([item('A measured workflow for evaluations')]),'practice')
        self.assertEqual(category([item('Daily company update')]),'industry')

    def test_translated_claim_must_not_invent_numbers(self):
        from radar.inference import validate_grounded_output
        evidence={'E1':{'text':'Migration is recommended; no attack is demonstrated.','url':'https://example.org/a','published_at':None}}
        data={'executive_summary':'Кратко','claims':[{'evidence_id':'E1','quote':evidence['E1']['text'],'kind':'claim','text':'RSA взломан за 2 часа.'}]}
        with self.assertRaises(ValueError):validate_grounded_output(json.dumps(data),evidence)

    def test_russian_output_cannot_silently_remain_english(self):
        from radar.inference import validate_grounded_output
        ev={'E1':{'text':'Migration is recommended.','url':'https://example.org/a','published_at':None}}
        data={'executive_summary':'Migration is recommended.','claims':[{'evidence_id':'E1','quote':'Migration is recommended.','kind':'claim','text':'Migration is recommended.'}]}
        with self.assertRaises(ValueError):validate_grounded_output(json.dumps(data),ev,language='ru')

    def test_shared_statement_is_grouped_and_categories_render_once(self):
        from radar.articles import _related_group, render_markdown
        a=Item('fixture','https://a.example/statement','Joint statement on transition to post-quantum cryptography',description='Support the migration to NIST standards.')
        b=Item('fixture','https://b.example/statement','Joint statement on transition to post-quantum cryptography',description='Support the migration to NIST standards.')
        self.assertEqual(_related_group({a.url:[a]},b),a.url)
        article={'language':'ru','title':'Газета','hours':24,'generated_at':'2026-12-03','fixture':True,'mode':'extractive','sections':[
            {'title':'Первое','category':'security','paragraphs':['Подтверждённое заявление.'],'sources':[]},
            {'title':'Второе','category':'security','paragraphs':['Отдельное мнение автора.'],'sources':[]}],
            'coverage_note':'Демонстрация.'}
        rendered=render_markdown(article)
        self.assertEqual(rendered.count('Безопасность ИИ'),1)

    def test_structured_story_categories_roles_status_and_tags_render_localized(self):
        from radar.articles import render_markdown
        article={'language':'en','title':'Digest','hours':24,'generated_at':'2026-12-03',
                 'fixture':True,'mode':'ai','introduction':'Checked summary.',
                 'sections':[{'title':'Model security evaluation', 'editorial_category':'ai_security',
                              'secondary_tags':['ai_research'], 'editorial_override':{'reason':'urgency',
                              'explanation':'Active exploit reports require early coverage.'},
                              'paragraphs':['The lab measured 12 cases.'],
                              'claims':[{'kind':'sourced_fact','claim_status':'experimental_result'}],
                              'sources':[{'url':'https://example.org/paper','label':'Original research · Lab',
                                          'role':'original_research'}]}],
                 'coverage_note':'Fixture.'}
        rendered=render_markdown(article)
        self.assertIn('AI security',rendered)
        self.assertIn('AI research',rendered)
        self.assertIn('Editorial priority: Active exploit reports require early coverage.',rendered)
        self.assertIn('Experimental result.',rendered)

    def test_existing_installation_filters_accept_security_story_without_config_reset(self):
        import socket
        import tempfile
        from datetime import datetime, timezone
        from pathlib import Path
        from unittest.mock import patch
        from radar.app import Application
        now=datetime(2026,12,3,6,tzinfo=timezone.utc).timestamp()
        with tempfile.TemporaryDirectory() as tmp, patch.object(socket.socket,'connect',side_effect=AssertionError('no live network')):
            with Application(Path(tmp)/'data',now=lambda:now) as app:
                source=next(i for i,p in app.plans.items() if p['adapter_id']=='bsky_author_feed')
                app.approve(source)
                config=app.config('ai-engineering');config['keywords']=['Claude Code'];config['topics']=['coding agents']
                with app.con:app.con.execute('UPDATE radars SET config=? WHERE id=?',(json.dumps(config),'ai-engineering'))
                plan=app.plans[source]
                item=Item(plan['record_ids'][0],'https://example.org/pqc','Joint statement on post-quantum cryptography',
                    '2026-12-03T05:00:00Z',description='The publishers recommend migration to NIST standards; no practical attack is demonstrated.',
                    channel_provenance=tuple((source,r,r in plan['author_record_ids']) for r in plan['record_ids']))
                app.store.save([item],'Synthetic statement')
                article=app.digest('ai-engineering',language='ru')['article']
                self.assertEqual(article['material_count'],1)
                self.assertEqual(article['sections'][0]['category'],'security')
                self.assertIn('Безопасность ИИ',article['markdown'])
                self.assertIn('no practical attack is demonstrated',article['markdown'])
                self.assertNotIn('openai-news-rss',app.approved())
                self.assertEqual(app.attempts,0)
                self.assertEqual(app.config('ai-engineering')['keywords'],['Claude Code'])

    def test_translation_prompt_requires_qualifications_and_separates_recommendation_from_attack(self):
        from radar.inference import _inference_prompt
        prompt=_inference_prompt({},language='ru')
        for text in ('negations','uncertainty','numbers','units','comparison baselines','recommendation','plain natural Russian'):
            self.assertIn(text,prompt)

    def test_pure_corporate_promotion_is_excluded_but_technical_analysis_is_retained(self):
        from radar.articles import _editorial_noise
        promotion=Item('fixture','https://example.org/company','Company raises funding for AI',description='We are excited to announce a new funding round and our growing partnership.')
        technical=Item('fixture','https://example.org/research','How we measured prompt injection failures',description='Our experiment compares two sandbox isolation methods and reports limitations.')
        self.assertTrue(_editorial_noise(promotion,set()))
        self.assertFalse(_editorial_noise(technical,set()))
