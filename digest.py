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

def reminders(preferences, today):
    items = []
    for event in preferences['deadlines']:
        start = date.fromisoformat(event['start'])
        end = date.fromisoformat(event.get('end', event['start']))
        if end < start:
            raise ValueError('Event end precedes start.')
        days = (start - today).days
        if end >= today and days <= preferences['reminder_days']:
            label = 'TODAY' if days == 0 else ('ONGOING' if days < 0 else f'in {days} day' + ('s' if days != 1 else ''))
            dates = start.strftime('%b %d')
            if end != start:
                dates += '–' + end.strftime('%b %d')
            items.append((start, f'• {label}: {event["title"]} ({dates})'))
    return '\n'.join(text for _, text in sorted(items)) or 'No events from your list within seven days.'

def sections(preferences):
    return [
        ('NBA', 'Tracked teams: ' + ', '.join(preferences['nba']) + '. Favorite: Philadelphia 76ers. Max 250 words.'),
        ('Tennis', json.dumps(preferences['tennis']) + '. Max 150 words.'),
        ('Soccer', '; '.join(preferences['soccer']) + '. Max 250 words.'),
        ('Politics', preferences['politics'] + '. Max 180 words.'),
        ('AI / SWE', preferences['technology'] + '. Max 220 words.'),
    ]

def research(preferences, today):
    from sources import collect
    return collect(preferences, today)

def split_messages(text, max_units=3800):
    """Split without cutting Unicode surrogate pairs or URLs."""
    chunks, current = [], ''
    for token in re.findall(r'\S+\s*', text):
        if len(token.encode('utf-16-le')) // 2 > max_units:
            raise ValueError('A single token is too long for WhatsApp.')
        if len((current + token).encode('utf-16-le')) // 2 > max_units:
            chunks.append(current.rstrip())
            current = ''
        current += token
    if current.strip():
        chunks.append(current.rstrip())
    return chunks

def deliver(text, today):
    if os.environ.get('WHATSAPP_DELIVERY_VERIFIED') != 'true':
        raise ValueError('Delivery disabled until WhatsApp API details and test delivery are verified.')
    values = whatsapp_config()
    recipient = values.get('WHATSAPP_USER_ID', '')
    if not values.get('WHATSAPP_API_TOKEN') or not recipient.startswith('user:'):
        raise ValueError('WhatsApp token or recipient is missing.')
    chunks = split_messages(text)
    ledger = ROOT / '.delivery'
    ledger.mkdir(exist_ok=True)
    marker = ledger / f'{today.isoformat()}.json'
    if marker.exists():
        raise ValueError('Delivery already attempted today. Check WhatsApp before any manual resend.')
    state = {'date': today.isoformat(), 'status': 'started', 'accepted_parts': 0, 'parts': len(chunks)}
    marker.write_text(json.dumps(state), encoding='utf-8')
    for index, chunk in enumerate(chunks, 1):
        if index > 1:
            time.sleep(6)  # Spread sends; stay below the supplied per-minute cap.
        whatsapp_request('POST', '/messages', values, {'messaging_product': 'whatsapp',
            'to': recipient, 'type': 'text', 'text': {'body': f'[{index}/{len(chunks)}]\n{chunk}'}})
        state['accepted_parts'] = index
        marker.write_text(json.dumps(state), encoding='utf-8')
    state['status'] = 'accepted'
    marker.write_text(json.dumps(state), encoding='utf-8')

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--offline', action='store_true', help='Preview reminders without API calls')
    parser.add_argument('--date', type=date.fromisoformat, help='Date override for offline previews only')
    args = parser.parse_args()
    if args.date and not args.offline:
        raise ValueError('--date is only allowed in offline mode.')
    preferences = json.loads((ROOT / 'preferences.json').read_text(encoding='utf-8'))
    today = args.date or datetime.now(ZoneInfo(preferences['timezone'])).date()
    parts = [f'*Daily Digest — {today.strftime("%b %d, %Y")}*\nTimes: {preferences["timezone"]}',
        '*Upcoming / actionable*\n' + reminders(preferences, today)]
    if args.offline:
        parts += [f'*{heading}*\nNot researched in offline preview.' for heading, _ in sections(preferences)]
    else:
        parts += research(preferences, today)
    text = '\n\n'.join(parts)
    # Explicitly mark an unexpectedly long result instead of cutting away citations.
    if len(text.split()) > 1500:
        raise ValueError('Digest exceeded length limit; delivery skipped.')
    (ROOT / 'digest.txt').write_text(text, encoding='utf-8')
    if not args.offline and os.environ.get('DELIVER') == 'true':
        deliver(text, today)
        print('Digest requests accepted by WhatsApp. Delivery receipts not checked.')
    elif args.offline:
        print(text)
    else:
        print('Preview generated in digest.txt; no WhatsApp message sent.')

if __name__ == '__main__':
    try:
        main()
    except Exception:
        raise SystemExit('Digest failed. Check configuration or delivery status before retrying. No automatic resend.')
