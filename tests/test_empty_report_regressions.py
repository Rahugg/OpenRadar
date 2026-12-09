from publication_fixture import bsky_body
"""Regressions from the bounded Dec2 live diagnostic; all tests offline."""
import errno
import io
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from radar.app import Application
from radar.delivery import _brief
from radar.net import fetch_https
from radar.inference import _call_provider
from radar.collect import Response
from test_transport import FakeSocket, FakeTLS, URL


class ClosedBodySocket(FakeSocket):
    """Model HTTPConnection closing a socket once its response file finishes."""
    def settimeout(self, timeout):
        if self.closed:
            raise OSError(errno.EBADF, 'Bad file descriptor')


class EmptyReportRegressions(unittest.TestCase):
    def test_completed_connection_close_body_never_touches_closed_socket(self):
        # HTTPConnection.getresponse closes the connection for Connection:close;
        # the response file remains readable, as on real SSLSocket.makefile().
        sock = ClosedBodySocket(b'HTTP/1.1 200 OK\r\nConnection: close\r\nContent-Type: application/json\r\nContent-Length: 5\r\n\r\n[1,2]')
        # Closing the connection keeps the file alive until read finishes.
        sock.close = lambda: None
        stream = io.BytesIO(sock.data)
        original_read = stream.read
        class ResponseFile:
            def readline(self, *a): return stream.readline(*a)
            def read(self, *a): return original_read(*a)
            def close(self): sock.closed = True; stream.close()
        sock.makefile = lambda mode: ResponseFile()
        response = fetch_https(URL, {}, allowed_urls={URL}, resolver=lambda _: ['8.8.8.8'], dial=lambda _: sock, context=FakeTLS())
        self.assertEqual(response.body, b'[1,2]')

    def test_empty_local_report_explains_skipped_model_and_source_error(self):
        with tempfile.TemporaryDirectory() as tmp, Application(Path(tmp), transport=lambda *a: (_ for _ in ()).throw(OSError(errno.EBADF, 'Bad file descriptor'))) as app:
            app.configure_ai('ai-engineering', mode='local', model='qwen3.5:4b', activate=True)
            plan = app.plans['hn']
            receipt = {'hn': {
                'source': 'hn', 'fingerprint': plan['fingerprint'],
                'endpoint': plan['endpoint'], 'adapter': plan['adapter_id'],
                'substantive_dated_items': 1, 'access_basis': 'public_allowed',
                'scope': 'Synthetic report-path receipt for this exact plan.',
                'reviewed_on': '2026-12-05',
                'identity_evidence': ['https://identity.example/fixture'],
                'policy_evidence': ['https://policy.example/fixture'],
                'sample': {'url': 'https://item.example/story',
                           'published_at': '2026-12-05T00:00:00+00:00',
                           'title': 'Synthetic fixture item', 'provided_text_characters': 100},
            }}
            # This report-path fixture explicitly supplies a synthetic exact
            # receipt with the reviewed catalog fields; the repository manifest
            # intentionally does not qualify HN.
            with patch('radar.app.load_publication_qualifications', return_value=receipt):
                app.select_channels('ai-engineering')
                app.approve('hn')
                with patch('radar.inference._call_provider', side_effect=AssertionError('no evidence must not invoke model')):
                    result = app.run('ai-engineering', ['hn'])
            message = _brief(result['report'])
            self.assertIn('qwen3.5:4b', message)
            self.assertIn('no eligible items', message.lower())
            self.assertIn('hn', message)
            self.assertIn('connection_failure', message)
            self.assertIn('Next eligible', message)
            self.assertNotIn('Full source-level coverage remains', message)

    def test_codex_request_bounds_payload_and_changed_binding_requires_review(self):
        # An old reviewed endpoint cannot silently retain approval after update.
        with tempfile.TemporaryDirectory() as tmp, Application(Path(tmp)) as app:
            codex = app.plans['github-codex']
            self.assertLessEqual(int(codex['endpoint'].split('per_page=')[1]), 5)
            self.assertEqual(codex['access'], 'public_allowed')
            self.assertTrue(codex['wired'])
            app.con.execute('INSERT INTO channel_approvals VALUES (?,?,?,?)', ('ai-engineering','github-codex','old-fingerprint',URL))
            app.con.commit()
            app.select_channels('ai-engineering')
            self.assertNotIn('github-codex',app.approved())

    def test_oversized_payload_reports_size_failure_without_retry(self):
        calls = []
        def wire(url, headers):
            calls.append(url)
            return Response(200, {'content-type':'application/json'}, b'x' * (2097152 + 1))
        with tempfile.TemporaryDirectory() as tmp, Application(Path(tmp), transport=wire) as app:
            author = next(ident for ident, plan in app.plans.items()
                          if plan['adapter_id'] == 'bsky_author_feed')
            app.approve(author)
            result = app.run('ai-engineering')
            self.assertEqual(result['attempts'],1)
            self.assertEqual(len(calls),1)
            self.assertIn('response_size_limit', _brief(result['report']))

    def test_local_summary_disables_thinking_and_allows_bounded_cold_start(self):
        def wire(url, **kwargs):
            self.assertEqual(url, 'http://127.0.0.1:11435/api/generate')
            payload = kwargs['payload']
            # Thinking-enabled Qwen spends the entire output cap on reasoning.
            self.assertIs(payload.get('think'), False)
            self.assertEqual(payload['options']['num_predict'],900)
            self.assertEqual(kwargs['timeout'],60.0)
            return 200, {'response':'{"executive_summary":"Synthetic summary","claims":[]}'}
        with patch('radar.inference._http_json',side_effect=wire):
            raw = _call_provider('local','qwen3.5:4b','Synthetic evidence only')
        self.assertIn('Synthetic summary',raw)

    def test_collected_items_reach_local_summary_and_persist_with_correct_label(self):
        now = datetime(2026,12,2,6,30,tzinfo=timezone.utc).timestamp()
        def payload(author):
            return json.dumps([{'id':'1001','type':'PullRequestEvent','public':True,
                'actor':{'login':author},'repo':{'name':'fixture/project'},
                'created_at':'2026-12-02T06:00:00Z',
                'payload':{'action':'opened','number':8,'pull_request':{
                    'title':'Agent harness local cache evaluation',
                    'body':'The evaluation measures how a local cache reduces repeated tool calls.',
                }}}]).encode()
        def local(url, method='GET', data=None, headers=None):
            if url.endswith('/tags'):
                return 200, {'models':[{'name':'qwen3.5:4b','digest':'sha256:synthetic','size':3500000000}]}
            if url.endswith('/show'):
                return 200, {'details':{'family':'qwen3.5'}}
            self.assertTrue(url.endswith('/generate'))
            return 200, {'response':json.dumps({'executive_summary':'An evaluation describes local caching.',
                'claims':[{'evidence_id':'E1','kind':'claim',
                           'quote':'The evaluation measures how a local cache reduces repeated tool calls.',
                           'text':'The PR describes a local cache evaluation.'}]})}
        author = None
        login = None
        with tempfile.TemporaryDirectory() as tmp, Application(Path(tmp),now=lambda:now,
                transport=lambda *a:Response(200,{'content-type':'application/json'},bsky_body('Agent harness local cache evaluation. The evaluation measures how a local cache reduces repeated tool calls.',datetime.fromtimestamp(now,timezone.utc).isoformat()))) as app:
            author = next(ident for ident, plan in app.plans.items()
                          if plan['adapter_id'] == 'bsky_author_feed')
            login = 'thorstenball.com'
            app.approve(author)
            app.configure_ai('ai-engineering',mode='local',model='qwen3.5:4b',activate=True)
            result = app.run('ai-engineering',owned_no_cloud=True,ai_transport=local)
            self.assertEqual(result['context']['AI_mode'],'local')
            self.assertEqual(len(result['items']),1)
            brief = _brief(result['report'])
            self.assertIn('The PR describes a local cache evaluation.',brief)
            self.assertNotIn('no independent verification or AI summary',brief)
            self.assertEqual(app.con.execute('SELECT count(*) FROM reports').fetchone()[0],1)
