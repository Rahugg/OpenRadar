import json
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from radar.collect import Collector, Response
from radar.net import public_addresses, validate_endpoint


class CollectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.now = [100000.0]
        self.calls = []
        self.responses = []
        self.times = []
        self.deny = patch.object(socket.socket, 'connect', side_effect=AssertionError('live network forbidden'))
        self.deny.start(); self.addCleanup(self.deny.stop)

    def wire(self, url, headers):
        self.calls.append((url, headers))
        self.times.append(self.now[0])
        value = self.responses.pop(0)
        if isinstance(value, Exception):
            raise value
        return value

    def collector(self):
        return Collector(Path(self.tmp.name) / 'radar.sqlite3', transport=self.wire, now=lambda: self.now[0], sleep=lambda s: self.now.__setitem__(0, self.now[0] + s), jitter=lambda: 0)

    def test_unapproved_source_never_dispatches(self):
        with self.collector() as c:
            result = c.fetch('github-codex')
        self.assertEqual(result.state, 'disabled')
        self.assertEqual(self.calls, [])

    def test_ttl_and_304_share_durable_cache_without_extra_request(self):
        self.responses = [Response(200, {'content-type': 'application/json', 'etag': '"one"'}, b'[]'), Response(304, {}, b'')]
        with self.collector() as c:
            c.approve('github-codex')
            self.assertEqual(c.fetch('github-codex').state, 'fetched')
        with self.collector() as c:
            self.assertEqual(c.fetch('github-codex').state, 'cached')
            self.now[0] += 21601
            self.assertEqual(c.fetch('github-codex').state, 'unchanged')
            self.assertEqual(c.attempts, 1)
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(self.calls[1][1]['If-None-Match'], '"one"')

    def test_retry_after_cooldown_survives_collector_restart(self):
        self.responses = [
            Response(429, {'retry-after': '36000'}, b''),
            Response(200, {'content-type': 'application/json'}, b'[]'),
        ]
        with self.collector() as c:
            c.approve('github-codex')
            self.assertEqual(c.fetch('github-codex').state, 'rate_limited')
            deadline = c.con.execute(
                'SELECT until FROM cooldowns WHERE service=?', ('github',)
            ).fetchone()[0]
            self.assertEqual(deadline, 136000)

        self.now[0] = 121601
        with self.collector() as c:
            result = c.fetch('github-codex')
            self.assertEqual(result.state, 'cooldown')
            self.assertEqual(result.next_at, deadline)
            self.assertEqual(c.attempts, 0)
        self.assertEqual(len(self.calls), 1)

        self.now[0] = deadline
        with self.collector() as c:
            self.assertEqual(c.fetch('github-codex').state, 'fetched')
        self.assertEqual(len(self.calls), 2)

    def test_no_store_keeps_schedule_but_no_raw_body(self):
        self.responses = [Response(200, {'content-type': 'application/json', 'cache-control': 'no-store'}, b'[]')]
        with self.collector() as c:
            c.approve('github-codex'); c.fetch('github-codex')
            self.assertIsNone(c.con.execute('select body from fetch_cache').fetchone()[0])
            self.assertEqual(c.fetch('github-codex').state, 'deferred_ttl')
        self.assertEqual(len(self.calls), 1)

    def test_no_cache_does_not_reuse_unvalidated_response(self):
        self.responses = [Response(200, {'content-type': 'application/json', 'cache-control': 'no-cache'}, b'[]')]
        with self.collector() as c:
            c.approve('github-codex'); c.fetch('github-codex')
            self.assertEqual(c.fetch('github-codex').state, 'deferred_ttl')

    def test_hn_denial_stops_all_detail_requests_and_survives_restart(self):
        self.responses = [Response(200, {'content-type': 'application/json'}, b'[1,2]'), Response(403, {}, b'')]
        with self.collector() as c:
            c.approve('hn')
            items, coverage = c.collect('hn')
            self.assertEqual(c.attempts, 2)
            self.assertEqual(coverage['state'], 'restricted')
        with self.collector() as c:
            self.assertEqual(c.fetch('hn', detail_id=2).state, 'restricted')
            self.assertEqual(c.attempts, 0)

    def test_unsupported_robots_timing_fails_closed(self):
        self.responses = [Response(200, {'content-type': 'text/plain'}, b'User-agent: *\nCrawl-delay: 3600\nDisallow: /private/\n')]
        with self.collector() as c:
            c.approve('simon')
            items, coverage = c.collect('simon')
            self.assertEqual(coverage['state'], 'restricted')
            self.assertEqual(c.attempts, 1)

    def test_denial_and_rate_limits_never_retry(self):
        for status, expected in ((403, 'rate_limited'), (429, 'rate_limited')):
            with self.subTest(status=status), self.collector() as c:
                c.approve('github-codex')
                self.responses = [Response(status, {'retry-after': '0'}, b'')]
                self.assertEqual(c.fetch('github-codex').state, expected)
                self.assertIn(c.fetch('github-codex').state, ('restricted', 'cooldown'))
                self.assertEqual(c.attempts, 1)
                self.now[0] += 7200

    def test_redirect_compression_and_bad_mime_rejected(self):
        for response in (Response(302, {'location': 'https://127.0.0.1'}, b''), Response(200, {'content-type': 'application/json', 'content-encoding': 'gzip'}, b'bomb'), Response(200, {'content-type': 'text/html'}, b'<html/>')):
            with self.subTest(status=response.status), self.collector() as c:
                c.approve('github-codex'); self.responses = [response]
                self.assertEqual(c.fetch('github-codex').state, 'failed')
                self.assertEqual(c.attempts, 1)
                self.now[0] += 21601

    def test_missing_mime_response_is_rejected_before_cache_persistence(self):
        body = b'{"synthetic":"untyped response"}'
        self.responses = [Response(200, {'etag':'"untyped"'}, body)]
        with self.collector() as c:
            c.approve('github-codex')
            result = c.fetch('github-codex')
            self.assertEqual(result.state, 'failed')
            self.assertEqual(result.error_code, 'unexpected_content_type')
            self.assertEqual(c.con.execute('SELECT count(*) FROM fetch_cache').fetchone()[0], 0)
            self.assertEqual(c.con.execute('SELECT count(*) FROM channel_cache_urls').fetchone()[0], 0)
            self.assertNotIn(body.decode(), '\n'.join(c.con.iterdump()))

    def test_redirect_locations_never_dispatch_a_second_request(self):
        targets = (
            'https://attacker.invalid/steal',
            'http://127.0.0.1/admin',
            'file:///etc/passwd',
            'https://user:secret@api.github.com/private',
        )
        for target in targets:
            with self.subTest(target=target), self.collector() as c:
                self.calls.clear()
                self.responses = [Response(302, {'location': target}, b'')]
                c.approve('github-codex')
                result = c.fetch('github-codex')
                self.assertEqual(result.state, 'failed')
                self.assertEqual(result.error_code, 'http_redirect_rejected')
                self.assertEqual(c.attempts, 1)
                self.assertEqual(len(self.calls), 1)
                self.assertNotIn(target, [url for url, _ in self.calls])
                self.assertEqual(c.con.execute('select count(*) from fetch_cache').fetchone()[0], 0)
                self.assertNotIn('secret', repr(result))
                self.now[0] += 21601

    def test_redirect_to_other_approved_endpoint_is_not_followed(self):
        with self.collector() as c:
            c.approve('github-codex')
            c.approve('simon')
            source_url = c.plans['github-codex']['endpoint']
            separately_approved_target = c.plans['simon']['endpoint']
            self.assertIn('github-codex', c.approved())
            self.assertIn('simon', c.approved())
            self.responses = [Response(302, {'location':separately_approved_target}, b'')]

            result = c.fetch('github-codex')

            self.assertEqual(result.state, 'failed')
            self.assertEqual(result.error_code, 'http_redirect_rejected')
            self.assertEqual([url for url, _ in self.calls], [source_url])
            self.assertNotIn(separately_approved_target, [url for url, _ in self.calls])
            self.assertEqual(c.con.execute('SELECT count(*) FROM fetch_cache').fetchone()[0], 0)

    def test_failures_trip_persistent_circuit(self):
        for i in range(3):
            with self.collector() as c:
                c.approve('github-codex'); self.responses = [TimeoutError()]
                self.assertEqual(c.fetch('github-codex').state, 'failed')
                if i < 2: self.now[0] += 21601
        with self.collector() as c:
            self.assertEqual(c.fetch('github-codex').state, 'cooldown')
            self.assertEqual(c.attempts, 0)

    def test_reject_arbitrary_destinations_and_private_dns(self):
        for url in ('https://example.org/feed', 'http://api.github.com/', 'https://api.github.com.evil.org/', 'https://api.github.com:444/repos/openai/codex/releases'):
            with self.assertRaises(ValueError): validate_endpoint(url)
        for ips in (['127.0.0.1'], ['8.8.8.8', '10.0.0.1'], ['::ffff:127.0.0.1'], ['169.254.169.254']):
            with self.assertRaises(ValueError): public_addresses(ips)
        self.assertEqual(public_addresses(['8.8.8.8']), ['8.8.8.8'])

    def test_quota_reset_survives_restart(self):
        self.responses = [Response(200, {'content-type': 'application/json', 'x-ratelimit-remaining': '0', 'x-ratelimit-reset': '200000'}, b'[]')]
        with self.collector() as c:
            c.approve('github-codex'); c.fetch('github-codex')
        self.now[0] += 21601
        with self.collector() as c:
            self.assertEqual(c.fetch('github-codex').state, 'cooldown')
            self.assertEqual(c.attempts, 0)

    def test_nonfinite_quota_reset_defaults_to_one_hour(self):
        self.responses = [Response(200, {'content-type': 'application/json', 'x-ratelimit-remaining': '0', 'x-ratelimit-reset': 'nan'}, b'[]')]
        with self.collector() as c:
            c.approve('github-codex'); c.fetch('github-codex')
            self.assertEqual(c.con.execute('select until from cooldowns').fetchone()[0], self.now[0] + 3600)

    def test_hn_detail_requires_selection_from_an_authorized_list(self):
        self.responses = [Response(200, {'content-type': 'application/json'}, b'[1,2,3]'),
                          Response(200, {'content-type': 'application/json'}, b'null'),
                          Response(200, {'content-type': 'application/json'}, b'null')]
        with self.collector() as c:
            c.approve('hn')
            with self.assertRaises(ValueError):
                c.fetch('hn', detail_id=1)
            c.collect('hn')
            for ident in (1, 3):
                with self.assertRaises(ValueError):
                    c.fetch('hn', detail_id=ident)
            self.assertEqual(len(self.calls), 3)

    def test_hn_fanout_is_bounded_paced_and_cached(self):
        h = {'content-type': 'application/json'}
        self.responses = [Response(200,h,b'[1,2,3,4]')] + [Response(200,h,json.dumps({'id':n,'type':'story','title':'Agent','url':f'https://example.org/{n}','time':100000}).encode()) for n in (1,2)]
        with self.collector() as c:
            c.approve('hn'); items, status = c.collect('hn')
            self.assertEqual(len(items), 2)
            self.assertEqual(c.attempts, 3)
            self.assertTrue(all(b-a>=5 for a,b in zip(self.times,self.times[1:])))
            c.collect('hn')
            self.assertEqual(c.attempts, 3)
            self.assertEqual(c.cache_hits, 3)

    def test_failures_keep_only_safe_codes_not_exception_secrets(self):
        self.responses = [OSError('SYNTHETIC_CREDENTIAL_CANARY')]
        with self.collector() as c:
            c.approve('github-codex')
            items, coverage = c.collect('github-codex')
            self.assertEqual(coverage['error_code'], 'connection_failure')
            stored = repr(c.con.execute('select * from source_health').fetchall())
            self.assertNotIn('SYNTHETIC_CREDENTIAL_CANARY', stored + repr(coverage))
            _, repeated = c.collect('github-codex')
            self.assertEqual(repeated['state'], 'deferred_ttl')
            self.assertEqual(repeated['error_code'], 'connection_failure')

    def test_cancellation_keeps_attempt_charge(self):
        def cancel(url, headers): raise KeyboardInterrupt()
        with self.collector() as c:
            c.approve('github-codex'); c.transport = cancel
            with self.assertRaises(KeyboardInterrupt): c.fetch('github-codex')
        with self.collector() as c:
            self.assertEqual(c.con.execute('select count(*) from attempts').fetchone()[0], 1)
