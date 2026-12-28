"""Tell the Owner on Telegram that files are ready to import, with the files attached.

Uses the official Bot API with a bot made for this tool. The token stays in a private file that the
operator writes; it is never printed. Only the chat that sent the one-time code gets messages.
"""
import json
import os
import secrets
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

SETTINGS = Path(os.environ.get('NEXORA_DEALS_TELEGRAM_CONFIG') or '/data/repos/nexora-bot-hub/config/telegram.json')
API = 'https://api.telegram.org'


class TelegramError(Exception):
    """A message that is safe to log: it never holds the token."""


def load(path=SETTINGS):
    """Settings, or None when Telegram was never set up."""
    if not path.exists():
        return None
    if os.name == 'posix' and path.stat().st_mode & 0o077:
        raise TelegramError(f'{path} can be read by others; run: chmod 600 {path}')
    try:
        settings = json.loads(path.read_text('utf-8'))
        token = settings['token']
    except (ValueError, KeyError, TypeError):
        raise TelegramError(f'{path} must be JSON with "token"') from None
    if not isinstance(token, str) or ':' not in token or not token.isascii() or any(c.isspace() for c in token):
        raise TelegramError(f'{path}: "token" does not look like a bot token')
    return settings


def call(token, method, fields=None, document=None, timeout=60):
    """One Bot API request; `document` is a file to attach."""
    edge = uuid.uuid4().hex
    parts = [f'--{edge}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode()
             for key, value in (fields or {}).items()]
    if document:
        parts += [f'--{edge}\r\nContent-Disposition: form-data; name="document"; filename="{document.name}"\r\n'
                  'Content-Type: application/octet-stream\r\n\r\n'.encode(), document.read_bytes(), b'\r\n']
    request = urllib.request.Request(f'{API}/bot{token}/{method}', data=b''.join(parts) + f'--{edge}--\r\n'.encode(),
                                     headers={'Content-Type': f'multipart/form-data; boundary={edge}'})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as reply:
            return json.load(reply)['result']
    except urllib.error.HTTPError as error:
        try:
            why = json.load(error).get('description', '')
        except (ValueError, AttributeError):
            why = ''
        raise TelegramError(f'{method}: HTTP {error.code} {why}'.replace(token, '***')) from None
    except (OSError, ValueError, KeyError) as error:
        raise TelegramError(f'{method}: {type(error).__name__}') from None


def link(path=SETTINGS, log=print, wait=600):
    """Remember the chat of whoever opens the printed one-time link."""
    settings = load(path)
    if not settings:
        raise TelegramError(f'write {{"token": "..."}} to {path} first')
    token, code = settings['token'], secrets.token_urlsafe(16)
    log(f"Open within {wait // 60} minutes and press Start: https://t.me/{call(token, 'getMe')['username']}?start={code}")
    offset, end = 0, time.monotonic() + wait
    while time.monotonic() < end:
        for update in call(token, 'getUpdates', {'offset': offset, 'timeout': 25}):
            offset = update['update_id'] + 1
            message = update.get('message') or {}
            chat = message.get('chat') or {}
            if chat.get('type') == 'private' and message.get('text') == f'/start {code}':
                settings['chat_id'] = chat['id']
                fresh = path.with_name(path.name + '.new')
                with os.fdopen(os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w') as file:
                    json.dump(settings, file)
                os.replace(fresh, path)
                call(token, 'sendMessage', {'chat_id': chat['id'], 'text': 'Đã kết nối. File deal sẽ được gửi vào đây.'})
                return chat.get('username') or chat.get('first_name') or str(chat['id'])
    raise TelegramError('nobody opened the link in time')


def send(text, files=(), path=SETTINGS):
    """Send the text, then each file. False when Telegram is not set up."""
    settings = load(path)
    if not settings or not settings.get('chat_id'):
        return False
    call(settings['token'], 'sendMessage', {'chat_id': settings['chat_id'], 'text': text[:4000]})
    for file in files:
        call(settings['token'], 'sendDocument', {'chat_id': settings['chat_id'], 'caption': file.name}, file)
    return True
