"""Generate a sourced digest; only send when delivery is explicitly enabled."""
import argparse
from datetime import date, datetime
import json
import os
from pathlib import Path
import re
import time
from zoneinfo import ZoneInfo
from whatsapp import config as whatsapp_config, request as whatsapp_request
ROOT = Path(__file__).resolve().parent

class DigestError(ValueError):
    """Safe diagnostic for workflow logs."""

def delivery_marker(today):
    suffix = '-schedule-test' if os.environ.get('SCHEDULE_DELIVERY_TEST') == 'true' and today.isoformat() == '2026-10-06' else ''
    return ROOT / '.delivery' / f'{today.isoformat()}{suffix}.json'

def delivery_done(today):
    marker = delivery_marker(today)
    if not marker.exists():
        return False
    state = json.loads(marker.read_text(encoding='utf-8'))
    if state.get('status') == 'accepted':
        print(f'Digest for {today} already accepted; skipping duplicate delivery.')
        return True
    raise DigestError(f'Delivery for {today} is incomplete or uncertain; automatic resend blocked.')

def reminders(preferences, today):
    items = []
    for event in preferences['deadlines']:
        start = date.fromisoformat(event['start'])
        end = date.fromisoformat(event.get('end', event['start']))
        if end < start:
            raise DigestError('Event end precedes start.')
        days = (start - today).days
        if end >= today and days <= preferences['reminder_days']:
            label = 'TODAY' if days == 0 else ('ONGOING' if days < 0 else f'in {days} day' + ('s' if days != 1 else ''))
            dates = start.strftime('%b %d')
            if end != start:
                dates += '–' + end.strftime('%b %d')
            items.append((start, f'• {label}: {event["title"]} ({dates})'))
    return '\n'.join(text for _, text in sorted(items)) or 'No events from your list within seven days.'

def sections(preferences):
    return [('NBA', ''), ('Tennis', ''), ('Soccer', ''), ('Politics', ''), ('AI / SWE', '')]

def research(preferences, today):
    from sources import collect
    return collect(preferences, today)

def split_messages(text, max_units=3800):
    chunks, current = [], ''
    for token in re.findall(r'\S+\s*', text):
        if len(token.encode('utf-16-le')) // 2 > max_units:
            raise DigestError('A single token is too long for WhatsApp.')
        if len((current + token).encode('utf-16-le')) // 2 > max_units:
            chunks.append(current.rstrip())
            current = ''
        current += token
    if current.strip():
        chunks.append(current.rstrip())
    return chunks

def deliver(text, today):
    if os.environ.get('WHATSAPP_DELIVERY_VERIFIED') != 'true':
        raise DigestError('Delivery disabled until WhatsApp API details and test delivery are verified.')
    values = whatsapp_config()
    recipient = values.get('WHATSAPP_USER_ID', '')
    if not values.get('WHATSAPP_API_TOKEN') or not recipient.startswith('user:'):
        raise DigestError('WhatsApp token or recipient is missing.')
    chunks = split_messages(text)
    ledger = ROOT / '.delivery'
    ledger.mkdir(exist_ok=True)
    marker = delivery_marker(today)
    if delivery_done(today):
        return False
    state = {'date': today.isoformat(), 'status': 'started', 'accepted_parts': 0, 'parts': len(chunks)}
    marker.write_text(json.dumps(state), encoding='utf-8')
    for index, chunk in enumerate(chunks, 1):
        if index > 1:
            time.sleep(6)
        try:
            whatsapp_request('POST', '/messages', values, {'messaging_product': 'whatsapp',
                'to': recipient, 'type': 'text', 'text': {'body': f'[{index}/{len(chunks)}]\n{chunk}'}})
        except RuntimeError as error:
            raise DigestError(str(error)) from None
        state['accepted_parts'] = index
        marker.write_text(json.dumps(state), encoding='utf-8')
    state['status'] = 'accepted'
    marker.write_text(json.dumps(state), encoding='utf-8')
    return True

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--offline', action='store_true', help='Preview reminders without API calls')
    parser.add_argument('--date', type=date.fromisoformat, help='Date override for offline previews only')
    args = parser.parse_args()
    if args.date and not args.offline:
        raise DigestError('--date is only allowed in offline mode.')
    preferences = json.loads((ROOT / 'preferences.json').read_text(encoding='utf-8'))
    now = datetime.now(ZoneInfo(preferences['timezone']))
    today = args.date or now.date()
    sending = not args.offline and os.environ.get('DELIVER') == 'true'
    if os.environ.get('GITHUB_EVENT_NAME') == 'schedule' and now.hour < 9:
        print('Before 09:00 America/New_York; no digest due yet.')
        return
    if sending and delivery_done(today):
        return
    parts = [f'*Daily Digest — {today.strftime("%b %d, %Y")}*\nTimes: {preferences["timezone"]}',
        '*Upcoming / actionable*\n' + reminders(preferences, today)]
    if args.offline:
        parts += [f'*{heading}*\nNot researched in offline preview.' for heading, _ in sections(preferences)]
    else:
        parts += research(preferences, today)
    text = '\n\n'.join(parts)
    if len(text.split()) > 1500:
        raise DigestError('Digest exceeded length limit; delivery skipped.')
    (ROOT / 'digest.txt').write_text(text, encoding='utf-8')
    if sending:
        if deliver(text, today):
            print('Digest requests accepted by WhatsApp. Delivery receipts not checked.')
    elif args.offline:
        print(text)
    else:
        print('Preview generated in digest.txt; no WhatsApp message sent.')

if __name__ == '__main__':
    try:
        main()
    except DigestError as error:
        raise SystemExit(f'Digest failed: {error}')
    except Exception as error:
        raise SystemExit(f'Digest failed during generation or local processing ({type(error).__name__}). No automatic resend.')
