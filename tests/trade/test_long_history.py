import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch, Mock
from threading import RLock
from types import SimpleNamespace
import electron_bridge as bridge
from trade_center import TradeJournal, DuplicateGameTrade


class History(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / 'legacy.json'
        self.e = bridge.Engine.__new__(bridge.Engine)
        self.e.lock = RLock()
        self.e.desk, self.e.market_orders = Mock(), Mock()
        self.e.consumed, self.e.orders, self.e.inquiries = set(), [], []
        self.e.costs = bridge.CostBasis(self.root / 'offline_costs.json')
        self.e.journal = TradeJournal(self.path)
        self.e.sessions = bridge.SessionBook(self.root / 'sessions_v1.json', self.e.journal, self.e.costs)
        self.e.goal_ledger = bridge.GoalLedger(self.root / 'goal_cash_v2.json')

    def test_rollover_replay_and_migration(self):
        old = [dict(event='game_trade', event_id=str(i), direction='sell', quantity=1, name='Мод',
                    price=5, when='2020-01-01 01:01:01') for i in range(515)]
        self.path.write_text(json.dumps(old))
        j = TradeJournal(self.path)
        self.assertEqual(len(j.entries),500)
        self.assertTrue(j.contains_trade('0'))
        j.add('inquiry', price=999)
        self.e.journal = self.e.sessions.journal = TradeJournal(self.path)
        page = self.e.stats(dict(period='all', offset=512, limit=4))
        self.assertEqual(page['personal']['revenue'],2575)
        self.assertEqual(page['history_total'],515)
        self.assertEqual([x['event_id'] for x in page['history']], ['2','1','0'])
        self.assertEqual(json.loads(self.path.read_text()), old)
        with self.assertRaises(ValueError):
            self.e.stats(dict(offset=-1))

    def test_account_separation(self):
        with patch.object(bridge,'CACHE_DIR',self.root):
            self.e._select_history('a')
            active = self.e.sessions.handle({'action':'start'})['current']['id']
            self.e.goal_money({'action':'start'})
            self.e.sessions.record_trade(SimpleNamespace(event_id='first'), direction='sell', price=11, quantity=1, name='Мод')
            self.e.goal_ledger.capture(self.e.sessions)
            self.e.snapshot = Mock()
            self.e.items = [Mock()]
            self.e.desk.rows = [dict(player='Private')]
            self.e._select_history('b')
            self.assertIsNone(self.e.sessions.handle({'action':'snapshot'})['current'])
            self.assertEqual(self.e.sessions.data['ledger'], [])
            self.assertIsNone(self.e.goal_ledger._load())
            self.assertEqual((self.e.snapshot, self.e.items, self.e.desk.rows), (None, [], []))
            self.assertEqual(self.e.journal.entries,[])
            self.assertFalse(self.e.journal.contains_trade('first'))
            self.e._select_history('a')
            self.assertTrue(self.e.journal.contains_trade('first'))
            recovered = self.e.sessions.handle({'action':'snapshot'})['current']
            self.assertEqual((recovered['id'], recovered['status'], recovered['revenue']), (active, 'paused', 11))
            self.assertEqual(self.e.goal_ledger._load()['revenue'], 11)

    def test_two_writers_cannot_double_book_one_primary(self):
        one, two = TradeJournal(self.path), TradeJournal(self.path)
        self.assertFalse(two.contains_trade('same'))
        one.add('game_trade', event_id='same')
        with self.assertRaises(DuplicateGameTrade):
            two.add('game_trade', event_id='same')
        self.assertEqual(TradeJournal(self.path).report_page('', '9999', 0, 10)[2], 1)

    def test_legacy_corruption_and_concurrent_close(self):
        self.path.write_text('broken')
        with self.assertRaises(OSError):
            TradeJournal(self.path).add('inquiry')
        self.assertEqual(self.path.read_text(),'broken')
        self.path.write_text('[]')
        j = TradeJournal(self.path)
        j.add('game_trade', event_id='k')
        other = TradeJournal(self.path)
        j.guard_game_close('k','one')
        with self.assertRaises(ValueError):
            other.guard_game_close('k','two')
