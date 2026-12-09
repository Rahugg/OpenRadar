"""Restricted public HTTPS transport. No arbitrary URLs, proxies or credentials."""

import http.client
import ipaddress
import json
import socket
import ssl
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from urllib.parse import urlsplit

from radar.core import MAX_BYTES, canonical_url

_NAT64_WELL_KNOWN = ipaddress.ip_network('64:ff9b::/96')
_IPV4_TRANSITION_RELAY = ipaddress.ip_network('192.88.99.0/24')
_ORCHIDV2 = ipaddress.ip_network('2001:20::/28')


@dataclass(frozen=True)
class Response:
    status: int
    headers: dict
    body: bytes


class TransportFailure(OSError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def validate_endpoint(url, allowed_urls=()):
    if url not in allowed_urls or canonical_url(url) != url:
        raise ValueError('endpoint outside exact reviewed request set')
    return urlsplit(url)


def public_addresses(addresses):
    if not isinstance(addresses, list) or not 1 <= len(addresses) <= 64:
        raise ValueError('invalid DNS answer set')
    for value in addresses:
        ip = ipaddress.ip_address(value)
        transition_relay = isinstance(ip, ipaddress.IPv4Address) and ip in _IPV4_TRANSITION_RELAY
        if (not ip.is_global or ip.is_multicast or transition_relay
                or (isinstance(ip, ipaddress.IPv6Address) and
                    (ip.scope_id is not None or ip.ipv4_mapped or ip.sixtofour or ip.teredo
                     or ip in _NAT64_WELL_KNOWN or ip in _ORCHIDV2))):
            raise ValueError('nonpublic DNS answer')
    return addresses


def resolve(host):
    # Static trusted helper, isolated stdlib interpreter and empty environment.
    # timeout kills/reaps it; socket timeouts alone cannot bound getaddrinfo.
    script = 'import socket,json,sys; a=socket.getaddrinfo(sys.argv[1],443,type=socket.SOCK_STREAM); print(json.dumps(list(dict.fromkeys(x[4][0] for x in a)) if len(a)<=64 else []))'
    try:
        result = subprocess.run([sys.executable, '-I', '-c', script, host], env={}, stdin=subprocess.DEVNULL, capture_output=True, timeout=5, check=True)
        if len(result.stdout) > 16384:
            raise ValueError('oversized DNS response')
        return public_addresses(json.loads(result.stdout))
    except subprocess.TimeoutExpired as exc:
        raise TransportFailure('dns_timeout') from exc
    except (subprocess.SubprocessError, UnicodeError, json.JSONDecodeError) as exc:
        raise TransportFailure('dns_failure') from exc


class HeaderReader:
    def __init__(self, stream):
        self.stream, self.remaining, self.raw_remaining = stream, 65536, MAX_BYTES + 65536

    def consume(self, data):
        self.raw_remaining -= len(data)
        if self.raw_remaining < 0:
            raise ValueError('raw response limit')
        return data

    def readline(self, limit=-1):
        data = self.stream.readline(min(self.remaining + 1, limit) if limit >= 0 else self.remaining + 1)
        self.remaining -= len(data)
        if self.remaining < 0:
            raise ValueError('response header limit')
        return self.consume(data)

    def read(self, amount=-1):
        amount = min(amount, self.raw_remaining + 1) if amount >= 0 else self.raw_remaining + 1
        return self.consume(self.stream.read(amount))

    def readinto(self, buffer):
        data = self.read(len(buffer))
        buffer[:len(data)] = data
        return len(data)

    def __getattr__(self, name):
        return getattr(self.stream, name)


class BoundedResponse(http.client.HTTPResponse):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fp = HeaderReader(self.fp)


def trusted_context():
    # Do not use environment-sensitive default loading/key logging. Trust only
    # OpenSSL's compiled system CA locations, never SSL_CERT_FILE/SSLKEYLOGFILE.
    paths = ssl.get_default_verify_paths()
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.verify_mode = ssl.CERT_REQUIRED
    context.check_hostname = True
    context.load_verify_locations(cafile=paths.openssl_cafile, capath=paths.openssl_capath)
    return context


def fetch_https(url, headers, *, allowed_urls=(), resolver=resolve, dial=None, context=None):
    u = validate_endpoint(url, allowed_urls)
    # Reject disallowed headers before DNS or socket work. Even rejected
    # credentials must not cause an outbound connection attempt.
    safe_headers = {'Host': u.hostname, 'User-Agent': 'Radar/0.1 personal-reader', 'Accept-Encoding': 'identity', 'Connection': 'close'}
    for key, value in headers.items():
        if key not in ('If-None-Match', 'If-Modified-Since', 'Accept') or not isinstance(value, str) or len(value) > 1024 or '\r' in value or '\n' in value:
            raise ValueError('unsafe public header')
        safe_headers[key] = value
    ctx = context if context is not None else trusted_context()
    if not ctx.check_hostname or ctx.verify_mode != ssl.CERT_REQUIRED:
        raise ValueError('TLS verification required')
    start = time.monotonic()
    addresses = public_addresses(resolver(u.hostname))
    address = ipaddress.ip_address(addresses[0])
    family = socket.AF_INET6 if address.version == 6 else socket.AF_INET
    sock = socket.socket(family, socket.SOCK_STREAM) if dial is None else dial(family)
    conn = None

    def abort():
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    timer = threading.Timer(max(0.001, 30 - (time.monotonic() - start)), abort)
    timer.daemon = True
    timer.start()
    try:
        sock.settimeout(min(5, max(0.001, 30 - (time.monotonic() - start))))
        sockaddr = (str(address), 443, 0, 0) if address.version == 6 else (str(address), 443)
        sock.connect(sockaddr)  # numeric, checked address; no second hostname lookup
        sock = ctx.wrap_socket(sock, server_hostname=u.hostname, do_handshake_on_connect=False)
        sock.settimeout(min(5, max(0.001, 30 - (time.monotonic() - start))))
        sock.do_handshake()
        sock.settimeout(min(15, max(0.001, 30 - (time.monotonic() - start))))
        conn = http.client.HTTPConnection(u.hostname, 443, timeout=15)
        conn.response_class = BoundedResponse
        conn.sock = sock
        conn.request('GET', u.path + ('?' + u.query if u.query else ''), headers=safe_headers)
        response = conn.getresponse()
        pairs = response.getheaders()
        result_headers = {}
        for key, value in pairs:
            key = key.lower()
            if key in result_headers:
                if key in ('content-length', 'content-type', 'content-encoding'):
                    raise ValueError('ambiguous response headers')
                result_headers[key] += ', ' + value
            else:
                result_headers[key] = value
        if result_headers.get('content-encoding', 'identity').lower() not in ('identity', ''):
            raise ValueError('compressed response unsupported')
        length = result_headers.get('content-length')
        if length is not None and (not length.isascii() or not length.isdigit() or int(length) > MAX_BYTES):
            raise ValueError('response size limit')
        chunks, total = [], 0
        while True:
            remaining = 30 - (time.monotonic() - start)
            if remaining <= 0:
                raise TimeoutError('request deadline')
            sock.settimeout(min(15, remaining))
            chunk = response.read(min(65536, MAX_BYTES + 1 - total))
            total += len(chunk)
            if total > MAX_BYTES:
                raise ValueError('response size limit')
            if not chunk:
                break
            chunks.append(chunk)
            # HTTPResponse closes its file when Content-Length is exhausted.
            # With Connection: close that can also close the underlying socket;
            # do not set another timeout/read after a completed response.
            if response.isclosed():
                break
        if time.monotonic() - start >= 30:
            raise TimeoutError('request deadline')
        if length is not None and response.status not in (204, 304) and total != int(length):
            raise ValueError('truncated response')
        return Response(response.status, result_headers, b''.join(chunks))
    finally:
        timer.cancel()
        if conn is not None:
            conn.close()
        sock.close()
