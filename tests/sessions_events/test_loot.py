"""Offline journal scenarios. No market client, process watcher or live log."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from features.sessions_events.book import SessionBook
from trade_analytics import CostBasis
from trade_center import TradeExchange, TradeJournal


OWN = dict(name='Часть', name_en='Prime Part', slug='prime_part', price=5, rarity='common')
ALLY = dict(name='Другой предмет', slug='other', price=20, rarity='rare')


class Loot(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.now = 1800000000
        self.reload()
        self.start()

    def reload(self):
        self.journal = TradeJournal(self.root / 'journal.json')
        self.book = SessionBook(self.root / 'sessions.json', self.journal,
                                CostBasis(self.root / 'costs.json'),
                                clock=lambda: self.now, wall=lambda: self.now)

    def start(self):
        self.sid = self.book.handle(dict(action='start'))['current']['id']

    def snapshot(self):
        return self.book.handle(dict(action='journal'))

    def call(self, action, **args):
        return self.book.handle(dict(action=action, id=self.sid, **args))

    def manual(self, key, qty=1, item=OWN):
        return self.call('manual', event_id=key, item=item, method='Миссия', quantity=qty)

    def trade(self, key, price, qty=1, **extra):
        trade = TradeExchange('token', 'Buyer', (), (), 0, 0, self.now, key)
        fields = dict(direction='sell', quantity=qty, price=price, name='Prime Part')
        return self.book.record_trade(trade, **dict(fields, **extra))

    def test_pending_restart_stale_inputs_and_duplicate_detection(self):
        self.assertTrue(self.book.capture('x', [OWN, {}, ALLY]))
        self.assertFalse(self.book.capture('x', [OWN]))
        self.assertNotIn('pending', self.book.handle(dict(action='snapshot'))['current'])
        self.reload()
        self.assertFalse(self.book.capture('paused', [ALLY]))
        self.assertEqual(self.snapshot()['current']['stats']['count'], 0)
        self.call('finish')
        args = dict(event_id='x', own=0, selected=2, method='Разлом')
        for bad in (dict(own=False), dict(selected=1), dict(own=-1), dict(price=100),
                    dict(refinement='Fake'), dict(selected_rarity='Fake')):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.call('confirm', **dict(args, **bad))
        with patch('features.sessions_events.book._atomic_json', side_effect=OSError), self.assertRaises(OSError):
            self.call('confirm', **args)
        self.assertEqual(self.snapshot()['history'][0]['pending_count'], 1)
        row = self.call('confirm', **args)['history'][0]
        self.assertEqual((row['stats']['potential'], row['stats']['ally_gain']), (20, 15))
        self.assertEqual(row['revenue'], 0)
        with self.assertRaises(ValueError):
            self.call('confirm', **args)
        self.start()
        self.assertFalse(self.book.capture('x', [OWN]))
        self.assertTrue(self.book.capture('y', [OWN]))
        self.call('dismiss', event_id='y')
        self.assertFalse(self.book.capture('y', [OWN]))

    def verify_proposals(self):
        for session in self.snapshot()['history']:
            page = self.book.handle(dict(action='journal_page', id=session['id'], offset=0, pending_offset=0))
            for row in page['rewards']:
                while row['pending_sales']:
                    self.book.handle(dict(action='attribute', id=session['id'], event_id=row['event_id'],
                                          revision=row['revision'], origin='loot',
                                          sale_id=row['pending_sales'][0]['sale_id']))
                    latest = self.book.handle(dict(action='journal_page', id=session['id'], offset=0, pending_offset=0))
                    row = next(r for r in latest['rewards'] if r['event_id'] == row['event_id'])

    def test_fifo_across_sessions_and_sale_outside_session(self):
        self.trade('old', 100)
        self.manual('m1', 2)
        self.manual('m1', 2)
        self.call('finish')
        self.start()
        self.manual('m2', 2)
        self.trade('buy', 8, direction='buy')
        self.trade('unknown', None)
        self.trade('batch', 100, offered=[('Prime Part', 1), ('Other', 1)])
        self.trade('swap', 100, received=[('Other', 1)])
        self.trade('other', 100, name='Prime Part Blueprint')
        self.trade('sale', 30, 3)
        self.assertIsNone(self.trade('sale', 30, 3))
        self.call('finish')
        self.trade('final', 15, name='Часть')
        self.reload()
        self.assertEqual(self.snapshot()['earnings'], [])
        self.verify_proposals()
        snap = self.snapshot()
        latest, first = snap['history']
        self.assertEqual((first['stats']['sold'], first['stats']['revenue']), (2, 20))
        self.assertEqual((latest['stats']['sold'], latest['stats']['revenue']), (2, 25))
        self.assertEqual(snap['methods'][0]['revenue'], 45)
        self.assertEqual(snap['earnings'][0]['revenue'], 45)
        self.assertEqual(latest['stats']['unsold'], 0)
        self.assertEqual(first['revenue'], 100)

    def test_failed_secondary_write_and_late_choice_share_one_sale(self):
        self.trade('before-ocr', 100)
        for key in ('x', 'y'):
            self.book.capture(key, [OWN, ALLY])
        self.call('finish')
        with patch('features.sessions_events.book._atomic_json', side_effect=OSError):
            self.assertFalse(self.trade('sale', 11))
        self.reload()
        for key in ('x', 'y'):
            self.call('confirm', event_id=key, own=None, selected=0, method='Разлом')
        self.reload()
        self.assertEqual(self.snapshot()['history'][0]['stats']['unsold'], 10)
        self.verify_proposals()
        row = self.snapshot()['history'][0]['stats']
        self.assertEqual((row['sold'], row['revenue'], row['unsold']), (1, 11, 5))
        self.assertEqual(len(row['best']), 1)
        self.assertIsNone(row['ally_gain'])
        self.assertEqual(row['luck']['sample'], 0)

    def test_luck_only_counts_known_own_outcomes_across_sessions(self):
        def enrich(slot, grade):
            return dict(slot, rare_chance=0.1 if grade == 'Radiant' else None)

        self.book.capture('unknown', [OWN, ALLY])
        self.call('confirm', event_id='unknown', own=0, selected=1, method='Разлом')
        for index in range(20):
            if index == 10:
                self.call('finish')
                self.start()
            self.book.capture(str(index), [OWN, ALLY])
            result = self.book.handle(dict(action='confirm', id=self.sid, event_id=str(index),
                                           selected=1, own=0, refinement='Radiant', method='Разлом',
                                           rarity='rare' if index == 0 else 'common'), enrich=enrich)
            if index == 18:
                self.assertIsNone(result['luck']['ratio'])
        self.assertEqual(result['luck'], dict(sample=20, rare=1, expected=2, ratio=0.5))
        self.assertIsNone(result['current']['stats']['luck']['ratio'])
        self.assertEqual(result['methods'][0]['rare'], 21)

    def test_partial_estimate_manual_value_and_time_are_separate(self):
        self.call('loot', value=42)
        self.manual('m1', 2)
        self.now += 1800
        self.assertEqual(self.snapshot()['current']['stats']['per_hour'], 20)
        self.manual('m2', item=dict(name='Кува', price=None))
        stats = self.snapshot()['current']['stats']
        self.assertEqual((stats['priced_total'], stats['unpriced']), (10, 1))
        self.assertIsNone(stats['potential'])
        self.assertIsNone(stats['per_hour'])
        self.assertEqual(self.call('finish')['history'][0]['loot'], 42)
