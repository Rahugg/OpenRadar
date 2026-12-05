"""Private Telegram pairing. No credentials in CLI arguments or repository files."""
import getpass
import json
import os
import re
import secrets
import sys
import time
from pathlib import Path

from radar.credentials import read_secret_file
from radar.delivery import TelegramError, _tg_api


def _private_write(path, value):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as stream:
        stream.write(value)


def load_pairing(data):
    path = Path(data) / 'telegram-pairing.json'
    if not path.exists():
        return None
    config = json.loads(read_secret_file(path))
    if not isinstance(config, dict) or set(config) != {'chat_id', 'user_id', 'bot_id'}:
        raise ValueError('invalid Telegram pairing configuration')
    if not all(isinstance(config[k], str) and re.fullmatch(r'[1-9][0-9]{0,19}', config[k]) for k in config):
        raise ValueError('invalid Telegram pairing IDs')
    if config['chat_id'] != config['user_id']:
        raise ValueError('only private chat pairing is supported')
    return config


def pair(data, token, *, transport=None, output=print, confirm=None, clock=time.monotonic, max_polls=12, code=None):
    """Pair only the private chat that sends a fresh unpredictable challenge.

    Network calls are limited to Telegram, with no webhook changes and no source collection.
    The caller must hold the installation's bot lock. Token persistence requires consent.
    """
    data = Path(data)
    if (data / 'telegram-pairing.json').exists() or (data / 'telegram.token').exists():
        raise ValueError('pairing already exists; use bot-reset before replacing it')
    identity = _tg_api(token, 'getMe', transport=transport)
    if not isinstance(identity, dict) or not identity.get('is_bot') or str(identity.get('id')) != token.split(':', 1)[0]:
        raise ValueError('Telegram bot identity could not be verified')
    username = identity.get('username', '')
    if not isinstance(username, str) or not re.fullmatch(r'[A-Za-z0-9_]{5,32}', username):
        raise ValueError('invalid bot username')
    code = code or secrets.token_hex(8)
    output(f'Open https://t.me/{username} in Telegram and send this message in its private chat:')
    output(f'/start {code}')
    output('Waiting for your private pairing message (up to two minutes).')
    offset = 0; deadline = clock() + 120
    for _ in range(max_polls):
        if clock() >= deadline: break
        updates = _tg_api(token, 'getUpdates', {'offset': offset, 'timeout': 10, 'limit': 20, 'allowed_updates': ['message']}, timeout=20, transport=transport) or []
        for update in updates:
            uid = update.get('update_id')
            if type(uid) is not int or uid < offset: continue
            offset = uid+1
            msg = update.get('message', {})
            chat, sender = msg.get('chat', {}), msg.get('from', {})
            if msg.get('text', '').strip() != '/start ' + code or chat.get('type') != 'private' or sender.get('is_bot'):
                continue
            chat_id, user_id = str(chat.get('id','')), str(sender.get('id',''))
            if chat_id != user_id or not re.fullmatch(r'[1-9][0-9]{0,19}', chat_id): continue
            if confirm is not None and not confirm(chat_id):
                raise ValueError('pairing cancelled')
            config = {'chat_id':chat_id,'user_id':user_id,'bot_id':str(identity['id'])}
            # Private local token file, not included in config exports/backups or source.
            token_path = data / 'telegram.token'
            _private_write(token_path, token+'\n')
            try: _private_write(data/'telegram-pairing.json', json.dumps(config, separators=(',',':'))+'\n')
            except BaseException:
                token_path.unlink(missing_ok=True); raise
            # The next poll may replay the harmless /start pairing message.
            try:
                _tg_api(token,'sendMessage',{'chat_id':chat_id,'text':'Pairing complete. Start the OpenRadar bot service, then send /start to open the menu.'},transport=transport)
            except TelegramError:
                output('Pairing saved; Telegram confirmation delivery was not confirmed.')
            output('Pairing saved in the private application data directory.')
            return config
    raise ValueError('pairing timed out; no credentials were saved')


def interactive_pair(data, *, token=None):
    if not sys.stdin.isatty():
        raise ValueError('pairing requires an interactive terminal; run bot-setup first')
    print('Create your own bot with https://t.me/BotFather using /newbot.')
    print('Pairing stores its token in a private, owner-only 0600 file outside the repository (plaintext, not encrypted).')
    if input('Allow private token-file storage? [y/N] ').strip().lower() != 'y':
        raise ValueError('pairing cancelled')
    token = token or getpass.getpass('Telegram bot token (hidden): ').strip()
    return pair(data, token, confirm=lambda chat_id: input('Matching private message received. Save pairing? [y/N] ').strip().lower() == 'y')
