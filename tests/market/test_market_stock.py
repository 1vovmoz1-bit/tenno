"""Terminal SELL limits share the real sales planner, including the on-disk reserve book."""
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from core import Item, Snapshot
from electron_bridge import Engine
from inventory_prices import InventoryPriceCache
from market_stock import sell_capacity


def sync_time(hours=0):
    return (datetime.now(timezone.utc) + timedelta(hours=hours)).strftime('%Y-%m-%d %H:%M UTC')


def mod(key, quantity, rank=0, **changes):
    fields = dict(source='Upgrades', game_ref='/Lotus/Upgrades/Mods/TestMod',
                  rank=rank, max_rank=5, slug='test_mod', market_id='item', tradable=True)
    fields.update(changes)
    return Item(key, quantity=quantity, **fields)


def order(key, quantity, **fields):
    return {'id': key, 'itemId': 'item', 'type': 'sell', 'quantity': quantity, **fields}


class MarketStockTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.directory = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stack.enter_context(patch('electron_bridge.CACHE_DIR', self.directory))
        stack.enter_context(patch('electron_bridge.load_detail_cache', return_value={}))
        stack.enter_context(patch('electron_bridge.load_last_snapshot', return_value=None))
        stack.enter_context(patch('electron_bridge.threading.Thread.start'))
        for service in ('TradeJournal', 'CostBasis', 'InventoryPriceCache', 'RelicPriceCache'):
            stack.enter_context(patch('electron_bridge.' + service))
        self.engine = Engine()
        self.addCleanup(self.engine.shutdown)
        self.engine.price_cache = InventoryPriceCache(self.directory / 'prices.json')
        self.load(mod('mod', 10))

    def load(self, *items):
        self.engine.items = list(items)
        self.engine.snapshot = Snapshot(5, 1, sync_time(), self.engine.items, len(items), fingerprint='snapshot')

    def limit(self, variant=None, orders=(), *, item_id='item', exclude='', detail=None):
        return sell_capacity(self.engine, item_id, variant or {}, list(orders),
                             exclude_id=exclude, catalog_item=detail)[0]

    def reserve(self, key, *, manual=0, craft=0, mastery=0, keep_last=False):
        self.engine._sale_stock([], {'item': dict(key=key, manual=manual, craft=craft,
                                                   mastery=mastery, keep_last=keep_last)})

    def test_inventory_detail_keeps_physical_quantity_and_updates_local_sale_limit(self):
        self.reserve('mod', manual=2, craft=3, mastery=1, keep_last=True)
        row = self.engine.dispatch('detail', {'key':'mod'})
        self.assertEqual((row['quantity'], row.get('item_reserve_limit')), (10, 4))
        self.reserve('mod', craft=10)
        row = self.engine.dispatch('detail', {'key':'mod'})
        self.assertEqual(row['item_reserve_limit'], 0)
        self.assertFalse(row['publish_eligible'])
        self.reserve('mod', keep_last=True)
        self.assertEqual(self.engine.detail({'key':'mod'})['item_reserve_limit'], 9)
        self.engine.items[0].equipped_quantity = 1
        self.assertEqual(self.engine.detail({'key':'mod'})['item_reserve_limit'], 10)
        self.engine.items[0].game_tradable = False
        self.assertFalse(self.engine.detail({'key':'mod'})['publish_eligible'])

    def test_exact_planner_available_includes_all_reserves_and_untradeable_copies_once(self):
        self.load(mod('mod', 10, equipped_quantity=2, unverified_quantity=3))
        self.reserve('mod', manual=2, craft=1, mastery=1, keep_last=True)
        self.engine.catalog = [dict(id='other', slug='other')]
        orders = [order('visible', 3, rank=0, perTrade=3), order('hidden', 2, rank=0, visible=False),
                  order('buy', 20, type='buy'), order('other_rank', 7, rank=2), order('unrelated', 6, itemId='other')]
        planner_row = self.engine._sale_stock(orders).rows['mod']
        self.assertEqual((planner_row['equipped'], planner_row['unverified'], planner_row['reserved'],
                          planner_row['listed'], planner_row['available']), (2, 3, 4, 5, 1))
        self.assertEqual(self.limit({'rank': 0}, orders), planner_row['available'])
        self.assertEqual(self.limit({'rank': 0}, orders, exclude='hidden'), 3)
        for invalid in ('buy', 'unrelated', 'other_rank', 'missing'):
            self.assertEqual(self.limit({'rank': 0}, orders, exclude=invalid), 0)

    def test_last_copy_follows_the_saved_rule_and_existing_equipped_copy(self):
        self.load(mod('last', 1))
        self.assertEqual(self.limit(), 1)
        self.reserve('last', keep_last=True)
        self.assertEqual(self.limit(), 0)
        self.engine.items[0].unverified_quantity = 2
        self.assertEqual(self.limit(), 0)
        self.engine.items[0].equipped_quantity = 1
        self.assertEqual(self.limit(), 1)

    def test_duplicate_order_id_is_not_charged_twice_or_wrongly_excluded(self):
        self.assertEqual(self.limit(orders=[order('s1', 4), order('s1', 4)]), 6)
        self.assertEqual(self.limit(orders=[order('s1', 4), order('s1', 3)]), 0)
        self.assertEqual(self.limit(orders=[order('s1', 4), order('s1', 3)], exclude='s1'), 0)

    def test_unavailable_private_orders_and_broken_reserve_file_block(self):
        for invalid in [None, {}, {'type': 'sell'}, order('', 1), order('s1', None),
                        order('s1', True), order('s1', 1, rank=False), order('s1', 1, subtype='unknown'),
                        order('s1', 1, cyanStars=0)]:
            with self.subTest(order=invalid):
                maximum, reason = sell_capacity(self.engine, 'item', {}, [invalid])
                self.assertEqual(maximum, 0)
                self.assertTrue(reason)
        self.assertEqual(sell_capacity(self.engine, 'item', {}, None)[0], 0)
        self.assertEqual(self.limit(orders=[order('unknown', 1, itemId='absent')]), 0)
        (self.directory / 'sale_reserves_v1.json').write_text('broken', encoding='utf-8')
        maximum, reason = sell_capacity(self.engine, 'item', {}, [])
        self.assertEqual(maximum, 0)
        self.assertIn('резерв', reason)

    def test_stale_restored_or_unverified_inventory_and_post_trade_warning_block(self):
        snapshot = self.engine.snapshot
        for stamp in ('Неизвестно', sync_time(-25), sync_time(2)):
            snapshot.synced_utc = stamp
            self.assertEqual(self.limit(), 0)
        snapshot.synced_utc = sync_time(-1)
        self.engine._restored_inventory = True
        self.assertEqual(self.limit(), 0)
        self.engine._restored_inventory = False
        snapshot.verified_for_trading = False
        self.assertEqual(self.limit(), 0)
        snapshot.verified_for_trading = True
        self.engine._sales_dirty = True
        maximum, reason = sell_capacity(self.engine, 'item', {}, [])
        self.assertEqual(maximum, 0)
        self.assertIn('обмена', reason)
        self.engine._sales_dirty = False
        self.assertEqual(self.limit(), 10)
        snapshot.fingerprint = ''
        self.assertEqual(self.limit(), 0)

    def test_exact_variant_combines_owned_rows_and_rejects_unknown_requiem(self):
        self.load(mod('new', 3, source='RawUpgrades'), mod('instance', 2), mod('upgraded', 9, rank=2))
        self.reserve('instance', manual=1)
        self.assertEqual(self.limit({'rank': 0}), 4)
        self.assertEqual(self.limit({'rank': 2}), 9)
        self.assertEqual(self.limit({'rank': 3}), 0)
        ref = '/Lotus/Upgrades/Mods/Immortal/ImmortalOneMod'
        self.load(mod('used', 4, rank=1, charges=2, max_charges=3, max_rank=None, game_ref=ref),
                  mod('full', 9, rank=0, charges=3, max_charges=3, max_rank=None, game_ref=ref))
        self.assertEqual(self.limit({'charges': 2}, [order('full', 6, charges=3)]), 4)
        self.assertEqual(self.limit({'charges': 2}, [order('used', 1, charges=2)]), 3)
        self.assertEqual(self.limit({'charges': 2}, [order('unverified', 1)]), 0)
        self.assertEqual(self.limit(), 0)
        self.engine.items[0].charges = None
        self.assertEqual(self.limit({'charges': 2}), 0)

    def test_full_wfm_detail_resolves_missing_flags_without_changing_physical_stock(self):
        item = mod('part', 12, source='Recipes', rank=None, max_rank=None, tradable=None)
        self.load(item)
        details = dict(item_id='item', stale=False, tradable=True)
        self.assertEqual(self.limit(detail=details), 12)
        self.assertIsNone(item.tradable)
        for conflict in ({'stale': True}, {'item_id': 'other'}, {'tradable': False},
                         {'subtypes': ['blue']}, {'max_cyan_stars': 2}, {'max_charges': 3}):
            self.assertEqual(self.limit(detail=details | conflict), 0)
        item.game_tradable = False
        self.assertEqual(self.limit(detail=details), 0)
        item.game_tradable, item.tradable = None, False
        self.assertEqual(self.limit(detail=details), 0)

    def test_verified_prime_set_uses_component_reserves_listings_and_exact_replaced_id(self):
        barrel = Item('barrel', 'MiscItems', '/Lotus/Barrel', 10, slug='example_barrel', market_id='b', tradable=True)
        bp = Item('bp', 'Recipes', '/Lotus/Blueprint', 5, slug='example_blueprint', market_id='p', tradable=True)
        self.load(barrel, bp)
        root = dict(id='set_id', slug='example_prime_set', tradable=True, setRoot=True, setParts=['b', 'p'])
        self.engine.catalog = [dict(id=i.market_id, slug=i.slug, gameRef=i.game_ref, quantityInSet=n, tradable=True)
                               for i, n in [(barrel, 2), (bp, 1)]] + [root]
        self.engine._sale_stock([], {'set': {'slug': root['slug'], 'quantity': 1}})
        self.reserve('barrel', craft=1)
        orders = [order('set-sell', 1, itemId='set_id', visible=False), order('part-sell', 1, itemId='b')]
        planner = self.engine._sale_stock(orders)
        self.assertEqual(planner.groups[0]['available'], 2)
        self.assertEqual(self.limit(orders=orders, item_id='set_id'), 2)
        self.assertEqual(self.limit(orders=orders, item_id='set_id', exclude='set-sell'), 3)
        self.assertEqual(self.limit(orders=orders, item_id='set_id', exclude='part-sell'), 0)
        self.assertEqual(self.limit(orders=orders, item_id='b'), planner.rows['barrel']['available'])
        self.assertEqual(self.limit(orders=orders, item_id='set_id', variant={'rank': 1}), 0)
        root['tradable'] = False
        self.assertEqual(self.limit(orders=orders, item_id='set_id'), 0)
        del root['setParts']
        self.assertEqual(self.limit(orders=orders, item_id='set_id'), 0)
        self.assertEqual(self.limit(orders=orders, item_id='b'), 0)


if __name__ == '__main__':
    unittest.main()
