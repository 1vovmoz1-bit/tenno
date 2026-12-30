"""Read-only selection and planner-backed stock in the game desk."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from activity import MarketWhisper
from tests.market import test_market_stock as stock
from tests.trade import test_trade_desk as desk


class DeskSelectionTests(TestCase):
    setUp = desk.DeskTests.setUp
    load = stock.MarketStockTests.load
    reserve = stock.MarketStockTests.reserve

    def view(self, request=None, **args):
        if request:
            args['id'] = self.engine.desk.receive(request)['id']
        return self.engine.dispatch('desk_view', args)

    def test_only_localized_public_fields_one_calculation_and_no_network(self):
        self.order.update(user={'id': 'private'}, token='secret', tags=['raw'])
        self.engine.orders += [dict(self.order), dict(self.order, id='other', rank=3),
                               dict(self.order, id='opposite', type='buy')]
        before = deepcopy(self.engine.orders)
        with patch.object(self.engine, '_sale_stock', wraps=self.engine._sale_stock) as planner:
            data = self.view(desk.buy('Intensify (R0)'))
        self.assertEqual(data['candidates'], ['mine'])
        self.assertEqual(data['selected'], 'mine')
        self.assertEqual(data['reason'], '')
        self.assertEqual([o['id'] for o in data['orders']], ['mine', 'other', 'opposite'])
        self.assertEqual(data['orders'][0]['display_name'], 'Усиление')
        self.assertFalse({'user', 'token', 'tags', 'aliases'} & data['orders'][0].keys())
        self.assertEqual(self.engine.orders, before)
        self.assertEqual(self.engine.trade.method_calls, [])
        self.assertEqual(planner.call_count, 1)

    def test_no_guessing_from_partial_name_alias_or_unknown_side(self):
        for req in (desk.buy('Усил (R0)'), desk.buy('Power (R0)'), MarketWhisper('Nova', 'Усиление')):
            with self.subTest(req=req):
                data = self.view(req)
                self.assertFalse(data['selected'])
                self.assertEqual(data['candidates'], [])
                self.assertTrue(data['reason'])

    def test_item_id_takes_precedence_over_name_and_disambiguates(self):
        self.engine.orders.append(dict(self.order, id='other', itemId='item2'))
        self.engine.catalog.append(dict(id='item2', name_ru='Усиление'))
        data = self.view(desk.buy())
        self.assertEqual(data['candidates'], ['mine', 'other'])
        self.assertFalse(data['selected'])
        self.assertTrue(data['reason'])
        row = self.engine.desk.rows[0]
        row['itemId'] = 'item2'
        self.assertEqual(self.view()['selected'], 'other')
        row['itemId'] = 'missing'
        self.assertFalse(self.view()['candidates'])

    def test_variants_need_explicit_confirmation_when_incomplete(self):
        self.order.update(charges=2, subtype='Test')
        self.engine.orders.append(dict(self.order, id='second', rank=2))
        req = MarketWhisper('Nova', 'Усиление', 12, 1, 'buy', 0, None, 'test')
        data = self.view(req)
        self.assertEqual(data['candidates'], ['mine'])
        self.assertFalse(data['selected'])
        self.assertTrue(data['reason'])
        self.assertEqual(self.view(order_id='mine')['selected'], 'mine')
        exact = MarketWhisper('Nova', 'Усиление', 12, 1, 'buy', 0, 2, 'test')
        self.assertEqual(self.view(exact)['selected'], 'mine')
        wrong = MarketWhisper('Nova', 'Усиление', 12, 1, 'buy', 0, 1, 'test')
        self.assertFalse(self.view(wrong)['candidates'])
        self.assertFalse(self.view(desk.buy('Усиление'))['selected'])

    def test_price_warning_uses_lots_and_seller_selects_own_buy_only(self):
        self.engine.orders.append(dict(self.order, id='purchase', type='buy', perTrade=2,
                                       platinum=24, quantity=6))
        req = MarketWhisper('Nova', 'Усиление', 12, 2, 'sell', 0)
        data = self.view(req)
        self.assertEqual(data['candidates'], ['purchase'])
        self.assertEqual(data['selected'], 'purchase')
        self.assertFalse(data['reason'])
        self.assertEqual(data['stock']['available'], 7)
        self.assertFalse(data['check']['matched'])
        self.engine.orders[-1]['platinum'] = 26
        self.assertIn('26', self.view()['reason'])

    def test_manual_select_without_message_and_disappearing_order(self):
        self.view(desk.buy())
        data = self.view(manual=True, order_id='mine')
        self.assertIsNone(data['id'])
        self.assertIsNone(data['check'])
        self.assertEqual(data['selected'], 'mine')
        self.assertFalse(data['candidates'])
        stale = self.view(order_id='gone')
        self.assertFalse(stale['selected'])
        self.assertTrue(stale['reason'])
        self.engine.trade.connected = False
        data = self.view(manual=True, order_id='mine')
        self.assertEqual(data['orders'], [])
        self.assertFalse(data['selected'])

    def test_reserved_and_available_per_rank_without_double_charging(self):
        self.load(stock.mod('a', 4), stock.mod('b', 6), stock.mod('c', 5, rank=1))
        self.reserve('a', manual=1)
        self.reserve('b', craft=2)
        self.reserve('c', manual=5)
        hidden = dict(self.order, id='hidden', visible=False, quantity=2)
        self.engine.orders.extend([hidden, dict(hidden)])
        data = self.view(desk.buy())
        self.assertFalse(data['selected'])
        self.assertEqual(data['candidates'], ['mine', 'hidden'])
        data = self.view(order_id='mine')
        self.assertEqual(data['stock']['available'], 5)
        self.assertEqual(data['stock']['reserved'], 3)
        self.engine._sales_dirty = True
        data = self.view(order_id='mine')
        self.assertIsNone(data['stock']['available'])
        self.assertIsNone(data['stock']['reserved'])
        self.assertTrue(data['stock']['reason'])

    def test_known_zero_and_conflicting_duplicates(self):
        self.reserve('mod', manual=10)
        data = self.view(desk.buy())
        self.assertEqual(data['stock']['available'], 0)
        self.assertEqual(data['stock']['reserved'], 10)
        self.assertFalse(data['check']['matched'])
        self.engine.orders.append(dict(self.order, quantity=4))
        data = self.view()
        self.assertFalse(data['selected'])
        self.assertFalse(data['orders'])
        self.assertTrue(data['reason'])

    def test_explicit_rank_zero_can_match_omitted_wfm_zero_but_not_unknown_stars(self):
        self.order.pop('rank')
        self.reserve('mod', manual=2)
        data = self.view(desk.buy())
        self.assertEqual(data['selected'], 'mine')
        self.assertEqual(data['stock']['available'], 8)
        self.assertEqual(data['stock']['reserved'], 2)
        self.order['amberStars'] = 1
        data = self.view()
        self.assertEqual(data['candidates'], ['mine'])
        self.assertFalse(data['selected'])
        self.assertIsNone(self.view(order_id='mine')['stock']['available'])

    def test_prime_set_counts_reserved_sets_and_component_commitments_once(self):
        parts = [stock.Item(key, 'MiscItems', '/Lotus/' + key, 5, slug=key,
                            market_id=key, tradable=True) for key in ('barrel', 'receiver')]
        self.load(*parts)
        root = dict(id='item', slug='example_prime_set', tradable=True, setRoot=True,
                    setParts=[i.market_id for i in parts])
        self.engine.catalog = [dict(id=i.market_id, slug=i.slug, gameRef=i.game_ref,
                                    quantityInSet=1, tradable=True) for i in parts] + [root]
        self.engine._sale_stock([], {'set': {'slug': root['slug'], 'quantity': 1}})
        self.reserve('barrel', craft=1)
        self.order.pop('rank')
        self.engine.orders.append(stock.order('part', 1, itemId='barrel'))
        data = self.view(order_id='mine')
        self.assertEqual(data['stock']['available'], 2)
        self.assertEqual(data['stock']['reserved'], 1)
