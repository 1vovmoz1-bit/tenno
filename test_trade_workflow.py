"""Desk -> real engine/session journal -> in-memory WFM. No live writes."""
import time
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

import test_market_orders as market
import test_market_stock as stock
import test_trade_desk as desk
from trade_center import TradeExchange, TradeJournal
from wfm_trade import WFMTradeClient


class WorkflowTests(TestCase):
    load = stock.MarketStockTests.load
    reserve = stock.MarketStockTests.reserve

    def setUp(self):
        desk.DeskTests.setUp(self)
        self.market = market.MockMarket()
        self.engine.trade = WFMTradeClient(self.market)
        self.engine.trade.connect_with_token('offline-test')
        self.engine.sessions.journal = self.engine.journal = TradeJournal(self.directory / 'history.json')
        self.order.update(quantity=5)
        self.market.orders = {'mine': self.order.copy(), 'other': dict(self.order, id='other', rank=3)}
        self.engine.orders = self.engine.trade.my_orders()
        self.events = self.enterContext(patch('electron_bridge.send'))
        self.whisper = replace(desk.buy(), event_id='line-1')
        self.engine._incoming(self.whisper)
        self.view = self.engine.dispatch('desk_view', {})
        self.args = dict(action='close', id='mine', inquiry=self.view['id'], expected=self.view['orders'][0],
                         actual_total=24, quantity=2)
        self.game = TradeExchange('exchange', 'Nova_Orion', (('Intensify (R0)', 2),), (), 0, 24,
                                  time.time(), event_id='success-42')

    def review(self, **args):
        return self.engine.dispatch('desk_preview', self.args | args)

    confirm = market.MarketOrdersTests.confirm

    def history(self):
        return [r['event'] for r in self.engine.journal.entries]

    def test_partial_then_repeated_log_and_ticket(self):
        self.assertEqual(self.view['selected'], 'mine')
        self.assertEqual(self.history(), ['inquiry'])
        self.assertEqual(self.market.writes, [])
        self.engine._record_game(self.game)
        row = self.engine.desk.rows[0]
        self.assertEqual(row['exchange'], 'success-42')
        review = self.review(exchange=row['exchange'])
        self.assertIn('останется 3', review['summary'])
        self.assertEqual(self.market.writes, [])
        with patch.object(self.engine,'_invalidate_sales') as invalidate:
            self.assertTrue(self.confirm(review)['mutation_confirmed'])
            self.engine._record_game(self.game)
            invalidate.assert_not_called()
        self.engine._incoming(self.whisper)
        with self.assertRaises(ValueError):
            self.confirm(review)
        with self.assertRaises(ValueError):
            self.review(exchange=row['exchange'], expected=self.market.orders['mine'])
        self.assertEqual(self.history(), ['inquiry', 'game_trade', 'wfm_changed'])
        self.assertEqual(self.market.writes, [('POST', '/order/mine/close', {'quantity': 2})])
        self.assertEqual(self.engine.orders[0]['quantity'], 3)
        self.assertEqual(self.engine.orders[1]['quantity'], 5)
        self.assertEqual(self.engine.items[0].quantity, 10)
        self.assertEqual(row['status'], 'done')

    def test_full_with_actual_total_before_log(self):
        result = self.confirm(self.review(quantity=5, actual_total=55))
        self.assertTrue(result['mutation_confirmed'])
        self.assertNotIn('mine', self.market.orders)
        self.assertEqual(self.history(), ['inquiry','wfm_changed'])
        self.assertEqual(self.engine.journal.entries[-1]['price'], 55)
        self.engine._record_game(replace(self.game, received_platinum=55, offered=(('Усиление (R0)',5),)))
        self.assertEqual(self.history().count('game_trade'), 1)
        self.assertEqual(len(self.market.writes), 1)

    def test_timeout_once_even_if_applied(self):
        self.market.fault = 'timeout after applying'
        review = self.review()
        self.assertTrue(self.confirm(review)['uncertain'])
        with self.assertRaises(ValueError):
            self.confirm(review)
        self.assertTrue(self.engine.desk.rows[0]['uncertain'])
        self.assertEqual(len(self.market.writes), 1)
        self.assertEqual(self.history(), ['inquiry'])

    def test_changed_order_or_stock_aborts(self):
        self.market.orders['mine']['rank'] = 1
        with self.assertRaises(ValueError):
            self.review()
        self.market.orders['mine']['rank'] = 0
        review = self.review()
        self.reserve('mod', manual=9)
        with self.assertRaises(ValueError):
            self.confirm(review)
        self.assertFalse(self.market.writes)

    def test_update_delete_without_sale(self):
        self.engine.market_catalog.resolve = lambda _: dict(item_id='item',tradable=True,stale=False,max_rank=5)
        self.confirm(self.review(action='update',quantity=3,platinum=12))
        self.confirm(self.review(action='delete',expected=self.market.orders['mine'].copy()))
        self.assertEqual([x[0] for x in self.market.writes], ['PATCH','DELETE'])
        self.assertNotIn('game_trade', self.history())
