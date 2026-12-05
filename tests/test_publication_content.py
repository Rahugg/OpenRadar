"""Feed content and semantic release filtering regressions, no live access."""
import json
import unittest

from radar.core import Item, parse_feed, parse_json_feed
from radar.articles import _editorial_noise


class PublicationContentTests(unittest.TestCase):
    def test_rss_encoded_content_wins_over_teaser_and_keeps_late_details(self):
        body=('<?xml version="1.0"?><rss xmlns:content="http://purl.org/rss/1.0/modules/content/">'
              '<channel><item><title>Agent harness experiment</title><link>https://example.org/experiment</link>'
              '<description>Short teaser</description><content:encoded><![CDATA[<p>'+ 'Context '*100+
              '</p><p>cache_key reduced calls by 37%; limit=64.</p>]]></content:encoded></item></channel></rss>')
        item=parse_feed(body.encode(),'fixture')[0]
        self.assertIn('cache_key reduced calls by 37%; limit=64.',item.description)
        self.assertIn('\n\n',item.description)

    def test_atom_and_json_full_content_precede_summary(self):
        text='Evidence '*100+'Important late engineering detail.'
        atom=('<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Experiment</title>'
              '<link href="https://example.org/a"/><summary>Teaser</summary><content>'+text+'</content></entry></feed>')
        self.assertIn('Important late engineering detail.',parse_feed(atom.encode(),'fixture')[0].description)
        body={'version':'https://jsonfeed.org/version/1.1','title':'Fixture','items':[
            {'id':'1','url':'https://example.org/b','title':'Experiment','summary':'Teaser','content_text':text}]}
        self.assertIn('Important late engineering detail.',parse_json_feed(json.dumps(body).encode(),'fixture')[0].description)

    def test_datasette_personal_blog_release_is_not_a_newspaper_story(self):
        item=Item('people:simonw','https://simonwillison.net/2026/Dec/2/datasette/','datasette 1.0a46',
                  description='Release: datasette 1.0a46 The big new feature in this alpha is large CSV imports ...')
        self.assertTrue(_editorial_noise(item,set()))
        item=Item('people:simonw','https://example.org/experiments','Measuring agent evaluation with Datasette 1.0',
                  description='I compared two harnesses and measured tool-call failure rates over 64 runs.')
        self.assertFalse(_editorial_noise(item,set()))

    def test_long_model_evidence_retains_late_mechanism_instead_of_prefix_only(self):
        from radar.inference import build_evidence_bundle
        item=Item('fixture','https://example.org/long','Agent experiment',
            description='Background prose. '*160+'\n\nThe cache_key experiment reduced agent tool calls by 37% with limit=64.')
        evidence=build_evidence_bundle([item])['E1']['text']
        self.assertIn('cache_key',evidence)
        self.assertLessEqual(len(evidence),1200)

    def test_atom_xhtml_preserves_paragraphs_and_ignores_scripts(self):
        atom=b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Agent experiment</title><link href="https://example.org/xhtml"/><content type="xhtml"><div xmlns="http://www.w3.org/1999/xhtml"><p>First result.</p><p>Second result.</p><script>untrusted_script()</script></div></content></entry></feed>'
        text=parse_feed(atom,'fixture')[0].description
        self.assertIn('First result.\n\nSecond result.',text)
        self.assertNotIn('untrusted_script',text)
