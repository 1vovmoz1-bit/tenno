"""Desk -> real engine/session journal -> in-memory WFM. No live writes."""
import time
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from tests.market import test_market_orders as market
from tests.market import test_market_stock as stock
from tests.trade import test_trade_desk as desk
from trade_center import TradeExchange, TradeJournal, compatible_order
from trade_analytics import personal_report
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

    def test_game_sale_notifies_inventory_of_sale_block_without_waiting_for_orders(self):
        self.assertFalse(self.engine.state()['sell_block_reason'])
        self.engine._record_game(self.game)
        event, = [c.args[0]['value'] for c in self.events.call_args_list if c.args[0]['event'] == 'game_trade']
        self.assertTrue(self.engine.state()['sell_block_reason'])
        self.assertEqual(event.get('sell_block_reason'), self.engine.state()['sell_block_reason'])
        self.assertEqual(self.market.writes, [])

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

    def main_args(self, game):
        """Actual main-window event pair -> orderAction('close', evidence) request."""
        self.engine.auto = True
        self.events.reset_mock()
        self.engine._record_game(game)
        events = [call.args[0] for call in self.events.call_args_list]
        evidence, = [e['value'] for e in events if e['event'] == 'game_trade']
        suggestion, = [e['value'] for e in events if e['event'] == 'order_close_suggested']
        self.assertEqual(evidence['order_id'], suggestion['id'])
        return dict(action='close', id=suggestion['id'], quantity=suggestion['quantity'],
                    actual_total=evidence['price'], exchange=evidence['exchange'])

    def test_main_uncertain_shared_inquiries_guard_event_across_restart(self):
        # Two inquiries for the same item/player cannot identify an individual row.
        self.engine._incoming(replace(self.whisper, event_id='other-inquiry'))
        args = self.main_args(self.game)
        self.assertFalse(any(row.get('exchange') for row in self.engine.desk.rows))
        preview = self.engine.dispatch('market_preview', args)
        self.market.fault = 'timeout after applying'
        self.assertTrue(self.confirm(preview)['uncertain'])
        self.assertEqual(self.market.orders['mine']['quantity'], 3)
        self.assertEqual(len(self.market.writes), 1)
        self.market.fault = None
        self.engine.sessions.journal = self.engine.journal = TradeJournal(self.directory / 'history.json')
        self.engine.desk.rows.clear()
        with self.assertRaises(ValueError):
            self.confirm(preview)
        with self.assertRaises(ValueError):
            self.engine.dispatch('market_preview', args)
        self.engine._record_game(self.game)
        self.assertEqual(len(self.market.writes), 1)
        self.assertEqual(self.history().count('game_trade'), 1)
        self.assertNotIn('wfm_changed', self.history())
        self.assertEqual(personal_report(self.engine.journal.entries)['revenue'], 24)

        new = self.main_args(replace(self.game, event_id='second-real-exchange'))
        self.assertTrue(self.confirm(self.engine.dispatch('market_preview', new))['mutation_confirmed'])
        self.assertEqual(self.market.orders['mine']['quantity'], 1)
        self.assertEqual(self.market.writes, [('POST', '/order/mine/close', {'quantity': 2})] * 2)
        self.assertEqual(personal_report(self.engine.journal.entries)['revenue'], 48)

    def test_main_changed_quantity_or_failed_durable_guard_never_posts(self):
        args = self.main_args(self.game)
        preview = self.engine.dispatch('market_preview', args)
        self.market.orders['mine']['quantity'] = 1
        with self.assertRaises(ValueError):
            self.confirm(preview)
        self.assertFalse(self.market.writes)
        self.market.orders['mine']['quantity'] = 5
        preview = self.engine.dispatch('market_preview', args)
        with patch.object(self.engine.journal, '_save_locked', side_effect=OSError('disk offline')):
            with self.assertRaisesRegex(ValueError, 'Запрос не отправлен'):
                self.confirm(preview)
        self.assertFalse(self.market.writes)
        self.assertNotIn('wfm_close_attempt', self.engine.journal.entries[-1])

    def test_missing_listing_rank_never_accepts_positive_game_rank(self):
        self.engine.auto = True
        self.market.orders.pop('other')
        order = self.market.orders['mine']
        order.pop('rank')
        self.engine.orders = self.engine.trade.my_orders()
        self.engine._record_game(replace(self.game, offered=(('Intensify (R3)', 2),)))
        self.assertFalse(any(c.args[0]['event'] == 'order_close_suggested'
                             for c in self.events.call_args_list))
        recorded = next(r for r in self.engine.journal.entries if r['event'] == 'game_trade')
        self.assertFalse(recorded['order_id'])
        with self.assertRaises(ValueError):
            self.engine.dispatch('market_preview', dict(action='close', id='mine', quantity=2,
                                 actual_total=24, exchange=recorded['event_id']))
        self.assertFalse(self.market.writes)
        self.assertEqual(compatible_order(self.game, order, ['Intensify']), 2)  # explicit R0
        plain = replace(self.game, offered=(('Intensify', 2),))
        self.assertEqual(compatible_order(plain, order, ['Intensify']), 2)  # genuinely unranked
        self.assertIsNone(compatible_order(self.game, dict(order, charges=1), ['Intensify']))

    def test_manual_choice_never_overrides_an_explicit_recorded_rank(self):
        self.market.orders.pop('other')
        self.engine.orders = self.engine.trade.my_orders()
        # A player whose inquiry omitted the rank gets a manual choice. The
        # actual item was R3: this cannot close the selected R0 listing.
        self.engine.desk.rows[0]['rank'] = None
        self.engine._record_game(replace(self.game, offered=(('Усиление (R3)', 2),)))
        self.assertEqual(self.engine.desk.rows[0]['exchange'], self.game.event_id)
        with self.assertRaises(ValueError):
            self.review(exchange=self.game.event_id)
        self.assertFalse(self.market.writes)

    def test_exchange_keeps_id_even_when_a_similar_listing_appears(self):
        self.engine._record_game(self.game)
        self.engine.orders.append(dict(self.order, id='later'))
        self.assertEqual(self.engine.desk.view({})['selected'], 'mine')
        self.engine.orders = [o for o in self.engine.orders if o['id'] != 'mine']
        self.assertFalse(self.engine.desk.view({'order_id': 'later'})['selected'])
        self.assertFalse(self.market.writes)

    def test_mismatch_needs_manual_choice_and_review(self):
        self.engine._record_game(replace(self.game, received_platinum=22))
        view = self.engine.desk.view({})
        self.assertFalse(view['selected'])
        self.assertEqual(view['candidates'], ['mine'])
        review = self.review(exchange=self.game.event_id, actual_total=22)
        self.assertIn('24 пл.', review['summary'])
        self.assertIn('22 пл.', review['summary'])
        self.assertFalse(self.market.writes)

    def test_mixed_trade_cannot_be_manually_bound_to_a_pure_wfm_sale(self):
        mixed = replace(self.game, received=(('Different item',1),))
        self.engine._record_game(mixed)
        request = self.engine.desk.rows[0]
        self.assertFalse(request.get('exchange'))
        value, = [c.args[0]['value'] for c in self.events.call_args_list if c.args[0]['event']=='game_trade']
        self.assertIsNone(value['quick_order'])
        # Even a stale/misbound request cannot launder the mixed exchange.
        self.engine.desk.record_exchange(request, mixed.event_id, 'mine', 0, 2, 24)
        with self.assertRaises(ValueError):
            self.review(exchange=mixed.event_id)
        self.assertFalse(self.market.writes)

    def test_inline_review_payload_never_mutates_on_receipt(self):
        args = self.main_args(self.game)
        value, = [c.args[0]['value'] for c in self.events.call_args_list if c.args[0]['event']=='game_trade']
        self.assertEqual(value['offered'],list(self.game.offered))
        self.assertEqual(value['received_platinum'],24)
        review = self.engine.dispatch('market_preview',dict(args,desk=True,expected=value['quick_order']))
        self.assertIn('останется 3',review['summary'])
        self.assertEqual(self.market.writes,[])
