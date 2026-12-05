"""HTTP status diagnostics must survive deferral without exposing remote text."""
import tempfile
import unittest
from pathlib import Path

from radar.collect import Collector, Response


class CollectionDiagnosticsTests(unittest.TestCase):
    def test_http_failures_are_distinct_persisted_and_never_retried(self):
        cases = [
            (401, 'restricted', 'authentication_required'),
            (403, 'restricted', 'access_denied'),
            (451, 'restricted', 'legal_restriction'),
            (404, 'stale', 'endpoint_not_found'),
            (410, 'stale', 'endpoint_gone'),
            (429, 'rate_limited', 'http_rate_limited'),
            (500, 'failed', 'http_server_failure'),
            (503, 'failed', 'http_server_failure'),
            (302, 'failed', 'http_redirect_rejected'),
            (418, 'failed', 'http_status_rejected'),
        ]
        for status, state, code in cases:
            with self.subTest(status=status), tempfile.TemporaryDirectory() as tmp:
                calls = []

                def wire(url, headers):
                    calls.append(url)
                    return Response(status, {}, b'SYNTHETIC_REMOTE_TEXT_MUST_NOT_LEAK')

                db = Path(tmp) / 'radar.sqlite3'
                with Collector(db, transport=wire, now=lambda: 100000, jitter=lambda: 0) as reader:
                    reader.approve('github-codex')
                    result = reader.fetch('github-codex')
                    self.assertEqual((result.state, result.error_code), (state, code))
                    self.assertEqual(reader.con.execute('SELECT error_code FROM source_health').fetchone()[0], code)
                with Collector(db, transport=lambda *a: self.fail('restart must not retry'), now=lambda: 100001) as reader:
                    result = reader.fetch('github-codex')
                    if state in ('restricted', 'stale'):
                        self.assertEqual((result.state, result.error_code), (state, code))
                self.assertEqual(len(calls), 1)
