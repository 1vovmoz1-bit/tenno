"""Public terminal reads must not weaken private order checks."""
from pathlib import Path
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import core
from market_catalog import MarketCatalog
from market_orders import MarketOrders
from order_market import PublicOrderMarket


class TerminalRequests(unittest.TestCase):
    def setUp(self):
        cache = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(core, 'CACHE_DIR', Path(cache)))
        rows = [dict(id=key, slug=key, tradable=True) for key in ('part', 'mod', 'relic')]
        self.items = {row['id']: row for row in rows}
        self.details = self.enterContext(patch.object(
            core, 'request_json', side_effect=lambda url: {'data': self.items[url.split('/')[-1]]}))
        self.offers = Mock(return_value={'data': []})
        self.orders = Mock(return_value=[])
        trade = SimpleNamespace(connected=True, username='me', session_revision=1,
                                my_orders=self.orders, order_lock=threading.RLock)
        engine = SimpleNamespace(catalog=rows, market_by_id=self.items, metadata={},
                                 lock=threading.RLock(), _sales_lock=threading.RLock(),
                                 trade=trade, _catalog_stamp=(time.time_ns(), 1, 1),
                                 public_order_market=PublicOrderMarket(loader=self.offers))
        engine.market_catalog = MarketCatalog(engine)
        self.terminal = MarketOrders(engine)

    def test_buy_refresh_then_sell(self):
        for key in self.items:
            result = self.terminal.book(dict(item_id=key, include_stock=False))
            self.assertIsNone(result['available'])
        self.assertEqual((self.details.call_count, self.offers.call_count, self.orders.call_count), (3, 3, 0))
        self.terminal.book(dict(item_id='part', include_stock=False, force=True))
        self.assertEqual((self.details.call_count, self.offers.call_count, self.orders.call_count), (3, 4, 0))
        with patch('market_orders.sell_capacity', return_value=(2, '')):
            result = self.terminal.book(dict(item_id='part', include_stock=True))
        self.assertEqual(result['available'], 2)
        self.assertEqual((self.details.call_count, self.offers.call_count, self.orders.call_count), (3, 4, 1))

    def test_unverified_stock_is_not_a_confirmed_zero_in_the_public_book(self):
        engine = self.terminal.engine
        engine._restored_inventory, engine.snapshot = True, None
        result = self.terminal.book(dict(item_id='part', include_stock=True))
        self.assertIsNone(result['available'])
        self.assertIn('снимок', result['stock_reason'])
        from market_stock import sell_capacity
        self.assertEqual(sell_capacity(engine, 'part', {}, [])[0], 0)  # Write limit is unchanged.

    def test_refresh_retries_invalid_and_expired_metadata(self):
        args = dict(item_id='mod', include_stock=False, force=True)
        self.items['mod']['maxRank'] = 'bad'
        self.assertTrue(self.terminal.book(args)['item']['stale'])
        self.items['mod']['maxRank'] = 5
        self.assertFalse(self.terminal.book(args)['item']['stale'])
        self.details.side_effect = OSError('offline')
        with patch('time.time', return_value=time.time() + core.DETAILS_TTL + 1):
            expired = self.terminal.book(args)
        self.assertTrue(expired['item']['stale'])
        self.assertEqual(self.details.call_count, 3)

    def test_browsing_flag_cannot_skip_preview_or_confirmation_checks(self):
        args = dict(item_id='part', include_stock=False, action='create', type='buy',
                    platinum=12, quantity=1, visible=True)
        preview = self.terminal.preview(args)
        self.orders.assert_called_once_with()
        self.orders.return_value = [dict(itemId='part', type='buy', visible=False)]
        with self.assertRaisesRegex(ValueError, 'скрытые'):
            self.terminal.confirm(dict(confirmed=True, ticket=preview['ticket']))
        self.assertEqual(self.orders.call_count, 2)

    def test_invalid_flag_rejected_before_io(self):
        for value in (0, 1, 'false', None):
            with self.assertRaises(ValueError):
                self.terminal.book(dict(item_id='part', include_stock=value))
        self.details.assert_not_called()
        self.offers.assert_not_called()
        self.orders.assert_not_called()
