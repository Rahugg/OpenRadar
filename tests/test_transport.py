import io
import os
import ssl
import unittest
from unittest.mock import patch

from radar.core import MAX_BYTES
from radar.net import fetch_https, public_addresses, resolve, trusted_context

URL = 'https://api.github.com/repos/openai/codex/releases?per_page=20'


class FakeSocket:
    def __init__(self, data):
        self.data, self.sent, self.connected, self.closed = data, b'', None, False

    def connect(self, address): self.connected = address
    def settimeout(self, timeout): pass
    def sendall(self, data): self.sent += data
    def makefile(self, mode): return io.BytesIO(self.data)
    def close(self): self.closed = True
    def shutdown(self, how): self.closed = True
    def do_handshake(self): pass


class FakeTLS:
    check_hostname = True
    verify_mode = ssl.CERT_REQUIRED

    def wrap_socket(self, sock, *, server_hostname, do_handshake_on_connect):
        assert do_handshake_on_connect is False
        self.hostname = server_hostname
        return sock


class TransportTests(unittest.TestCase):
    def test_public_tls_does_not_use_environment_sensitive_default_factory(self):
        paths = ssl.DefaultVerifyPaths(
            cafile='/environment/ca.pem',
            capath='/environment/certs',
            openssl_cafile_env='SSL_CERT_FILE',
            openssl_cafile='/compiled/ca.pem',
            openssl_capath_env='SSL_CERT_DIR',
            openssl_capath='/compiled/certs',
        )
        with (
            patch('ssl.create_default_context', side_effect=AssertionError('environment sensitive factory')),
            patch('ssl.get_default_verify_paths', return_value=paths),
            patch.object(ssl.SSLContext, 'load_verify_locations') as load_ca,
        ):
            context = trusted_context()
        self.assertEqual(context.protocol, ssl.PROTOCOL_TLS_CLIENT)
        self.assertTrue(context.check_hostname)
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertEqual(context.minimum_version, ssl.TLSVersion.TLSv1_2)
        self.assertIsNone(context.keylog_filename)
        load_ca.assert_called_once_with(cafile='/compiled/ca.pem', capath='/compiled/certs')

    def test_checked_numeric_dial_keeps_original_host_and_tls_identity(self):
        sock = FakeSocket(b'HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 2\r\n\r\n[]')
        ctx = FakeTLS()
        calls = []
        def resolver(host):
            calls.append(host)
            return ['8.8.8.8']
        with patch('socket.getaddrinfo', side_effect=AssertionError('unchecked second lookup')):
            r = fetch_https(URL, {}, allowed_urls={URL}, resolver=resolver, dial=lambda family: sock, context=ctx)
        self.assertEqual(r.body, b'[]')
        self.assertEqual(sock.connected, ('8.8.8.8', 443))
        self.assertEqual(calls, ['api.github.com'])
        self.assertEqual(ctx.hostname, 'api.github.com')
        self.assertIn(b'Host: api.github.com', sock.sent)
        self.assertIn(b'Accept-Encoding: identity', sock.sent)
        self.assertTrue(sock.closed)

    def test_dns_rebinding_cannot_change_the_checked_numeric_dial(self):
        sock = FakeSocket(b'HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\n[]')
        ctx = FakeTLS()
        answers = [['8.8.8.8'], ['127.0.0.1']]
        calls = []

        def rebinding_resolver(host):
            calls.append(host)
            return answers[min(len(calls) - 1, len(answers) - 1)]

        with patch('socket.getaddrinfo', side_effect=AssertionError('unchecked second lookup')):
            response = fetch_https(
                URL, {}, allowed_urls={URL}, resolver=rebinding_resolver,
                dial=lambda family: sock, context=ctx,
            )

        self.assertEqual(response.body, b'[]')
        self.assertEqual(calls, ['api.github.com'])
        self.assertEqual(sock.connected, ('8.8.8.8', 443))
        self.assertEqual(ctx.hostname, 'api.github.com')

    def test_public_transport_ignores_ambient_proxy_credentials(self):
        sock = FakeSocket(b'HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\n[]')
        proxy = 'http://proxy-user:proxy-secret@proxy.invalid:8080'
        proxy_env = {
            name: proxy for name in (
                'HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY',
                'http_proxy', 'https_proxy', 'all_proxy',
            )
        }
        proxy_env.update({'NO_PROXY': '', 'no_proxy': ''})
        resolved_hosts = []

        def resolver(host):
            resolved_hosts.append(host)
            return ['8.8.8.8']

        with patch.dict(os.environ, proxy_env, clear=False):
            response = fetch_https(
                URL, {}, allowed_urls={URL}, resolver=resolver,
                dial=lambda _family: sock, context=FakeTLS(),
            )

        self.assertEqual(response.body, b'[]')
        self.assertEqual(resolved_hosts, ['api.github.com'])
        self.assertEqual(sock.connected, ('8.8.8.8', 443))
        self.assertTrue(sock.sent.startswith(
            b'GET /repos/openai/codex/releases?per_page=20 HTTP/1.1\r\n'
        ))
        self.assertIn(b'Host: api.github.com', sock.sent)
        for value in (b'proxy.invalid', b'proxy-user', b'proxy-secret'):
            self.assertNotIn(value, sock.sent)
        header_names = {
            line.split(b':', 1)[0].strip().lower()
            for line in sock.sent.split(b'\r\n')[1:] if b':' in line
        }
        self.assertNotIn(b'proxy-authorization', header_names)

    def test_dns_helper_has_empty_environment_and_hard_timeout(self):
        class Result: stdout = b'["8.8.8.8"]'
        provider_secret = 'synthetic-provider-secret-canary'
        telegram_secret = 'synthetic-telegram-secret-canary'
        with patch.dict(os.environ, {
            'OPENAI_API_KEY': provider_secret,
            'TELEGRAM_BOT_TOKEN': telegram_secret,
        }), patch('radar.net.subprocess.run', return_value=Result()) as run:
            self.assertEqual(resolve('api.github.com'), ['8.8.8.8'])
        run.assert_called_once()
        argv = run.call_args.args[0]
        child_env = run.call_args.kwargs['env']
        self.assertEqual(argv[-1], 'api.github.com')
        self.assertEqual(child_env, {})
        self.assertEqual(run.call_args.kwargs['timeout'], 5)
        argv_text = '\0'.join(map(str, argv))
        env_text = '\0'.join(f'{key}={value}' for key, value in child_env.items())
        for secret in (provider_secret, telegram_secret):
            self.assertNotIn(secret, argv_text)
            self.assertNotIn(secret, env_text)

    def test_header_compression_size_and_header_injection_rejections(self):
        cases = [
            b'HTTP/1.1 200 OK\r\nContent-Length: 2097153\r\n\r\n',
            b'HTTP/1.1 200 OK\r\nContent-Encoding: gzip\r\n\r\nx',
            b'HTTP/1.1 200 OK\r\nX: ' + b'x' * 65536 + b'\r\n\r\n',
            b'HTTP/1.1 200 OK\r\nContent-Length: 1\r\nContent-Length: 2\r\n\r\nx',
            b'HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\n[]',
            b'HTTP/1.1 100 Continue\r\n\r\nHTTP/1.1 200 OK\r\n' + (b'X: ' + b'x' * 2000 + b'\r\n') * 40 + b'Content-Length: 0\r\n\r\n',
            b'HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n0\r\n' + (b'X: ' + b'x' * 2000 + b'\r\n') * 40 + b'\r\n',
        ]
        for data in cases:
            with self.subTest(data=data[:50]), self.assertRaises((ValueError, OSError)):
                fetch_https(URL, {}, allowed_urls={URL}, resolver=lambda h: ['8.8.8.8'], dial=lambda f: FakeSocket(data), context=FakeTLS())
        with self.assertRaises(ValueError):
            fetch_https(URL, {'Authorization': 'synthetic-canary'}, allowed_urls={URL}, resolver=lambda h: ['8.8.8.8'], dial=lambda f: FakeSocket(b''), context=FakeTLS())

    def test_streamed_response_limit_rejects_oversize_without_content_length(self):
        body = b'x' * (MAX_BYTES + 1)
        wire = b'HTTP/1.1 200 OK\r\nConnection: close\r\n\r\n' + body
        sock = FakeSocket(wire)
        with self.assertRaisesRegex(ValueError, '^response size limit$'):
            fetch_https(URL, {}, allowed_urls={URL}, resolver=lambda _host: ['8.8.8.8'],
                        dial=lambda _family: sock, context=FakeTLS())
        self.assertTrue(sock.closed)

    def test_unsupported_content_encodings_fail_before_body_read(self):
        class TrackingStream(io.BytesIO):
            def __init__(self, data):
                super().__init__(data)
                self.body_reads = 0

            def read(self, amount=-1):
                self.body_reads += 1
                return super().read(amount)

        for encoding in ('gzip', 'br', 'deflate', 'identity, gzip'):
            with self.subTest(encoding=encoding):
                stream = TrackingStream(
                    f'HTTP/1.1 200 OK\r\nContent-Encoding: {encoding}\r\nContent-Length: 1\r\n\r\nx'.encode()
                )

                class TrackingSocket(FakeSocket):
                    def makefile(self, mode):
                        return stream

                with self.assertRaisesRegex(ValueError, '^compressed response unsupported$'):
                    fetch_https(URL, {}, allowed_urls={URL}, resolver=lambda _host: ['8.8.8.8'],
                                dial=lambda _family: TrackingSocket(b''), context=FakeTLS())
                self.assertEqual(stream.body_reads, 0)

    def test_disallowed_headers_are_rejected_before_dns_or_socket(self):
        for headers in (
            {'Authorization': 'synthetic-canary'},
            {'Cookie': 'session=SYNTHETIC_COOKIE_CANARY'},
            {'Proxy-Authorization': 'Basic SYNTHETIC_PROXY_CANARY'},
            {'Host': 'attacker.example'},
            {'If-None-Match': 'ok\r\nAuthorization: synthetic-canary'},
        ):
            with self.subTest(headers=headers), self.assertRaises(ValueError):
                fetch_https(
                    URL, headers, allowed_urls={URL},
                    resolver=lambda _host: self.fail('unsafe header reached DNS'),
                    dial=lambda _family: self.fail('unsafe header reached socket'),
                    context=FakeTLS(),
                )

    def test_unsafe_endpoint_forms_are_rejected_before_dns_or_socket(self):
        unsafe_urls = (
            'http://api.github.com/repos/openai/codex/releases?per_page=20',
            'https://user:secret@api.github.com/repos/openai/codex/releases?per_page=20',
            'https://api.github.com:444/repos/openai/codex/releases?per_page=20',
            'https://api.github.com/repos/openai/codex/releases?per_page=20#fragment',
        )
        for url in unsafe_urls:
            with self.subTest(url=url), self.assertRaises(ValueError):
                fetch_https(
                    url, {}, allowed_urls={url},
                    resolver=lambda _host: self.fail('unsafe endpoint reached DNS'),
                    dial=lambda _family: self.fail('unsafe endpoint reached socket'),
                    context=FakeTLS(),
                )
        changed_path = 'https://api.github.com/repos/openai/other/releases?per_page=20'
        with self.assertRaises(ValueError):
            fetch_https(
                changed_path, {}, allowed_urls={URL},
                resolver=lambda _host: self.fail('changed endpoint reached DNS'),
                dial=lambda _family: self.fail('changed endpoint reached socket'),
                context=FakeTLS(),
            )

    def test_unverified_tls_context_is_rejected_before_dns_or_socket(self):
        for check_hostname, verify_mode in (
            (False, ssl.CERT_REQUIRED),
            (True, ssl.CERT_NONE),
        ):
            context = FakeTLS()
            context.check_hostname = check_hostname
            context.verify_mode = verify_mode
            with self.subTest(check_hostname=check_hostname, verify_mode=verify_mode), self.assertRaises(ValueError):
                fetch_https(
                    URL, {}, allowed_urls={URL},
                    resolver=lambda _host: self.fail('unsafe TLS reached DNS'),
                    dial=lambda _family: self.fail('unsafe TLS reached socket'),
                    context=context,
                )

    def test_private_and_transition_ipv6_answers_are_rejected(self):
        for address in (
            '::', '::1', 'fc00::1', 'fe80::1', 'ff02::1',
            '::ffff:127.0.0.1', '2002:7f00:1::',
            '64:ff9b::a00:1', '64:ff9b::8.8.8.8',
            '2001:0000:4136:e378:8000:63bf:3fff:fdd2',
            '2001:4860:4860::8888%en0',
        ):
            with self.subTest(address=address), self.assertRaises(ValueError):
                public_addresses([address])
        self.assertEqual(public_addresses(['2001:4860:4860::8888']), ['2001:4860:4860::8888'])

    def test_deprecated_ipv4_transition_relay_answers_never_dial(self):
        # Python currently marks 192.88.99.1 as globally reachable even though
        # the IPv4 6to4 relay anycast block is deprecated and not an ordinary
        # public origin destination.
        for address in ('192.88.99.1', '192.88.99.254'):
            with self.subTest(address=address), self.assertRaisesRegex(ValueError, '^nonpublic DNS answer$'):
                fetch_https(URL, {}, allowed_urls={URL}, resolver=lambda _host: [address],
                            dial=lambda _family: self.fail('deprecated transition relay reached socket'),
                            context=FakeTLS())

    def test_nonroutable_orchidv2_answers_never_dial(self):
        # Python currently classifies 2001:20::/28 as global, but ORCHIDv2
        # identifiers are not routable at the IP layer.
        with self.assertRaisesRegex(ValueError, '^nonpublic DNS answer$'):
            fetch_https(
                URL, {}, allowed_urls={URL}, resolver=lambda _host: ['2001:20::1'],
                dial=lambda _family: self.fail('nonroutable ORCHIDv2 reached socket'),
                context=FakeTLS(),
            )

    def test_dns_private_or_mixed_answers_never_dial(self):
        for values in (['127.0.0.1'], ['8.8.8.8', '::1']):
            with self.assertRaises(ValueError):
                fetch_https(URL, {}, allowed_urls={URL}, resolver=lambda h: values, dial=lambda f: self.fail('private dial'), context=FakeTLS())

    def test_empty_oversized_and_malformed_dns_answers_never_dial(self):
        for values in ([], ['8.8.8.8'] * 65, ['not-an-ip-address']):
            with self.subTest(values=values[:2]), self.assertRaises(ValueError):
                fetch_https(
                    URL, {}, allowed_urls={URL}, resolver=lambda _host: values,
                    dial=lambda _family: self.fail('invalid DNS answers reached socket'),
                    context=FakeTLS(),
                )
