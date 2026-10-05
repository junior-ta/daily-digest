"""WhatsApp delivery bootstrap. Protocol based on the supplied conversation;
confirm against the developer manual before production deployment.
"""
import argparse
import getpass
import json
import os
from pathlib import Path
import sys
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parent
ENV = ROOT / '.env'
BASE = 'https://api.whatsapp.com/agent/v1'

def config():
    values = {}
    if ENV.exists():
        for line in ENV.read_text(encoding='utf-8').splitlines():
            if '=' in line and not line.startswith('#'):
                key, value = line.split('=', 1)
                values[key.strip()] = value.strip()
    values.update({k: v for k, v in os.environ.items() if k.startswith('WHATSAPP_')})
    return values

def save(values):
    # Keep credentials local and out of terminal output.
    fd = os.open(ENV, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as handle:
        for key in ('WHATSAPP_API_TOKEN', 'WHATSAPP_USER_ID'):
            value = values.get(key, '')
            if '\n' in value or '\r' in value:
                raise ValueError('Invalid configuration value.')
            handle.write(f'{key}={value}\n')

def request(method, endpoint, values, payload=None):
    token = values.get('WHATSAPP_API_TOKEN')
    if not token:
        raise ValueError('Missing token. Run: python agent.py setup')
    body = None if payload is None else json.dumps(payload).encode('utf-8')
    req = urllib.request.Request(BASE + endpoint, data=body, method=method,
        headers={'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'})
    # Never follow redirects with the authentication header.
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None
    try:
        with urllib.request.build_opener(NoRedirect).open(req, timeout=30) as response:
            raw = response.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as error:
        raise RuntimeError(f'WhatsApp returned HTTP {error.code}. Check token and API manual.') from None
    except urllib.error.URLError:
        raise RuntimeError('Connection failed. A send may have succeeded; check WhatsApp before retrying.') from None

def sender_ids(data):
    found = set()
    if isinstance(data, dict):
        sender = data.get('from')
        if isinstance(sender, str) and sender.startswith('user:'):
            found.add(sender)
        for value in data.values():
            found.update(sender_ids(value))
    elif isinstance(data, list):
        for value in data:
            found.update(sender_ids(value))
    return found

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('command', choices=['setup', 'discover', 'send', 'check'])
    parser.add_argument('--text', default='🏟️ Your sports agent is working! ⚽🏀')
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    values = config()
    if args.command == 'setup':
        token = getpass.getpass('Paste WhatsApp agent API token (hidden): ').strip()
        if not token:
            raise ValueError('Token cannot be empty.')
        values['WHATSAPP_API_TOKEN'] = token
        save(values)
        print('Token saved locally. Send hello to your agent, then run: python agent.py discover')
    elif args.command == 'discover':
        data = request('GET', '/updates?offset=0&limit=50&timeout=0', values)
        ids = sender_ids(data)
        if len(ids) != 1:
            raise ValueError('Expected one sender. Send hello from your account; verify the manual if discovery still fails.')
        values['WHATSAPP_USER_ID'] = ids.pop()
        save(values)
        print('Recipient saved locally. Run: python agent.py send')
    elif args.command == 'check':
        print('Token configured:', bool(values.get('WHATSAPP_API_TOKEN')))
        print('Recipient configured:', bool(values.get('WHATSAPP_USER_ID')))
    elif args.command == 'send':
        if not args.text or len(args.text.encode('utf-16-le')) // 2 > 4096:
            raise ValueError('Message must contain 1–4096 UTF-16 code units.')
        if args.dry_run:
            print(args.text)
            return
        recipient = values.get('WHATSAPP_USER_ID', '')
        if not recipient.startswith('user:'):
            raise ValueError('Recipient missing. Run: python agent.py discover')
        request('POST', '/messages', values, {'messaging_product': 'whatsapp',
            'to': recipient, 'type': 'text', 'text': {'body': args.text}})
        print('WhatsApp accepted the request. Check the agent chat for delivery.')

if __name__ == '__main__':
    try:
        main()
    except (ValueError, RuntimeError, json.JSONDecodeError) as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
