"""Offline flow from a synthetic EE.log success line to the sessions IPC."""
from datetime import datetime, timezone
import json
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import RLock
import unittest
from unittest.mock import Mock, patch

from activity import ChatLogTail
from electron_bridge import Engine
from features.sessions_events.book import SessionBook
from trade_analytics import CostBasis
from trade_center import TradeExchange, TradeJournal
from trade_desk import TradeDesk


class Sessions(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.file = self.root / 'sessions.json'
        self.now = 0
        self.start = datetime(2026, 12, 27, 23, 50, tzinfo=timezone.utc).timestamp()
        local_time = patch('trade_center.time', wraps=time)
        clock = local_time.start()
        self.addCleanup(local_time.stop)
        clock.strftime.side_effect = lambda fmt: datetime.fromtimestamp(self.start + self.now).strftime(fmt)
        self.engine = Engine.__new__(Engine)
        self.engine._order_rows = lambda: []
        self.engine.lock = RLock()
        self.engine.desk = TradeDesk(self.engine)
        self.engine._invalidate_sales = Mock()
        self.engine.auto = False
        sending = patch('electron_bridge.send')
        self.send = sending.start()
        self.addCleanup(sending.stop)
        self.reload()

    def reload(self):
        self.journal = self.engine.journal = TradeJournal(self.root / 'journal.json')
        self.costs = self.engine.costs = CostBasis(self.root / 'costs.json')
        self.book = self.engine.sessions = SessionBook(
            self.file, self.journal, self.costs, clock=lambda: self.now, wall=lambda: self.start+self.now)

    def call(self, action='snapshot', **kwargs):
        if action in ('finish', 'pause', 'resume', 'loot'):
            kwargs.setdefault('id', self.sid)
        result = self.engine.dispatch('sessions_events', dict(action=action, **kwargs))
        if action == 'start':
            self.sid = result['current']['id']
        return result

    def trade(self, key, amount, direction='sell', item='Prime Part'):
        exchange = TradeExchange('same-offer', 'MockBuyer', (), (), 0, 0, self.now, key)
        self.book.record_trade(exchange, direction=direction, price=amount, name=item,
                               quantity=1, trade_token=exchange.token)

    def test_acceptance_with_real_tail_and_bridge(self):
        log = self.root / 'EE.log'
        log.touch()
        tail = ChatLogTail(log)
        tail.poll()
        self.call('start')
        self.now = 1200
        self.call('pause')
        self.trade('during-pause', 95)
        self.now += 600
        self.call('resume')
        self.journal.add('inquiry', price=111)
        self.journal.add('wfm_changed', operation='close', status='confirmed', price=222)
        log.write_text('Dialog::CreateOkCancel - You are offering: Prime Part x 1 and will receive '
                       'from MockBuyer the following: Platinum x 30, title=trade\nThe trade was succ',
                       encoding='utf8')
        self.assertEqual(tail.poll(), ([], []))
        with log.open('ab') as stream:
            stream.write(b'essful\n')
        _, trades = tail.poll()
        trade, = trades
        self.assertTrue(trade.event_id)
        self.engine._record_game(trade)
        self.engine._record_game(trade)
        self.call('loot', value=90)
        self.now += 600
        row = self.call('finish')['history'][0]
        self.assertEqual((row['active_seconds'], row['revenue'], row['per_hour'],
                          row['loot'], row['trades'], row['expenses']), (1800, 30, 60, 90, 1, 0))
        self.assertIsNone(row['realized_profit'])
        self.reload()
        self.assertEqual(self.call()['history'], [row])
        self.assertIsNone(self.call()['current'])
        self.assertNotIn('MockBuyer', self.file.read_text(encoding='utf8'))

    def test_identical_exchanges_are_distinct_but_replayed_primary_is_silent(self):
        from dataclasses import replace
        log = self.root / 'EE.log'
        log.touch()
        tail = ChatLogTail(log, now=lambda: self.now)
        tail.poll()
        self.call('start')
        self.engine.auto = True
        self.engine.trade = Mock(connected=True)
        self.engine.consumed = set()
        self.engine._order_rows = lambda: [
            dict(id='one', type='sell', quantity=5, platinum=30)]
        self.engine._item_names = lambda _: ['Prime Part']
        self.engine.inquiries = [dict(sender='MockBuyer', order_id='one', stamp=time.time())]
        offer = (b'Dialog::CreateOkCancel - You are offering: Prime Part x 1 and will receive '
                 b'from MockBuyer the following: Platinum x 30, title=trade\n')
        success = b'The trade was successful\n'
        # Two complete exchanges arrive in one poll, followed by a lone repeated success line.
        log.write_bytes((offer + success) * 2 + success)
        _, trades = tail.poll()
        self.assertEqual(len(trades), 2)
        self.assertNotEqual(trades[0].event_id, trades[1].event_id)
        for trade in trades:
            self.engine._record_game(trade)
        # Re-reading the same original success is a duplicate even after a new clock bucket.
        self.engine._record_game(replace(trades[0], seen_at=trades[0].seen_at + 100))
        self.assertEqual(self.call()['current']['revenue'], 60)
        events = [c.args[0]['event'] for c in self.send.call_args_list]
        self.assertEqual(events.count('game_trade'), 2)
        self.assertEqual(events.count('order_close_suggested'), 2)
        self.assertEqual(self.engine._invalidate_sales.call_count, 2)

    def test_replayed_primary_has_no_renderer_or_stock_side_effects(self):
        self.call('start')
        trade = TradeExchange('token', 'Buyer', (('Part', 1),), (), 0, 3, 10, 'source-id')
        self.engine._record_game(trade)
        self.engine._record_game(trade)
        self.assertEqual(self.call()['current']['trades'], 1)
        self.assertEqual([c.args[0]['event'] for c in self.send.call_args_list], ['game_trade'])
        self.engine._invalidate_sales.assert_called_once()

    def test_broken_dedup_never_leaves_old_sell_stock_enabled(self):
        self.journal.database.write_bytes(b'Not SQLite')
        trade = TradeExchange('token', 'Buyer', (('Part', 1),), (), 0, 3, 10, 'source-id')
        with self.assertRaises(OSError):
            self.engine._record_game(trade)
        self.engine._invalidate_sales.assert_called_once()
        self.assertEqual([c.args[0]['event'] for c in self.send.call_args_list], ['inventory_changed'])
        self.assertEqual(self.journal.database.read_bytes(), b'Not SQLite')

    def test_failed_primary_write_does_not_consume_trade_identity(self):
        self.call('start')
        with patch.object(self.journal, '_insert', side_effect=OSError):
            with self.assertRaises(OSError):
                self.trade('source', 42)
        self.trade('source', 42)
        self.assertEqual(self.call()['current']['revenue'], 42)
        self.reload()
        self.assertEqual(self.call()['current']['revenue'], 42)

    def test_failed_time_checkpoint_retries_on_next_tick(self):
        self.call('start')
        self.now = 15
        with patch('features.sessions_events.book._atomic_json', side_effect=OSError):
            with self.assertRaises(OSError):
                self.book.tick(None)
        self.now = 17
        self.book.tick(None)
        self.now = 5000
        self.reload()
        row = self.call()['current']
        self.assertEqual((row['active_seconds'], row['status']), (17, 'paused'))

    def test_fifo_across_start_pause_and_restart(self):
        self.trade('before', 9, 'buy')
        self.call('start')
        self.now = 60
        self.call('pause')
        self.trade('ignored-cash', 5, 'buy')
        self.reload()
        self.now += 3600
        self.assertEqual(self.call()['current']['active_seconds'], 60)
        self.call('resume')
        self.trade('sale-1', 30)
        self.trade('sale-2', 30)  # Identical offer, distinct primary source.
        self.trade('other-purchase', 11, 'buy', item='Something else')
        self.now += 60
        self.book.close()
        self.reload()
        self.trade('sale-1', 30)
        row = self.call()['current']
        self.assertEqual(row['status'], 'paused')
        self.assertEqual((row['active_seconds'], row['revenue'], row['expenses'],
                          row['realized_profit'], row['trades']), (120, 60, 11, 46, 3))
        self.assertNotIn('player', self.file.read_text(encoding='utf8'))

    def test_checkpoint_without_offline_time_or_rolled_out_trade(self):
        self.call('start')
        self.trade('one', 23)
        self.now = 77
        self.book.tick(None)
        self.now += 9000
        self.journal.path.write_text('[]')
        self.reload()
        row = self.call()['current']
        self.assertEqual((row['active_seconds'], row['status'], row['revenue']), (77, 'paused', 23))
        self.call('resume')
        self.trade('one', 23)
        self.assertEqual(self.call('finish')['history'][0]['revenue'], 23)

    def test_unknowns_distinct_from_zero_and_partial_profit(self):
        row = self.call('start')['current']
        for field in ('per_hour', 'loot', 'realized_profit'):
            self.assertIsNone(row[field])
        self.assertEqual(self.call('loot', value=0)['current']['loot'], 0)
        self.assertIsNone(self.call('loot', value=None)['current']['loot'])
        self.costs.set('Prime Part', 12)
        self.trade('priced', 30)
        self.now = 60
        self.assertEqual(self.call()['current']['realized_profit'], 18)
        self.trade('uncosted', 10, item='Different Part')
        self.assertIsNone(self.call()['current']['realized_profit'])
        self.trade('unknown', None)
        self.trade('bad', False, 'buy')
        row = self.call()['current']
        for field in ('expenses', 'revenue', 'per_hour', 'realized_profit'):
            self.assertIsNone(row[field])

    def test_stale_id_invalid_actions_and_attempts_to_inject_cash(self):
        self.call('start')
        for action, args in [('start', {}), ('resume', {}), ('pause', {'id': 'expired'}),
                             ('loot', {'value': -1}), ('loot', {'value': True}),
                             ('snapshot', {'revenue': 500}), ('trade', {'price': 90}),
                             ('settings', {'settings': {'standing_day': '2099-12-01'}})]:
            with self.subTest(action=action), self.assertRaises(ValueError):
                self.call(action, **args)
        self.assertEqual(self.call()['current']['status'], 'running')
        with patch('features.sessions_events.book._atomic_json', side_effect=OSError), self.assertRaises(OSError):
            self.call('pause')
        self.assertEqual(self.call()['current']['status'], 'running')

    def test_damage_is_not_overwritten_and_journal_keeps_working(self):
        self.file.write_text('{bad')
        self.reload()
        with self.assertRaises(ValueError):
            self.call('start')
        self.trade('ok', 30)
        self.assertEqual(len(self.journal.entries), 1)
        self.assertEqual(self.file.read_text(), '{bad')

    def test_primary_journal_recovers_interrupted_write(self):
        self.call('start')
        with patch('features.sessions_events.book._atomic_json', side_effect=OSError):
            self.trade('durable', 42)
        self.reload()
        self.assertEqual(self.call()['current']['revenue'], 42)
        self.call('resume')
        self.trade('durable', 42)
        self.assertEqual(self.call()['current']['trades'], 1)

    def test_notification_receipts_persist_and_native_fallback_only_once(self):
        self.call('settings', settings={'daily': True, 'before_minutes': 5})
        self.assertFalse(self.book.tick(None))
        self.now += 360
        alert, = self.book.tick(None)
        with patch('electron_bridge.native_toast', return_value=True) as toast:
            self.engine._calendar_alert(*alert)
            toast.assert_called_once_with(*alert)
            toast.return_value = False
            self.engine._calendar_alert(*alert)
        self.assertEqual([x.args[0]['event'] for x in self.send.call_args_list],
                         ['calendar_settings', 'calendar_alert'])
        self.reload()
        self.assertFalse(self.book.tick(None))
        self.assertFalse(self.book.tick(None))
        self.assertTrue(json.loads(self.file.read_text(encoding='utf8'))['sent'])
