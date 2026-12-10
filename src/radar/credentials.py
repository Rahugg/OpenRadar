"""Least-privilege credential handling with macOS Keychain, session, env, or 0600 file."""

import getpass
import os
import re
import stat
import sys
from pathlib import Path

PROVIDERS = ('openai', 'anthropic', 'gemini', 'openrouter', 'telegram')
SERVICE_PREFIX = 'radar.ai-cli'
ENV_VARS = {
    'openai': 'OPENAI_API_KEY',
    'anthropic': 'ANTHROPIC_API_KEY',
    'gemini': 'GEMINI_API_KEY',
    'openrouter': 'OPENROUTER_API_KEY',
    'telegram': 'TELEGRAM_BOT_TOKEN',
}
_SECRET_RE = re.compile(
    r'(?:sk-[A-Za-z0-9_-]{8,}|AIza[0-9A-Za-z_-]{16,}|(?:bot)?[0-9]{5,}:[A-Za-z0-9_-]{10,}|Bearer\s+[A-Za-z0-9._-]{8,})'
)


def sanitize_text(text, secrets=()):
    """Redact known secrets and common API/bot token shapes from text."""
    out = str(text)
    for secret in secrets:
        if secret and len(secret) >= 4:
            out = out.replace(secret, '[REDACTED]')
    return _SECRET_RE.sub('[REDACTED]', out)


def _macos_keyring():
    if sys.platform != 'darwin':
        return None
    try:
        from keyring.backends.macOS import Keyring as MacOSKeyring
    except ImportError:
        return None
    backend = MacOSKeyring()
    # Neutralize ambient KEYCHAIN_PATH override so only the default user keychain is used.
    backend.keychain = None
    return backend


def keyring_available():
    return _macos_keyring() is not None


def _service_name(provider):
    if provider not in PROVIDERS:
        raise ValueError('unsupported credential provider')
    return f'{SERVICE_PREFIX}.{provider}'


def validate_secret(value):
    """Reject malformed credential text before persistence or HTTP header use."""
    if not isinstance(value, str) or not value or len(value) > 8192:
        raise ValueError('credential value is empty, invalid, or too large')
    if any(ord(char) < 0x20 or ord(char) == 0x7f for char in value):
        raise ValueError('credential value contains control characters')
    value = value.strip()
    if not value:
        raise ValueError('credential value is empty, invalid, or too large')
    return value


def read_secret_file(path):
    """Read a single secret from a user-selected 0600 regular file without following symlinks."""
    p = Path(path)
    flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0)
    fd = os.open(p, flags)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise ValueError('secret file must be a regular file')
        if st.st_mode & 0o077:
            raise ValueError('secret file permissions must be 0600 or stricter')
        if hasattr(os, 'getuid') and st.st_uid != os.getuid():
            raise ValueError('secret file must be owned by current user')
        # Read one byte beyond the supported limit so an oversized file cannot
        # be silently truncated into an apparently valid credential.
        if st.st_size > 8192:
            raise ValueError('secret file size limit')
        raw = os.read(fd, 8193)
        if len(raw) > 8192:
            raise ValueError('secret file size limit')
    finally:
        os.close(fd)
    value = raw.decode('utf-8').strip()
    if not value or '\n' in value or '\r' in value:
        raise ValueError('secret file must contain a single non-empty line')
    return validate_secret(value)


class CredentialStore:
    """Resolve and manage optional credentials without plaintext fallback or auto .env reads."""

    def __init__(self, *, session_cache=None):
        self._session = dict(session_cache) if session_cache is not None else {}

    def connect(self, provider, *, source='auto', secret_file=None, env_var=None, secret_value=None):
        service = _service_name(provider)
        if secret_value is not None:
            value = validate_secret(secret_value)
        elif source == 'file' or secret_file is not None:
            if secret_file is None:
                raise ValueError('secret file path required')
            value = read_secret_file(secret_file)
            self._session[provider] = value
            return {'provider': provider, 'backend': 'secret_file', 'warning': 'Plaintext file selected by user; protect with 0600 permissions.'}
        elif source == 'env' or env_var is not None:
            name = env_var or ENV_VARS[provider]
            if name != ENV_VARS[provider]:
                raise ValueError('unexpected environment variable name')
            value = os.environ.get(name, '')
            if not value:
                raise ValueError('requested environment variable is unset')
            value = validate_secret(value)
            self._session[provider] = value
            return {'provider': provider, 'backend': 'env', 'warning': 'Environment variables are visible to same-user processes.'}
        elif source == 'session':
            if not sys.stdin.isatty():
                raise ValueError('hidden session input requires an interactive TTY')
            value = validate_secret(getpass.getpass(f'Enter {provider} credential (hidden, session-only): '))
            self._session[provider] = value
            return {'provider': provider, 'backend': 'session', 'warning': 'Stored in memory for this session only.'}
        else:
            backend = _macos_keyring()
            if backend is not None:
                if not sys.stdin.isatty():
                    raise ValueError('interactive TTY required to enter credential')
                value = validate_secret(getpass.getpass(f'Enter {provider} credential (stored in macOS Keychain): '))
                backend.set_password(service, provider, value)
                self._session[provider] = value
                return {'provider': provider, 'backend': 'macos_keychain'}
            if not sys.stdin.isatty():
                raise ValueError('secure keyring unavailable and stdin is not a TTY; use --secret-file or --from-env')
            value = validate_secret(getpass.getpass(f'Enter {provider} credential (hidden, session-only): '))
            self._session[provider] = value
            return {'provider': provider, 'backend': 'session', 'warning': 'Secure keyring unavailable; stored in memory for this session only.'}

        value = validate_secret(value)
        backend = _macos_keyring()
        if backend is not None and source in ('auto', 'keychain'):
            backend.set_password(service, provider, value)
            self._session[provider] = value
            return {'provider': provider, 'backend': 'macos_keychain'}
        self._session[provider] = value
        return {'provider': provider, 'backend': 'session'}

    def resolve(self, provider, *, allow_env=False, secret_file=None):
        service = _service_name(provider)
        # An explicitly supplied source is an operation-level choice. Resolve
        # it before cached/Keychain credentials so rotation or a one-off key
        # cannot silently keep using an older stored credential.
        if secret_file is not None:
            return read_secret_file(secret_file), 'secret_file'
        if allow_env:
            value = os.environ.get(ENV_VARS[provider], '')
            if value:
                return validate_secret(value), 'env'
        if provider in self._session and self._session[provider]:
            return validate_secret(self._session[provider]), 'session'
        backend = _macos_keyring()
        if backend is not None:
            stored = backend.get_password(service, provider)
            if stored:
                return validate_secret(stored), 'macos_keychain'
        return None, 'missing'

    def disconnect(self, provider):
        service = _service_name(provider)
        removed = False
        keychain_removal_failed = False
        if provider in self._session:
            self._session.pop(provider, None)
            removed = True
        backend = _macos_keyring()
        if backend is not None:
            try:
                if backend.get_password(service, provider) is not None:
                    backend.delete_password(service, provider)
                    removed = True
            except Exception:
                keychain_removal_failed = True
        if keychain_removal_failed:
            removed = False
            note = ('Keychain removal could not be confirmed. Retry disconnect; '
                    'remote key revocation must be performed with the provider.')
        else:
            note = 'Local credential cleared. Remote key revocation must be performed with the provider.'
        return {
            'provider': provider,
            'removed': removed,
            'keychain_removal_failed': keychain_removal_failed,
            'note': note,
        }

    def status(self, *, allow_env=False):
        out = {}
        for provider in PROVIDERS:
            val, source = self.resolve(provider, allow_env=allow_env)
            out[provider] = {'configured': val is not None, 'source': source}
        return out
