import json
from datetime import date
from pathlib import Path
import unittest
from unittest.mock import patch
import tempfile
from digest import reminders, split_messages, deliver
from sources import tennis_selected, parse_feed
from datetime import datetime, timezone

class DigestTests(unittest.TestCase):
    def setUp(self):
        self.preferences = json.loads((Path(__file__).parent / 'preferences.json').read_text())

    def test_tomorrow_exam_and_excludes_outside_horizon(self):
        text = reminders(self.preferences, date(2026, 10, 4))
        self.assertIn('in 1 day: CSE341 Midterm', text)
        self.assertNotIn('Fall Break', text)

    def test_cross_month_ongoing_and_expired(self):
        self.assertIn('ONGOING: Halloweekend', reminders(self.preferences, date(2026, 11, 1)))
        self.assertNotIn('Halloweekend', reminders(self.preferences, date(2026, 11, 2)))

    def test_january_year_and_same_day_exams(self):
        self.assertIn('OMP webinar', reminders(self.preferences, date(2027, 1, 6)))
        text = reminders(self.preferences, date(2026, 12, 9))
        for course in ['LIN 106', 'CSE429', 'CSE410']:
            self.assertIn(f'TODAY: {course} Finals', text)

    def test_tennis_round_of_16_excluded_but_favorites_always_included(self):
        event = {'name': 'US Open'}
        match = {'round': {'displayName': 'Round of 16'}, 'competitors': [{'athlete': {'displayName': 'Other Player'}}]}
        self.assertFalse(tennis_selected(event, match, 'mens-singles', self.preferences))
        match['round']['displayName'] = 'Quarterfinals'
        self.assertTrue(tennis_selected(event, match, 'womens-singles', self.preferences))
        match['round']['displayName'] = 'Round of 16'
        match['competitors'][0]['athlete']['displayName'] = 'Ben Shelton'
        self.assertTrue(tennis_selected({'name': 'Other tournament'}, match, 'mens-singles', self.preferences))

    def test_stale_or_undated_news_not_presented_as_current(self):
        raw = b'<rss><channel><item><title>Old</title><link>https://example.com/old</link><pubDate>Thu, 01 Oct 2026 12:00:00 GMT</pubDate></item><item><title>Undated</title><link>https://example.com/undated</link></item><item><title>Recent</title><link>https://example.com/new</link><pubDate>Sun, 04 Oct 2026 12:00:00 GMT</pubDate></item></channel></rss>'
        items = parse_feed(raw, datetime(2026, 10, 5, tzinfo=timezone.utc))
        self.assertEqual([item['title'] for item in items], ['Recent'])

    def test_unicode_and_long_links_are_not_cut(self):
        text = ('🏀 result https://example.com/schedule\n' * 400).strip()
        chunks = split_messages(text)
        self.assertEqual(' '.join(text.split()), ' '.join(' '.join(chunks).split()))
        self.assertTrue(all(len(part.encode('utf-16-le')) // 2 <= 3800 for part in chunks))
        for part in chunks:
            for token in part.split():
                if token.startswith('https:'):
                    self.assertEqual(token, 'https://example.com/schedule')

    def test_unverified_delivery_never_calls_network(self):
        with patch.dict('os.environ', {'WHATSAPP_DELIVERY_VERIFIED': 'false'}):
            with patch('digest.whatsapp_request') as network:
                with self.assertRaises(ValueError):
                    deliver('preview', date(2026, 10, 4))
                network.assert_not_called()

    def test_uncertain_send_is_not_automatically_retried(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch('digest.ROOT', Path(folder)), patch.dict('os.environ', {'WHATSAPP_DELIVERY_VERIFIED': 'true'}):
                with patch('digest.whatsapp_config', return_value={'WHATSAPP_API_TOKEN': 'fake', 'WHATSAPP_USER_ID': 'user:test'}):
                    with patch('digest.whatsapp_request', side_effect=RuntimeError('unknown outcome')) as network:
                        with self.assertRaises(ValueError):
                            deliver('test', date(2026, 10, 4))
                        with self.assertRaises(ValueError):
                            deliver('test', date(2026, 10, 4))
                        self.assertEqual(network.call_count, 1)

    def test_accepted_delivery_is_successful_noop(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / '.delivery').mkdir()
            (root / '.delivery' / '2026-10-06.json').write_text(json.dumps({'status': 'accepted'}))
            with patch('digest.ROOT', root), patch.dict('os.environ', {'WHATSAPP_DELIVERY_VERIFIED': 'true'}):
                with patch('digest.whatsapp_config', return_value={'WHATSAPP_API_TOKEN': 'fake', 'WHATSAPP_USER_ID': 'user:test'}):
                    with patch('digest.whatsapp_request') as network:
                        self.assertFalse(deliver('duplicate', date(2026, 10, 6)))
                        network.assert_not_called()

if __name__ == '__main__':
    unittest.main()
