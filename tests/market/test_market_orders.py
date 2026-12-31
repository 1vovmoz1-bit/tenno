"""Terminal IPC through the real engine and WFM client, using only an in-memory market."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier
import time
import tempfile
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from core import Item, Snapshot
from market_catalog import MarketCatalog
from order_market import PublicOrderMarket
from electron_bridge import Engine
from wfm_trade import MarketAuthError, V2_API, WFMTradeClient


class MockMarket:
    def __init__(self):
        self.orders = {}
        self.calls = []
        self.fault = ''

    def __call__(self, method, url, headers, body=None):
        path = url.removeprefix(V2_API)
        self.calls.append((method, path, body))
        if method == 'GET' and path == '/me':
            data = {'id': 'account', 'slug': 'test_account'}
        elif method == 'GET' and path == '/orders/my':
            if self.fault == 'verification unavailable':
                raise TimeoutError('offline test')
            data = [order.copy() for order in self.orders.values()]
        else:
            if self.fault == 'timeout before applying':
                raise TimeoutError('offline test')
            if (method, path) == ('POST', '/order'):
                oid = f'new_{len(self.calls)}'
                data = self.orders[oid] = {**body, 'id': oid}
            else:
                parts = path.strip('/').split('/')
                assert parts[0] == 'order'
                oid = parts[1]
                current = self.orders[oid]
                if method == 'POST' and parts[2:] == ['close']:
                    current['quantity'] -= body['quantity']
                    if current['quantity'] == 0:
                        del self.orders[oid]
                    data = {} if self.fault == 'missing transaction id' else {
                        'id': 'transaction', 'type': current['type'], 'originId': oid, 'quantity': body['quantity']}
                    if self.fault == 'other transaction':
                        data['originId'] = 'another-order'
                elif method == 'DELETE' and len(parts) == 2:
                    del self.orders[oid]
                    data = current.copy()
                elif method == 'PATCH' and len(parts) == 2:
                    current.update(body)
                    data = current.copy()
                else:
                    raise AssertionError((method, path))
            if self.fault == 'timeout after applying':
                raise TimeoutError('offline test')
            if self.fault == 'fail subsequent GET':
                self.fault = 'verification unavailable'
        return 200, {}, {'data': data}

    @property
    def writes(self):
        return [call for call in self.calls if call[0] != 'GET']


class MarketOrdersTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        cache = patch('electron_bridge.CACHE_DIR', self.folder)
        public_cache = patch('core.CACHE_DIR', self.folder)
        public_cache.start()
        self.addCleanup(public_cache.stop)
        cache.start()
        self.addCleanup(cache.stop)
        with (patch('electron_bridge.threading.Thread.start'), patch('electron_bridge.TradeJournal'),
              patch('electron_bridge.CostBasis'), patch('electron_bridge.load_last_snapshot', return_value=None)):
            self.engine = Engine()
        self.addCleanup(self.engine.pool.shutdown)
        self.market = MockMarket()
        self.engine.trade = WFMTradeClient(self.market)
        self.engine.trade.connect_with_token('offline-session')
        self.details = dict(item_id='part', name='Prime Part', bulk=False, tradable=True, stale=False)
        self.book = dict(item=self.details, checked=time.time(), stale=False, ttl=30, buyers=[], sellers=[])
        self.engine.market_catalog.book = Mock(return_value=self.book)
        self.engine.market_catalog.resolve = Mock(return_value=self.details)
        self.market.calls.clear()

    def inventory(self, quantity):
        item = Item('part_key', 'Recipes', '/Lotus/Types/Recipes/Example', quantity,
                    slug='prime_part', name='Prime Part', market_id='part', tradable=True)
        self.engine.items = [item]
        self.engine.snapshot = Snapshot(None, None, datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC'),
                                        self.engine.items, 1, fingerprint='fresh')
        self.reserve(item.key, keep_last=True)
        return item

    def reserve(self, key, *, keep_last=False, manual=0, craft=0, mastery=0):
        self.engine._sale_stock([], {'item': dict(key=key, keep_last=keep_last, manual=manual,
                                                   craft=craft, mastery=mastery)})

    def test_sell_expiring_after_preview_blocks_create_edit_and_reactivation(self):
        for action in ('create', 'update', 'visibility'):
            with self.subTest(action=action):
                self.market.orders.clear()
                self.inventory(10)
                if action == 'create':
                    review = self.create('sell')
                else:
                    self.listed(side='sell', visible=action != 'visibility')
                    review = self.preview(action, id='mine', quantity=6, platinum=11, visible=True)
                self.engine.snapshot.synced_utc = (datetime.now(timezone.utc) - timedelta(hours=25)).strftime('%Y-%m-%d %H:%M UTC')
                with self.assertRaisesRegex(ValueError, '24 часа'):
                    self.confirm(review)
                self.assertEqual(self.market.writes, [])

    def test_inventory_sale_cannot_borrow_another_stacks_free_copies(self):
        from dataclasses import replace
        selected = self.inventory(2)
        self.engine.items.append(replace(selected, key='other', quantity=5))
        # A terminal sale can draw from all identical stacks. Choosing an inventory
        # row explicitly must honor that row's last-copy and craft reservations.
        self.assertEqual(self.create('sell', quantity=6)['available'], 6)
        with self.assertRaisesRegex(ValueError, 'Лимит SELL'):
            self.create('sell', key=selected.key, quantity=2)
        review = self.create('sell', key=selected.key, quantity=1)
        self.assertEqual(review['available'], 1)
        self.reserve(selected.key, craft=2)
        with self.assertRaisesRegex(ValueError, 'Лимит SELL'):
            self.confirm(review)
        self.assertEqual(self.market.writes, [])
        self.assertEqual(self.create('sell', key='other', quantity=5)['available'], 5)

    def test_stage_one_reserve_saved_between_review_and_confirmation_blocks_post(self):
        item = self.inventory(10)
        self.reserve(item.key, manual=2, craft=3, mastery=1)
        review = self.create('sell', quantity=4)
        self.assertEqual(review['available'], 4)
        self.reserve(item.key, manual=3, craft=3, mastery=1)
        with self.assertRaisesRegex(ValueError, 'Лимит SELL'):
            self.confirm(review)
        self.assertEqual(self.market.writes, [])
        self.assertEqual(item.quantity, 10)
        self.assert_confirmed(self.confirm(self.create('sell', quantity=3)))

    def listed(self, oid='mine', side='buy', **changes):
        row = dict(id=oid, type=side, itemId='part', quantity=6, platinum=12, visible=True)
        row.update(changes)
        self.market.orders[oid] = row
        return row

    def create(self, side='buy', **changes):
        return self.preview('create', **(dict(type=side, item_id='part', platinum=12,
                                              quantity=3, visible=True) | changes))

    def preview(self, action, **args):
        return self.engine.dispatch('market_preview', {'action': action, **args})

    def confirm(self, preview):
        return self.engine.dispatch('market_confirm', {'ticket': preview['ticket'], 'confirmed': True})

    def desk_create(self, side='buy', **changes):
        request = dict(action='create', type=side, item_id='part', visible=True, platinum=12, quantity=3)
        return self.engine.dispatch('desk_preview', request | changes)

    def test_desk_creation_uses_exact_variant_and_lot_and_returns_verified_id(self):
        self.details.update(bulk=True, max_rank=5, max_charges=3, subtypes=['radiant'])
        review = self.desk_create(rank=0, charges=2, subtype='radiant', per_trade=3)
        self.assertIn('BUY', review['summary'])
        self.assertEqual(self.market.writes, [])
        result = self.confirm(review)
        self.assert_confirmed(result)
        self.assertEqual(result['order_id'], next(iter(self.market.orders)))
        self.assertEqual(self.market.writes, [('POST', '/order', dict(
            type='buy', itemId='part', platinum=12, quantity=3, visible=True,
            rank=0, charges=2, subtype='radiant', perTrade=3))])
        with self.assertRaises(ValueError):
            self.confirm(review)
        with self.assertRaisesRegex(ValueError, 'уже есть'):
            self.desk_create(rank=0, charges=2, subtype='radiant', per_trade=3)
        self.assertEqual(len(self.market.writes), 1)

    def test_desk_create_does_not_accept_existing_order_or_inventory_shortcuts(self):
        for extra in ({'key': 'inv'}, {'expected': {}}, {'exchange': 'trade'}, {'id': 'mine'},
                      {'visible': False}, {'desk': False}, {'perTrade': 1}, {'rank': 1}, {'type': 'other'}):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                self.desk_create(**extra)
        self.assertEqual(self.market.writes, [])

    def test_desk_create_rechecks_login_and_reserved_sell_stock(self):
        self.assertIs(self.engine.dispatch('desk_view', {})['connected'], True)
        with self.assertRaises(ValueError):
            self.desk_create('sell')
        item = self.inventory(5)
        review = self.desk_create('sell')
        self.reserve(item.key, manual=4)
        with self.assertRaises(ValueError):
            self.confirm(review)
        review = self.desk_create('buy')
        self.engine.trade.disconnect()
        self.assertIs(self.engine.dispatch('desk_view', {})['connected'], False)
        with self.assertRaises(ValueError):
            self.confirm(review)
        with self.assertRaises(MarketAuthError):
            self.desk_create()
        self.assertEqual(self.market.writes, [])

    def test_desk_uncertain_create_can_be_read_back_without_another_post(self):
        review = self.desk_create()
        self.market.fault = 'fail subsequent GET'
        result = self.confirm(review)
        self.assertTrue(result['uncertain'])
        self.assertFalse(result.get('order_id'))
        self.market.fault = ''
        self.engine.dispatch('orders', {})
        own = self.engine.dispatch('desk_view', {})
        self.assertEqual([o['id'] for o in own['orders']], list(self.market.orders))
        with self.assertRaises(ValueError):
            self.confirm(review)
        self.assertEqual(len(self.market.writes), 1)

    def assert_confirmed(self, result):
        self.assertIs(result['mutation_confirmed'], True)
        self.assertIs(result['uncertain'], False)

    def reprice_fixture(self, side='sell'):
        from tests.market.test_market_catalog import offer
        from trade_analytics import CostBasis
        self.engine.costs = CostBasis(self.folder / 'costs.json')
        if side == 'sell':
            self.inventory(10)
        self.listed(side=side, platinum=32 if side == 'sell' else 10)
        self.engine.orders_list({})
        self.details.update(slug='prime_part', name_ru='Деталь Прайм', name_en='Prime Part',
                            subtypes=[], subtype=None)
        for key in ('rank', 'charges', 'amber_stars', 'cyan_stars'):
            self.details[key] = self.details['max_' + key] = None
        self.offers = [offer(kind, price, kind + str(i)) for kind, prices in
                       [('sell', (20, 21, 22)), ('buy', (14, 13, 12))] for i, price in enumerate(prices)]
        self.loader = Mock(return_value={'data': self.offers})
        self.engine.public_order_market = PublicOrderMarket(loader=self.loader)
        checked = time.time()
        today = datetime.fromtimestamp(checked, timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        # Closed-order buckets are completed UTC days. Dated points exactly at
        # fixture creation can otherwise be future points on Windows' coarse clock.
        days = [dict(datetime=(today - timedelta(days=i + 1)).isoformat(), median=18, volume=4)
                for i in range(5)]
        self.engine.market_history.statistics = Mock(return_value=(
            checked, {'payload': {'statistics_closed': {'90days': days}}}, False))

    def test_reprice_only_confirmed_price_patch_once_and_no_revenue(self):
        self.reprice_fixture()
        self.engine.dispatch('cost_set', {'name': 'Деталь Прайм', 'value': 23})
        review = self.preview('reprice', id='mine')
        self.assertIn('Деталь Прайм', review['summary'])
        self.assertEqual(review['advice']['proposed_price'], 23)
        self.assertEqual(review['advice']['expected_profit'], 0)
        self.assertEqual(self.market.writes, [])
        with self.assertRaises(ValueError):
            self.engine.dispatch('market_confirm', dict(ticket=review['ticket'], confirmed=False))
        self.assert_confirmed(self.confirm(review))
        self.assertEqual(self.loader.call_count, 2)
        self.assertEqual(self.market.writes, [('PATCH', '/order/mine', {'platinum': 23})])
        self.engine.journal.add.assert_not_called()
        with self.assertRaises(ValueError):
            self.confirm(review)
        self.assertNotIn('ticket', self.preview('reprice', id='mine'))
        self.assertEqual(len(self.market.writes), 1)

    def test_reprice_buy_no_inventory_no_retry_on_timeout(self):
        self.reprice_fixture('buy')
        checked = self.engine.market_history.statistics.return_value[0]
        # Simulate the original precision mismatch between datetime.now() and
        # time.time(): a closed-order fixture should not gain a point here.
        history_clock = Mock(time=Mock(side_effect=[checked - 0.02, checked + 0.02]))
        with patch('market_history.time', history_clock):
            review = self.preview('reprice', id='mine')
            self.assertEqual(review['advice']['coverage'], 5)
            self.market.fault = 'timeout before applying'
            self.assertTrue(self.confirm(review)['uncertain'])
        with self.assertRaises(ValueError):
            self.confirm(review)
        self.assertEqual(self.market.writes, [('PATCH', '/order/mine', {'platinum': 14})])

    def test_reprice_invalidates_ownership_price_variant_and_session(self):
        self.reprice_fixture()
        with self.assertRaises(ValueError):
            self.preview('reprice', id='mine', platinum=1)
        for field, value in [('rank', 1), ('platinum', 40), ('quantity', 5), ('itemId', 'other'),
                             ('type', 'buy'), ('perTrade', 2), ('visible', False)]:
            with self.subTest(field=field):
                review = self.preview('reprice', id='mine')
                with patch.dict(self.market.orders['mine'], {field: value}), self.assertRaises(ValueError):
                    self.confirm(review)
        review = self.preview('reprice', id='mine')
        self.engine.trade.connect_with_token('new-session')
        with self.assertRaises(ValueError):
            self.confirm(review)
        review = self.preview('reprice', id='mine')
        self.market.orders.clear()
        with self.assertRaises(ValueError):
            self.confirm(review)
        self.assertEqual(self.market.writes, [])

    def test_reprice_rechecks_reserve_snapshot_cost_and_quotes(self):
        self.reprice_fixture()
        review = self.preview('reprice', id='mine')
        self.reserve('part_key', manual=5)
        with self.assertRaisesRegex(ValueError, 'Лимит SELL'):
            self.confirm(review)
        self.reserve('part_key', manual=1)
        review = self.preview('reprice', id='mine')
        self.engine.snapshot.fingerprint = 'different'
        with self.assertRaises(ValueError):
            self.confirm(review)
        review = self.preview('reprice', id='mine')
        self.engine.costs.set('Prime Part', 12)
        with self.assertRaises(ValueError):
            self.confirm(review)
        review = self.preview('reprice', id='mine')
        self.offers[0]['platinum'] = 19
        with self.assertRaises(ValueError):
            self.confirm(review)
        review = self.preview('reprice', id='mine')
        self.loader.side_effect = TimeoutError()
        with self.assertRaises(ValueError):
            self.confirm(review)
        self.assertEqual(self.market.writes, [])

    def test_empty_inventory_from_cold_catalog_to_confirmed_buy_via_dispatch(self):
        # Only the WFM transports are fakes. Exercise the shared item and offer caches through IPC.
        row = dict(id='part', slug='prime_part', tags=['blueprint'],
                   i18n={'en': {'name':'Prime Part'}, 'ru': {'name':'Деталь Прайм'}})
        self.engine.market_catalog = MarketCatalog(self.engine)
        public = Mock(return_value={'data': [dict(type='sell', quantity=6, platinum=12, perTrade=3,
                      user={'ingameName':'Example', 'slug':'example', 'status':'ingame'})]})
        self.engine.public_order_market = PublicOrderMarket(loader=public)
        with (patch('core.request_json', side_effect=[{'data':[row]}, {'data':dict(row, tradable=True)}]) as rest,
              patch.object(self.engine, '_reconcile_relic_auto')):
            for query in ('Деталь', 'Prime Part'):
                result = self.engine.dispatch('market_search', {'query':query})
                self.assertEqual([it['item_id'] for it in result['items']], ['part'])
                self.assertFalse(result['stale'])
            book = self.engine.dispatch('market_book', {'item_id':'part'})
            self.assertEqual(book['sellers'][0]['unit_price'], 4)
            # No synchronized snapshot: absence of local items is not verified zero stock.
            self.assertIsNone(book['available'])
            self.assertIn('Синхронизируй инвентарь', book['stock_reason'])
            with self.assertRaisesRegex(ValueError, 'Лимит SELL'):
                self.create('sell')
            self.assert_confirmed(self.confirm(self.create('buy')))
            self.assertEqual(len(self.market.writes), 1)
            self.assertEqual([c.args[0].split('/v2')[-1] for c in rest.call_args_list],
                             ['/items', '/itemId/part'])
            public.assert_called_once()
            self.assertIsNone(self.engine.snapshot)

    def test_lost_patch_or_close_response_always_reconciles_before_another_action(self):
        for action, verified in [('update', True), ('visibility', True), ('close', False)]:
            with self.subTest(action=action):
                self.market.calls.clear()
                self.market.fault = ''
                self.listed()
                review = self.preview(action, id='mine', quantity=2, platinum=20, visible=False)
                self.market.fault = 'timeout after applying'
                result = self.confirm(review)
                self.assertIs(result['mutation_confirmed'], verified)
                self.assertEqual(self.market.calls[-1][:2], ('GET', '/orders/my'))
                with self.assertRaises(ValueError):
                    self.confirm(review)
                self.assertEqual(len(self.market.writes), 1)

    def test_stage_one_batch_stops_and_reads_orders_after_transport_timeout(self):
        item = self.inventory(5)
        item.best_sell, item.price_checked = 8, time.time()
        plan = self.engine.dispatch('plan', {'kind':'top'})
        self.market.fault = 'timeout after applying'
        args = {'confirm':True, 'plan_id':plan['plan_id']}
        result = self.engine.dispatch('publish_prepared', args)
        self.assertEqual(result['results'][0]['status'], 'uncertain')
        self.assertEqual(self.market.calls[-1][:2], ('GET', '/orders/my'))
        with self.assertRaises(ValueError):
            self.engine.dispatch('publish_prepared', args)
        self.assertEqual(len(self.market.writes), 1)

    def test_create_buy_without_inventory_has_review_and_one_verified_write(self):
        preview = self.create()
        self.assertIn('BUY', preview['summary'])
        self.assertIn('Prime Part', preview['summary'])
        self.assertIn('36', preview['summary'])
        self.assertTrue(preview['ticket'])
        self.assertGreater(preview['expires_in'], 0)
        self.assertEqual(self.market.writes, [])
        result = self.confirm(preview)
        self.assert_confirmed(result)
        self.assertEqual(self.market.calls[-3:], [
            ('GET', '/orders/my', None),
            ('POST', '/order', dict(type='buy', itemId='part', quantity=3, platinum=12, visible=True)),
            ('GET', '/orders/my', None),
        ])
        self.assertEqual(result['orders'][0]['type'], 'buy')
        self.assertEqual(self.engine.items, [])

    def test_sell_limit_for_book_preview_and_confirm(self):
        unknown = self.engine.dispatch('market_book', {'item_id': 'part'})
        self.assertIsNone(unknown['available'])
        self.assertIn('Синхронизируй инвентарь', unknown['stock_reason'])
        self.inventory(1)  # A synchronized copy protected by keep_last really is zero free stock.
        confirmed = self.engine.dispatch('market_book', {'item_id': 'part'})
        self.assertEqual(confirmed['available'], 0)
        self.assertIn('Доступно для SELL: 0', confirmed['stock_reason'])
        item = self.inventory(5)
        self.assertEqual(self.engine.dispatch('market_book', {'item_id': 'part'})['available'], 4)
        with self.assertRaises(ValueError):
            self.create('sell', quantity=5)
        preview = self.create('sell', quantity=4)
        self.assertEqual(preview['available'], 4)
        item.quantity = 4
        with self.assertRaises(ValueError):
            self.confirm(preview)
        self.assertEqual(self.market.writes, [])
        self.assert_confirmed(self.confirm(self.create('sell', quantity=3)))

    def test_hidden_ayatan_sell_does_not_block_unrelated_book_preview_or_confirm(self):
        self.inventory(5)
        self.engine.items.append(Item('statue', 'FusionTreasures', '/Lotus/Ayatan', 2,
                                      slug='ayatan_sculpture', market_id='ayatan', tradable=True))
        self.listed(side='sell', itemId='ayatan', quantity=1, visible=False, amberStars=0, cyanStars=2)
        self.assertEqual(self.engine.dispatch('market_book', {'item_id': 'part'})['available'], 4)
        review = self.create('sell', quantity=4)
        self.assertEqual(review['available'], 4)
        self.assert_confirmed(self.confirm(review))
        self.assertEqual([body['itemId'] for _, _, body in self.market.writes], ['part'])

    def test_star_variant_blocks_all_same_id_stacks_and_only_unrelated_drafts_publish(self):
        part = self.inventory(5)
        part.best_sell, part.price_checked = 12, time.time()
        # Even if the compact catalog omitted the variant flag, never infer star counts.
        for key in ('stack_a', 'stack_b'):
            self.engine.items.append(Item(key, 'MiscItems', '/Lotus/Ayatan', 2,
                                          slug='ayatan_sculpture', market_id='ayatan', tradable=True,
                                          best_sell=20, price_checked=time.time()))
        for stars in ({'amberStars': 1}, {'cyanStars': 0}):
            with self.subTest(stars=stars):
                self.listed(side='sell', itemId='ayatan', quantity=1, **stars)
                plan = self.engine.plan({'kind': 'top'})
                self.assertFalse(plan['warning'])
                self.assertEqual([draft['key'] for draft in plan['drafts']], [part.key])
                for row in plan['rows']:
                    if row['key'] != part.key:
                        self.assertEqual(row['available'], 0)
                        self.assertIsNone(row['listed'])
                        self.assertIn('звёзд', row['reason'])
        self.engine.publish_prepared({'confirm': True, 'plan_id': plan['plan_id']})
        self.assertEqual([body['itemId'] for _, _, body in self.market.writes], ['part'])

    def test_same_item_star_order_appearing_after_preview_blocks_confirmation(self):
        self.inventory(5)
        self.listed(side='sell', quantity=2)
        review = self.preview('update', id='mine', quantity=3, platinum=12)
        self.listed('second', side='sell', quantity=1, amberStars=0)
        with self.assertRaisesRegex(ValueError, 'Лимит SELL'):
            self.confirm(review)
        self.assertEqual(self.market.writes, [])

    def test_malformed_star_count_still_blocks_unrelated_sell(self):
        self.inventory(5)
        self.engine.items.append(Item('statue', 'FusionTreasures', '/Lotus/Ayatan', 2,
                                      slug='ayatan_sculpture', market_id='ayatan', tradable=True))
        for value in (True, -1, '0'):
            with self.subTest(value=value):
                self.listed(side='sell', itemId='ayatan', quantity=1, amberStars=value)
                with self.assertRaisesRegex(ValueError, 'Лимит SELL'):
                    self.create('sell')
        self.assertEqual(self.market.writes, [])

    def test_fresh_full_detail_qualifies_owned_prime_part_with_unknown_compact_flag(self):
        item = self.inventory(5)
        item.tradable = None
        self.assertEqual(self.engine.dispatch('market_book', {'item_id': 'part'})['available'], 4)
        self.assert_confirmed(self.confirm(self.create('sell', quantity=2)))
        self.assertIsNone(item.tradable)
        own_id = next(iter(self.market.orders))
        self.assert_confirmed(self.confirm(self.preview('update', id=own_id, quantity=3, platinum=12)))

    def test_inventory_entry_uses_engine_mapping_and_exact_mod_rank(self):
        item = self.inventory(4)
        item.game_ref, item.source, item.rank, item.max_rank = '/Lotus/Upgrades/Mods/Example', 'Upgrades', 3, 5
        self.details['max_rank'] = 5
        preview = self.preview('create', type='sell', key=item.key, rank=1, item_id='untrusted',
                               platinum=8, quantity=2, visible=False)
        self.assert_confirmed(self.confirm(preview))
        sent = self.market.writes[0][2]
        self.assertEqual((sent['itemId'], sent['rank'], sent['visible']), ('part', 3, True))

    def test_hidden_duplicate_blocks_create_on_confirm_even_if_book_was_clear(self):
        preview = self.create()
        self.listed(visible=False)
        with self.assertRaises(ValueError):
            self.confirm(preview)
        self.assertEqual(self.market.writes, [])

    def test_update_buy_and_sell_checks_ownership_and_final_stock(self):
        with self.assertRaises(ValueError):
            self.preview('update', id='foreign', quantity=1, platinum=3)
        self.listed('buy1', 'buy')
        self.assert_confirmed(self.confirm(self.preview('update', id='buy1', quantity=7, platinum=6)))
        self.inventory(9)
        self.listed('sell1', 'sell', quantity=4)
        self.listed('sell2', 'sell', quantity=2, visible=False)
        with self.assertRaises(ValueError):
            self.preview('update', id='sell1', quantity=7, platinum=8)
        self.assert_confirmed(self.confirm(self.preview('update', id='sell1', quantity=6, platinum=8)))
        self.assertEqual(self.market.writes, [('PATCH', '/order/buy1', {'quantity': 7, 'platinum': 6}),
                                             ('PATCH', '/order/sell1', {'quantity': 6, 'platinum': 8})])

    def test_hide_sell_without_inventory_and_require_stock_to_show_again(self):
        self.listed(side='sell', quantity=2)
        self.assert_confirmed(self.confirm(self.preview('visibility', id='mine', visible=False)))
        with self.assertRaises(ValueError):
            self.preview('visibility', id='mine', visible=True)
        self.inventory(3)
        self.assert_confirmed(self.confirm(self.preview('visibility', id='mine', visible=True)))
        self.assertEqual(self.market.writes, [('PATCH', '/order/mine', {'visible': False}),
                                             ('PATCH', '/order/mine', {'visible': True})])

    def test_delete_uses_delete_and_does_not_debit_inventory(self):
        self.inventory(4)
        self.listed(side='sell', visible=False)
        self.assert_confirmed(self.confirm(self.preview('delete', id='mine')))
        self.assertEqual(self.market.writes, [('DELETE', '/order/mine', None)])
        self.assertEqual(self.market.orders, {})
        self.assertFalse(self.engine._sales_dirty)

    def test_delete_timeout_does_not_infer_deletion_from_disappearance(self):
        self.inventory(5)
        self.listed(side='sell', quantity=1)
        review = self.preview('delete', id='mine')
        self.market.fault = 'timeout after applying'
        result = self.confirm(review)
        self.assertTrue(result['uncertain'])
        self.assertEqual(self.market.calls[-1][:2], ('GET', '/orders/my'))
        self.assertEqual(len(self.market.writes), 1)
        self.engine.journal.add.assert_not_called()
        self.assertTrue(self.engine._sales_dirty)

    def test_foreign_transaction_and_reimport_of_unchanged_snapshot_do_not_release_stock(self):
        self.inventory(5)
        self.listed(side='sell', quantity=1)
        self.market.fault = 'other transaction'
        result = self.confirm(self.preview('close', id='mine', quantity=1))
        self.assertTrue(result['uncertain'])
        self.engine.journal.add.assert_not_called()
        with (patch('electron_bridge.load_inventory_file', return_value=self.engine.snapshot),
              patch('electron_bridge.save_last_snapshot'), patch.object(self.engine, '_bind_catalog'),
              patch.object(self.engine, '_inventory_result'), tempfile.TemporaryDirectory() as folder):
            path = Path(folder, 'inventory.json')
            path.write_text('{}')
            self.engine.import_inventory({'path': str(path)})
        self.assertTrue(self.engine._sales_dirty)
        with self.assertRaises(ValueError):
            self.create('sell', quantity=1)

    def test_partial_and_full_close_of_bulk_sell_confirm_transaction_and_block_stale_stock(self):
        self.inventory(12)
        self.listed(side='sell', perTrade=3)
        for qty in (0, 2, 9):
            with self.assertRaises(ValueError):
                self.preview('close', id='mine', quantity=qty)
        preview = self.preview('close', id='mine', quantity=3)
        self.assertIn('12', preview['summary'])
        self.assert_confirmed(self.confirm(preview))
        self.assertEqual(self.market.orders['mine']['quantity'], 3)
        self.assertTrue(self.engine._sales_dirty)
        self.assert_confirmed(self.confirm(self.preview('close', id='mine', quantity=3)))
        self.assertEqual(self.market.orders, {})
        self.assertEqual(self.market.writes, [('POST', '/order/mine/close', {'quantity': 3})] * 2)
        with self.assertRaises(ValueError):
            self.create('sell', quantity=1)

    def test_buy_close_needs_no_inventory_and_does_not_record_sale_hold(self):
        self.listed(side='buy', quantity=1)
        self.assert_confirmed(self.confirm(self.preview('close', id='mine', quantity=1)))
        self.assertFalse(self.engine._sales_dirty)

    def test_bulk_price_per_lot_and_divisibility(self):
        self.details['bulk'] = True
        for quantity, lot in [(5, 3), (3, 0), (7, 7), (3, True)]:
            with self.assertRaises(ValueError):
                self.create(quantity=quantity, per_trade=lot)
        preview = self.create(quantity=6, per_trade=3, platinum=11)
        self.assertIn('22', preview['summary'])
        self.assert_confirmed(self.confirm(preview))
        self.assertEqual(self.market.writes[0][2]['perTrade'], 3)
        self.assertEqual(self.market.writes[0][2]['platinum'], 11)

    def test_item_capabilities_govern_wire_variant_fields(self):
        cases = [({'max_rank': 5, 'max_charges': 3}, {'rank': 1, 'charges': 2}, {'rank': 1, 'charges': 2}),
                 ({'subtypes': ['intact', 'radiant']}, {'subtype': 'radiant'}, {'subtype': 'radiant'}),
                 ({'max_amber_stars': 2, 'max_cyan_stars': 3}, {'amber_stars': 0, 'cyan_stars': 3},
                  {'amberStars': 0, 'cyanStars': 3})]
        for capabilities, chosen, wire in cases:
            with self.subTest(chosen=chosen):
                self.market.orders.clear()
                self.details.update(capabilities)
                with self.assertRaises(ValueError):
                    self.create()
                self.assert_confirmed(self.confirm(self.create(**chosen)))
                for field, value in wire.items():
                    self.assertEqual(self.market.writes[-1][2][field], value)
                for field in capabilities:
                    del self.details[field]
        self.market.orders.clear()
        for invalid in ({'rank': 0}, {'charges': 1}, {'subtype': 'radiant'}, {'per_trade': 1}):
            with self.assertRaises(ValueError):
                self.create(**invalid)
        self.assertEqual(len(self.market.writes), 3)

    def test_outdated_book_untradable_details_and_expired_ticket_never_write(self):
        preview = self.create()
        self.book['stale'] = True
        with self.assertRaises(ValueError):
            self.confirm(preview)
        with self.assertRaises(ValueError):
            self.create()
        self.book['stale'] = False
        self.details['stale'] = True
        with self.assertRaises(ValueError):
            self.create()
        self.details.update(stale=False, tradable=None)
        with self.assertRaises(ValueError):
            self.create()
        self.details['tradable'] = True
        with patch('market_orders.time.monotonic', return_value=100):
            preview = self.create()
        with patch('market_orders.time.monotonic', return_value=100 + preview['expires_in'] + 1):
            with self.assertRaises(ValueError):
                self.confirm(preview)
        self.assertEqual(self.market.writes, [])

    def test_server_rechecks_book_timestamp_on_confirmation(self):
        preview = self.create()
        self.book['checked'] = time.time() - self.book['ttl'] - 1
        with self.assertRaises(ValueError):
            self.confirm(preview)
        self.assertEqual(self.market.writes, [])

    def test_foreign_update_invalidates_preview(self):
        row = self.listed()
        preview = self.preview('delete', id='mine')
        row['quantity'] -= 1
        with self.assertRaises(ValueError):
            self.confirm(preview)
        self.assertEqual(self.market.writes, [])

    def test_unconfirmed_writes_do_not_retry_and_reconcile_via_get(self):
        for fault, verified in [('timeout before applying', False), ('timeout after applying', True),
                                ('fail subsequent GET', False)]:
            with self.subTest(fault=fault):
                self.market.orders.clear()
                self.market.calls.clear()
                self.market.fault = ''
                preview = self.create()
                self.market.fault = fault
                result = self.confirm(preview)
                self.assertIs(result['mutation_confirmed'], verified)
                self.assertIs(result['uncertain'], not verified)
                self.assertEqual(self.market.calls[-1][:2], ('GET', '/orders/my'))
                with self.assertRaises(ValueError):
                    self.confirm(preview)
                self.assertEqual(len(self.market.writes), 1)

    def test_missing_transaction_id_never_confirms_close_even_if_order_disappears(self):
        self.inventory(10)
        self.listed(side='sell', quantity=1)
        preview = self.preview('close', id='mine', quantity=1)
        self.market.fault = 'missing transaction id'
        result = self.confirm(preview)
        self.assertIs(result['mutation_confirmed'], False)
        self.assertIs(result['uncertain'], True)
        self.assertEqual(self.market.orders, {})
        self.assertEqual(self.market.calls[-1][:2], ('GET', '/orders/my'))
        self.assertTrue(self.engine._sales_dirty)
        self.engine.journal.add.assert_not_called()
        with self.assertRaises(ValueError):
            self.confirm(preview)
        self.assertEqual(len(self.market.writes), 1)

    def test_ticket_bound_to_session_and_explicit_confirmation(self):
        preview = self.create()
        for args in [{}, {'ticket': 'wrong-ticket', 'confirmed': True},
                     {'ticket': preview['ticket'], 'confirmed': False},
                     {'ticket': preview['ticket'], 'confirmed': True, 'platinum': 1}]:
            with self.assertRaises(ValueError):
                self.engine.dispatch('market_confirm', args)
        self.engine.trade.disconnect()
        self.engine.trade.connect_with_token('second-offline-session')
        with self.assertRaises(ValueError):
            self.confirm(preview)
        self.engine.trade.disconnect()
        with self.assertRaises(MarketAuthError):
            self.create()
        self.assertEqual(self.market.writes, [])

    def test_double_click_concurrently_dispatches_exactly_one_post(self):
        preview = self.create()
        barrier = Barrier(2)

        def click():
            barrier.wait(timeout=3)
            try:
                return self.confirm(preview)['mutation_confirmed']
            except ValueError:
                return False

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(click) for _ in range(2)]
            self.assertCountEqual([future.result(timeout=5) for future in futures], [True, False])
        self.assertEqual(len(self.market.writes), 1)


if __name__ == '__main__':
    unittest.main()
