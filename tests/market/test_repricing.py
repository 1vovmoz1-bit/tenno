"""Repricing derives projections from the real read-only adapters, with no HTTP."""
from copy import deepcopy
from datetime import datetime, timezone
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from market_catalog import MarketCatalog
from market_history import MarketHistory
from order_market import PublicOrderMarket
from repricing import recommend
from tests.market.test_market_catalog import offer


NOW = 1_750_000_000


class RepricingTests(unittest.TestCase):
    def setUp(self):
        self.order = dict(id='own', itemId='part', type='sell', quantity=6, perTrade=2,
                          platinum=66, visible=True)
        offers = [offer(side, price, side + str(i)) for side, prices in
                  (('sell', (20, 21, 22)), ('buy', (14, 13, 12))) for i, price in enumerate(prices)]
        engine = SimpleNamespace(lock=threading.Lock(), trade=SimpleNamespace(username='me'),
                                 public_order_market=PublicOrderMarket(clock=lambda: NOW,
                                                                       loader=lambda _: {'data': offers}))
        item = dict(item_id='part', slug='part', stale=False, tradable=True, bulk=True, subtype=None, subtypes=[])
        for field in ('rank', 'charges', 'amber_stars', 'cyan_stars'):
            item[field] = item['max_' + field] = None
        catalog = MarketCatalog(engine)
        catalog.resolve = Mock(return_value=item)
        rows = [dict(datetime=datetime.fromtimestamp(NOW - i * 86400, timezone.utc).isoformat(),
                     volume=4, median=18) for i in range(5)]
        adapter = MarketHistory(catalog)
        adapter.statistics = Mock(return_value=(NOW, {'payload': {'statistics_closed': {'90days': rows}}}, False))
        with patch('market_history.time.time', return_value=NOW):
            self.history, self.book = adapter.read_with_book({'item_id': 'part'})
        self.week = self.history['history']['windows']['7d']

    def preview(self, **kwargs):
        return recommend(self.order, self.book, self.history, now=NOW, own_name='me', **kwargs)

    def assert_blocked(self, result):
        self.assertEqual(result['action'], 'blocked')
        self.assertFalse(result['eligible'])
        self.assertTrue(result['reason'])
        for field in ('proposed_price', 'expected', 'expected_profit'):
            self.assertIsNone(result[field])

    def test_sell_lot_known_unknown_and_zero_cost_no_factual_income(self):
        before = deepcopy((self.order, self.book, self.history))
        result = self.preview()
        self.assertTrue(result['eligible'])
        self.assertEqual((result['action'], result['old_price'], result['proposed_price']), ('lower', 66, 40))
        self.assertEqual((result['threshold'], result['expected'], result['expected_profit']), (36, 40, None))
        self.assertEqual(self.preview(unit_cost=0)['expected_profit'], 40)
        protected = self.preview(unit_cost=19.99, min_profit=2)
        self.assertEqual((protected['threshold'], protected['expected'], protected['expected_profit']),
                         (44, 44, 4.02))
        self.assertEqual((self.order, self.book, self.history), before)

    def test_buy_expense_below_history_and_ask(self):
        self.order.update(type='buy', platinum=10)
        result = self.preview(unit_cost=100)
        self.assertEqual((result['action'], result['expected'], result['threshold']), ('raise', 28, 35))
        self.assertIsNone(result['expected_profit'])
        self.week['median'] = 12.5
        self.assertEqual(self.preview()['proposed_price'], 24)
        self.week['median'] = 18
        self.book['sellers'][0]['platinum'] = 14
        self.assertEqual(self.preview()['proposed_price'], 27)
        self.week['median'] = 0.5
        self.assert_blocked(self.preview())

    def test_no_rounding_under_cost_or_over_buy_limit(self):
        self.order.update(perTrade=3, platinum=12)
        self.book['sellers'][0].update(platinum=119, per_trade=6)
        result = self.preview(unit_cost=19.9, min_profit=0.1)
        self.assertEqual((result['threshold'], result['proposed_price']), (60, 60))
        self.order.update(type='buy', perTrade=2)
        self.book['buyers'][0].update(platinum=43, per_trade=3)
        self.assertEqual(self.preview()['proposed_price'], 28)

    def test_unchanged_target_has_no_action(self):
        self.order.update(perTrade=None, platinum=20)
        held = self.preview()
        self.assertEqual(held['action'], 'hold')
        self.assertFalse(held['eligible'])
        self.assertIsNone(held['proposed_price'])
        self.assertIsNone(held['expected'])

    def test_own_offline_repeats_and_other_variants_do_not_add_evidence(self):
        sellers = self.book['sellers']
        first = sellers.pop(0)
        sellers.extend([dict(first, name='ME'), dict(first, slug='me'), dict(first, status='offline'),
                        dict(first, slug='SeLl1'), dict(first, rank=0), dict(first, charges=3),
                        dict(first, subtype='intact'), dict(first, cyan_stars=0), dict(first, amber_stars=1),
                        dict(first, slug='', name='Игрок WFM'), dict(first, quantity=1, per_trade=2)])
        self.assert_blocked(self.preview())
        sellers.append(first)
        self.assertEqual(self.preview()['proposed_price'], 40)

    def test_connected_account_without_profile_slug_cannot_exclude_own_quotes(self):
        self.assert_blocked(recommend(self.order, self.book, self.history, now=NOW, own_name=' '))

    def test_single_low_ask_or_high_bid_does_not_drive_target(self):
        for side, rows, outlier, expected in [('sell', 'sellers', 1, 40), ('buy', 'buyers', 100, 28)]:
            with self.subTest(side), patch.dict(self.book, {rows: self.book[rows].copy()}):
                self.order['type'] = side
                quotes = self.book[rows]
                quotes.append(dict(quotes[0], slug='outlier', platinum=outlier))
                result = self.preview()
                self.assertEqual(result['proposed_price'], expected)
                self.assertIn('исключена', result['reason'])
                del quotes[0]
                self.assert_blocked(self.preview())

    def test_conflicting_opposite_quote_must_not_determine_price(self):
        for side, rows, outlier in [('sell', 'buyers', 100), ('buy', 'sellers', 1)]:
            with self.subTest(side), patch.dict(self.book[rows][0], platinum=outlier):
                self.order['type'] = side
                self.assert_blocked(self.preview())

    def test_stale_snapshot_future_time_or_old_history_points(self):
        for source in (self.book, self.history['history']):
            for key, value in (('stale', True), ('checked', NOW + 1), ('checked', NOW - source['ttl']),
                               ('ttl', None)):
                with self.subTest(key=key, value=value):
                    with patch.dict(source, {key: value}):
                        self.assert_blocked(self.preview())
        for key, value in (('last', NOW - 48 * 3600 - 1), ('last', NOW + 1), ('coverage', 2),
                           ('liquidity', 1.99), ('liquidity', float('nan')), ('median', 0)):
            with self.subTest(key=key, value=value), patch.dict(self.week, {key: value}):
                self.assert_blocked(self.preview())
        self.history['history'] = None
        self.assert_blocked(self.preview())

    def test_exact_variant_and_identity_are_required_in_both_sources(self):
        for source in (self.book, self.history):
            for key, value in (('stale', True), ('item_id', 'other'), ('slug', 'other')):
                with patch.dict(source['item'], {key: value}):
                    self.assert_blocked(self.preview())
            with patch.dict(source['variant'], rank=0):
                self.assert_blocked(self.preview())
        with patch.dict(self.history, complete=False):
            self.assert_blocked(self.preview())
        self.order.update(rank=0, charges=3, subtype='intact', amberStars=0, cyanStars=1)
        variant = dict(rank=0, charges=3, subtype='intact', amber_stars=0, cyan_stars=1)
        self.book['item'].update(subtypes=['intact'], max_rank=5, max_charges=3,
                                 max_amber_stars=2, max_cyan_stars=1)
        self.history['variant'].update(variant)
        self.book['variant'].update(variant)
        for row in self.book['sellers']:
            row.update(variant)
        self.assertTrue(self.preview()['eligible'])
        for key, value in (('rank', None), ('charges', 0), ('subtype', 'radiant'),
                           ('amberStars', False), ('cyanStars', 0)):
            with patch.dict(self.order, {key: value}):
                self.assert_blocked(self.preview())

    def test_invalid_order_or_bad_cost_blocks_action(self):
        for field, value in [('type', 'unknown'), ('quantity', 3), ('perTrade', True),
                             ('perTrade', 0), ('platinum', 0), ('platinum', 900001)]:
            with patch.dict(self.order, {field: value}):
                self.assert_blocked(self.preview())
        for cost in [-1, True, float('nan'), 900001, 900000]:
            self.assert_blocked(self.preview(unit_cost=cost))
        self.assert_blocked(self.preview(min_profit=1))

    def test_stable_market_evidence_excludes_fetch_time(self):
        first = self.preview()
        self.book['checked'] -= 1
        self.history['history']['checked'] -= 1
        self.book['sellers'].reverse()
        self.assertEqual(self.preview(), first)
        self.week['liquidity'] += 1
        self.assertNotEqual(self.preview(), first)
