"""Free public data collection. No AI account, API key or paid calls."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import html
import json
import re
import unicodedata
import urllib.request
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo

BASE = 'https://site.api.espn.com/apis/site/v2/sports/'
FEEDS = [
    ('US politics', 'BBC', 'https://feeds.bbci.co.uk/news/world/us_and_canada/rss.xml'),
    ('Cameroon politics', 'Journal du Cameroun', 'https://www.journalducameroun.com/feed/'),
    ('Geopolitics', 'BBC', 'https://feeds.bbci.co.uk/news/world/rss.xml'),
    ('AI / SWE', 'OpenAI', 'https://openai.com/news/rss.xml'),
    ('AI / SWE', 'Hugging Face', 'https://huggingface.co/blog/feed.xml'),
    ('AI / SWE', 'GitHub', 'https://github.blog/feed/'),
    ('AI / SWE', 'NVIDIA', 'https://blogs.nvidia.com/feed/'),
    ('AI / SWE', 'Microsoft Developer', 'https://devblogs.microsoft.com/feed/'),
]

def fetch(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'PersonalDailyDigest/1.0 (+read-only)'})
    with urllib.request.urlopen(req, timeout=20) as response:
        raw = response.read(8_000_001)
    if len(raw) > 8_000_000:
        raise ValueError('Source exceeds size limit.')
    return raw

def normalized(text):
    text = unicodedata.normalize('NFKD', text)
    return ''.join(c for c in text.lower() if c.isalnum())

def plain(text):
    return html.unescape(re.sub('<[^>]*>', '', text or '')).strip().replace('\n', ' ')

def timestamp(value):
    return datetime.fromisoformat(value.replace('Z', '+00:00'))

def source_link(record):
    for link in record.get('links', []):
        if link.get('href', '').startswith('https://'):
            return link['href']
    return ''

def names(competition):
    return [c.get('team', {}).get('displayName') or c.get('athlete', {}).get('displayName')
            or c.get('athlete', {}).get('fullName') or 'TBD'
            for c in competition.get('competitors', [])]

def tennis_matches(event):
    for grouping in event.get('groupings', []):
        for match in grouping.get('competitions', []):
            yield match, grouping.get('grouping', {}).get('slug', '')

def tennis_selected(event, match, group, preferences):
    players = {normalized(player) for player in preferences['tennis']['players']}
    if players.intersection(normalized(name) for name in names(match)):
        return True
    title = normalized(event.get('name', ''))
    slam = any(token in title for token in ['australianopen', 'rolandgarros', 'frenchopen', 'wimbledon', 'usopen'])
    rnd = normalized(match.get('round', {}).get('displayName', ''))
    return slam and group in ('mens-singles', 'womens-singles') and rnd in ('quarterfinal', 'quarterfinals', 'semifinal', 'semifinals', 'final', 'finals')

def game_line(event, match, tz, tennis=False):
    competitors = match.get('competitors', [])
    people = names(match)
    status = match.get('status', event.get('status', {})).get('type', {})
    state = status.get('state', 'unknown')
    detail = status.get('shortDetail') or status.get('description', 'Status unconfirmed')
    if state == 'pre':
        when = timestamp(match.get('date') or event['date']).astimezone(tz).strftime('%I:%M %p %Z')
        info = when if match.get('timeValid') is True else 'Time TBD'
    elif tennis:
        notes = [plain(note.get('text', '')) for note in match.get('notes', []) if note.get('type') == 'event']
        info = (notes[0] if notes else detail)
    else:
        scores = [str(c.get('score', '?')) for c in competitors]
        info = '–'.join(scores) + ' (' + detail + ')'
    title = ' vs '.join(people)
    if tennis:
        title += ' — ' + event.get('name', 'Tennis')
        rnd = match.get('round', {}).get('displayName')
        if rnd:
            title += ' / ' + rnd
    elif match.get('altGameNote'):
        title += ' — ' + plain(match['altGameNote'])
    favorite = any(normalized(n) in {'philadelphia76ers', 'barcelona', 'fcbarcelona'} for n in people)
    link = source_link(match) or source_link(event)
    return ('⭐ ' if favorite else '• ') + title + ': ' + info + ('\n' + link if link else '')

def sport(preferences, today, kind):
    tz = ZoneInfo(preferences['timezone'])
    # Fetch a wider UTC range then filter to the user's local yesterday/today.
    yesterday = today - timedelta(days=1)
    dates = [(today + timedelta(days=offset)).strftime('%Y%m%d') for offset in (-2, -1, 0, 1)]
    paths = {'NBA': ['basketball/nba'], 'Tennis': ['tennis/atp', 'tennis/wta'],
             'Soccer': ['soccer/all', 'soccer/uefa.champions']}[kind]
    lines = {yesterday: {}, today: {}}
    failures = []
    def load(pair):
        path, day = pair
        try:
            url = BASE + path + '/scoreboard?dates=' + day
            if path.startswith('soccer/'):
                url += '&limit=1000'
            return path, json.loads(fetch(url)), None
        except Exception:
            return path, None, 'Source unavailable'
    with ThreadPoolExecutor(max_workers=4) as pool:
        fetched = list(pool.map(load, [(path, day) for path in paths for day in dates]))
    for path, data, error in fetched:
        try:
            if error:
                raise ValueError(error)
            if not isinstance(data.get('events'), list):
                raise ValueError('Schedule schema changed.')
            if len(data['events']) >= 1000:
                failures.append('Source limit reached; coverage may be incomplete.')
            for event in data['events']:
                candidates = tennis_matches(event) if kind == 'Tennis' else ((c, '') for c in event.get('competitions', []))
                for match, group in candidates:
                    participants = names(match)
                    if kind == 'NBA':
                        selected = set(preferences['nba']).intersection(participants)
                    elif kind == 'Tennis':
                        selected = tennis_selected(event, match, group, preferences)
                    else:
                        selected = path == 'soccer/uefa.champions' or any(
                            normalized(name) in {'barcelona', 'fcbarcelona', 'manchestercity'}
                            or 'cameroon' in normalized(name) for name in participants)
                    if not selected:
                        continue
                    stamp = match.get('date') or event.get('date')
                    if not stamp:
                        failures.append('A tracked match has no confirmed date.')
                        continue
                    local_day = timestamp(stamp).astimezone(tz).date()
                    if local_day not in lines:
                        continue
                    key = match.get('id') or event.get('id')
                    if not key:
                        raise ValueError('Schedule entry has no ID.')
                    lines[local_day][key] = (timestamp(stamp), game_line(event, match, tz, kind == 'Tennis'))
        except Exception:
            failures.append(path.split('/')[-1] + ' source unavailable')
    output = []
    for day, label in [(today, 'Today'), (yesterday, 'Yesterday / recap')]:
        output.append(label + ':')
        entries = sorted(lines[day].values(), key=lambda value: ('⭐' not in value[1], value[0]))
        if entries:
            output.extend(line for _, line in entries)
        else:
            output.append('No tracked matches listed by ESPN.' if not failures else 'Unable to verify a complete schedule.')
    if failures:
        output.append('Coverage: ' + '; '.join(sorted(set(failures))))
    if kind == 'Soccer':
        output.append('Coverage follows ESPN; Cameroon women/youth and some friendlies may be absent.')
    elif kind == 'Tennis':
        output.append('Coverage follows ESPN tournament listings; TBD players cannot be matched to Shelton/Sinner.')
    return '*' + kind + '*\n' + '\n'.join(output)

def parse_feed(raw, now):
    tree = ET.fromstring(raw)
    entries = []
    for item in tree.findall('.//item'):
        title = plain(item.findtext('title', ''))
        link = item.findtext('link', '').strip()
        published = item.findtext('pubDate', '')
        if not title or not link.startswith('https://') or not published:
            continue
        try:
            stamp = parsedate_to_datetime(published)
            if stamp.tzinfo is None:
                continue
            if not now - timedelta(hours=48) <= stamp <= now + timedelta(minutes=5):
                continue
        except Exception:
            continue
        entries.append({'title': title, 'url': link, 'published': stamp})
    return entries

def headlines(today, preferences):
    now = datetime.now(timezone.utc)
    def one(feed):
        category, source, url = feed
        try:
            return category, source, parse_feed(fetch(url), now), False
        except Exception:
            return category, source, [], True
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(one, FEEDS))
    politics, tech, unavailable, seen = [], [], [], set()
    priority = re.compile(r'war|attack|election|president|congress|senate|government|minister|constitutional|sanction|nuclear|ceasefire|vote|gouvernement|constitutionnel|président|élection', re.I)
    releases = re.compile(r'release|launch|introduc|open.sourc|model|gpu|hardware|security|vulnerab|available|update|sdk|api|agent|compiler|python|javascript|rust', re.I)
    for category, source, items, failed in results:
        if failed:
            unavailable.append(source)
        if category != 'AI / SWE':
            items = [item for item in items if priority.search(item['title'])]
        ranked = sorted(items, key=lambda item: (bool((releases if category == 'AI / SWE' else priority).search(item['title'])), item['published']), reverse=True)
        count = 2 if category == 'US politics' else 1
        for item in ranked:
            key = normalized(item['title'])
            if key in seen:
                continue
            seen.add(key)
            line = '• ' + category + ' / ' + source + ': ' + item['title'] + '\n' + item['url']
            (tech if category == 'AI / SWE' else politics).append(line)
            count -= 1
            if count == 0:
                break
    output = ['*Politics / geopolitics*\n' + ('\n'.join(politics) or 'No recent headlines available from the configured sources.'),
              '*AI / SWE*\n' + ('\n'.join(tech) or 'No recent headlines available from the configured sources.')]
    if unavailable:
        output.append('*Source availability*\nCould not access: ' + ', '.join(sorted(set(unavailable))))
    output.append('Headlines from the past 48 hours; editorial feed order and keyword ranking, not AI analysis. Cameroon headlines remain in the source language.')
    return output

def collect(preferences, today):
    with ThreadPoolExecutor(max_workers=3) as pool:
        sports = list(pool.map(lambda kind: sport(preferences, today, kind), ['NBA', 'Tennis', 'Soccer']))
    return sports + headlines(today, preferences)
