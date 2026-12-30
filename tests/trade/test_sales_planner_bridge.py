"""Offline regression tests at the Electron sales-planner boundary."""
import copy
import json
import os
from datetime import datetime, timedelta, timezone
import tempfile
import time
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import Mock, patch

from core import Item, Snapshot
from electron_bridge import Engine
from inventory_prices import InventoryPriceCache
from planner import MAX_PRICE_AGE
from wfm_trade import MarketAPIError, WFMTradeClient


def sync_time(hours=0):
    return (datetime.now(timezone.utc) + timedelta(hours=hours)).strftime('%Y-%m-%d %H:%M UTC')


def mod(label, **changes):
    ref = f'/Lotus/Upgrades/Mods/{label}'
    fields = dict(source='Upgrades', game_ref=ref, rank=1, max_rank=5,
                  quantity=8, equipped_quantity=0, market_id=f'id-{label}',
                  slug=label.lower(), name=label, tradable=True,
                  price_checked=time.time(), best_sell=12)
    fields.update(changes)
    return Item(key=f"{fields['source']}:{fields['game_ref']}:{fields['rank']}", **fields)


def order(item, side, quantity, visible=True, **variant):
    return {'id': f'{side}-{visible}-{quantity}', 'itemId': item.market_id,
            'type': side, 'rank': item.rank, 'quantity': quantity, 'platinum': 10,
            'visible': visible, **variant}


class SalesPlannerBridgeTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        directory = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.directory = directory
        stack.enter_context(patch('electron_bridge.CACHE_DIR', directory))
        stack.enter_context(patch('electron_bridge.load_detail_cache', return_value={}))
        stack.enter_context(patch('electron_bridge.log_folder', return_value=directory / 'logs'))
        stack.enter_context(patch('electron_bridge.load_last_snapshot', return_value=None))
        stack.enter_context(patch('electron_bridge.threading.Thread'))
        for service in ('TradeJournal', 'CostBasis', 'InventoryPriceCache', 'RelicPriceCache'):
            stack.enter_context(patch(f'electron_bridge.{service}'))
        self.orders = []
        self.engine = self.new_engine()
        self.item = mod('Example', equipped_quantity=2)
        self.load_items(self.item)

    def new_engine(self):
        engine = Engine()
        engine.price_cache = InventoryPriceCache(self.directory / 'prices.json')
        engine.trade = Mock(spec=WFMTradeClient, connected=True, username='PlannerTest')
        engine.trade.my_orders.side_effect = lambda: copy.deepcopy(self.orders)
        engine.trade.publish.return_value = {'id': 'offline-order'}
        self.addCleanup(engine.shutdown)
        return engine

    def load_items(self, *items):
        self.engine.items = list(items)
        self.engine.snapshot = Snapshot(None, None, sync_time(), self.engine.items,
                                        len(items), fingerprint='first-snapshot')

    def plan(self, **args):
        return self.engine.plan({'kind': 'top', **args})

    def test_catalog_names_reach_planner_inventory_orders_and_confirmation(self):
        item = self.item
        item.game_name = 'Source Mod'
        self.engine.catalog = [dict(id=item.market_id, slug=item.slug, gameRef=item.game_ref,
                                i18n={'en': {'name':'Market Mod'}, 'ru': {'name':'Редкий мод'}},
                                search_aliases=['Псевдоним мода'], tradable=True, maxRank=5)]
        self.engine._bind_catalog()
        item.best_sell, item.price_checked = 12, time.time()
        self.engine.orders = [order(item, 'sell', 1)]
        plan = self.plan()
        for row in (plan['rows'][0], plan['drafts'][0], self.engine._order_rows()[0],
                    self.engine.inventory({'keyword':'source mod'})['items'][0],
                    self.engine.detail({'key':item.key})):
            self.assertEqual((row['name'], row['name_ru'], row['name_en']), ('Редкий мод','Редкий мод','Market Mod'))
            self.assertIn('Псевдоним мода', row['aliases'])
            self.assertIn('Source Mod', row['aliases'])
        self.assertEqual(plan['drafts'][0]['item'], 'Редкий мод')
        self.assertNotIn('Псевдоним мода', self.engine._item_names(self.engine.orders[0]))
        self.engine.orders = [dict(itemId='unknown_internal_891', type='sell')]
        self.assertEqual(self.engine._order_rows()[0]['display_name'], 'Неизвестный предмет')

    def test_prime_set_and_ingredient_retain_both_names_and_aliases(self):
        self.add_bundle()
        self.engine.catalog[-1].update(name_ru='Тестовый комплект', name_en='Prime Set', aliases=['Набор'])
        self.engine.catalog[0].update(name_en='Barrel', search_alias='Ствол оружия')
        plan = self.plan()
        group = plan['sets'][0]
        self.assertEqual((group['name'], group['name_en']), ('Тестовый комплект', 'Prime Set'))
        self.assertIn('Набор', plan['drafts'][0]['aliases'])
        part = group['parts'][0]
        self.assertEqual((part['name_ru'], part['name_en']), ('Ствол', 'Barrel'))
        self.assertIn('Ствол оружия', part['aliases'])

    def test_missing_order_rank_blocks_duplicate_proposals_without_charging_every_rank(self):
        basic, ranked = mod('Copy', rank=0), mod('Copy', rank=3)
        self.load_items(basic, ranked)
        hidden = order(basic, 'sell', 2, visible=False)
        del hidden['rank']
        self.orders = [hidden]
        plan = self.plan()
        self.assertEqual(sum(row['listed'] for row in plan['rows']), 2)
        self.assertEqual(plan['drafts'], [])
        self.assertFalse(plan['can_publish'])
        hidden['rank'] = 0
        self.assertEqual([draft['rank'] for draft in self.plan()['drafts']], [3])

    def test_one_hidden_order_spanning_two_stacks_is_charged_once_after_reserves(self):
        from market_stock import sell_capacity
        loose = mod('Copy', quantity=3, rank=0, source='RawUpgrades')
        placed = mod('Copy', quantity=4, rank=0)
        other = mod('Copy', quantity=11, rank=2)
        sell = order(placed, 'sell', 4, visible=False)
        self.orders = [sell]
        for stacks in ((loose, placed), (placed, loose)):
            self.load_items(*stacks, other)
            plan = self.plan(item=dict(key=loose.key, manual=2, craft=0, mastery=0, keep_last=True))
            rows = {r['key']:r for r in plan['rows']}
            self.assertEqual(sum(r['listed'] for r in rows.values()), 4)
            self.assertEqual(rows[loose.key]['reserved'], 2)
            self.assertEqual(sum(rows[i.key]['available'] for i in stacks), 1)
            self.assertEqual(rows[other.key]['available'], 11)
            self.assertEqual(sell_capacity(self.engine, placed.market_id, {'rank':0}, self.orders)[0], 1)
            self.assertEqual(sell_capacity(self.engine, placed.market_id, {'rank':0}, self.orders,
                                           exclude_id=sell['id'])[0], 5)
            self.assertFalse(any(d['rank']==0 for d in plan['drafts']))
        self.orders.append(dict(sell))
        self.assertEqual(sum(r['listed'] for r in self.plan()['rows']), 4)
        self.orders[1]['quantity'] = 1
        self.assertFalse(self.plan()['can_publish'])

    def test_stale_snapshot_blocks_single_top_and_requiem_even_with_confirmation(self):
        self.load_items(mod('Requiem', rank=0, charges=3, max_charges=3,
                            game_ref='/Lotus/Upgrades/Mods/Immortal/ImmortalOneMod'))
        sale = dict(key=self.engine.items[0].key, quantity=1, platinum=9, stock_confirmed=True)
        for kind in ('top', 'requiem'):
            for stamp in (sync_time(-25), sync_time(2), 'Неизвестно'):
                with self.subTest(kind=kind, stamp=stamp):
                    self.engine.snapshot.synced_utc = sync_time()
                    plan = self.plan(kind=kind)
                    self.assertTrue(plan['can_publish'])
                    self.engine.snapshot.synced_utc = stamp
                    with self.assertRaises(ValueError):
                        self.engine.publish_prepared(dict(confirm=True, plan_id=plan['plan_id'], stock_confirmed=True))
                    with self.assertRaises(ValueError):
                        self.engine.publish(sale)
                    preview = self.plan(kind=kind)
                    self.assertTrue(preview['warning'])
                    self.assertFalse(preview['can_publish'])
        self.engine.trade.publish.assert_not_called()

    def test_restored_or_unverified_requiem_batch_is_view_only(self):
        self.load_items(mod('Requiem', rank=0, charges=3, max_charges=3,
                            game_ref='/Lotus/Upgrades/Mods/Immortal/ImmortalOneMod'))
        self.engine._restored_inventory = True
        for verified in (True, False):
            self.engine.snapshot.verified_for_trading = verified
            plan = self.plan(kind='requiem')
            self.assertTrue(plan['drafts'])
            self.assertFalse(plan['can_publish'])
            with self.assertRaises(ValueError):
                self.engine.publish_prepared(dict(confirm=True, stock_confirmed=True, plan_id=plan['plan_id']))
        self.engine.trade.publish.assert_not_called()

    def test_snapshot_expiry_during_batch_stops_before_next_write(self):
        self.load_items(self.item, mod('Other'))
        plan = self.plan()
        self.assertEqual(len(plan['drafts']), 2)
        def expire(*args, **kwargs):
            self.engine.snapshot.synced_utc = sync_time(-25)
            return {'id':'first'}
        self.engine.trade.publish.side_effect = expire
        with self.assertRaises((ValueError, MarketAPIError)):
            self.engine.publish_prepared(dict(confirm=True, plan_id=plan['plan_id']))
        self.engine.trade.publish.assert_called_once()

    def test_legacy_price_and_quantity_edits_refuse_stale_sell_before_patch(self):
        self.engine.trade = WFMTradeClient()
        self.engine.trade._token = 'offline'
        self.addCleanup(self.engine.trade.disconnect)
        current = order(self.item, 'sell', 3)
        self.engine.snapshot.synced_utc = sync_time(-25)
        for change in (dict(platinum=12), dict(quantity=2), dict(quantity=4)):
            with self.subTest(change=change), patch.object(self.engine.trade, '_request', return_value=[current]) as http:
                with self.assertRaises(ValueError):
                    self.engine.update_order(dict(id=current['id'], **change))
                self.assertEqual([x.args[0] for x in http.call_args_list], ['GET'])

    def test_equipped_reserves_and_both_sell_visibilities_leave_a_safe_remainder(self):
        item = self.item
        self.orders = [order(item, 'sell', 1), order(item, 'sell', 2, visible=False),
                       order(item, 'buy', 30), order(item, 'sell', 20, rank=2)]
        self.engine.orders = copy.deepcopy(self.orders)
        inventory_before = copy.deepcopy(vars(item))
        result = self.plan(item={'key': item.key, 'manual': 2, 'craft': 1,
                                 'mastery': 1, 'keep_last': False})
        row, = result['rows']
        self.assertEqual((row['total'], row['equipped'], row['reserved'],
                          row['listed'], row['available']), (10, 2, 4, 3, 1))
        self.assertFalse(result['drafts'])
        self.assertTrue(row['reason'].strip())
        self.assertEqual(vars(item), inventory_before)
        self.engine.trade.publish.assert_not_called()

    def test_reserves_and_limit_survive_restart_and_overcommitted_stock(self):
        item = self.item
        rules = {'key': item.key, 'manual': 2, 'craft': 2, 'mastery': 1, 'keep_last': True}
        self.plan(item=rules, limit=3)
        self.engine = self.new_engine()
        # A new sync can reduce stock below the saved reserve.
        item = mod('Example', quantity=1)
        self.load_items(item)
        plan = self.plan()
        self.assertEqual(plan['limit'], 3)
        row, = plan['rows']
        for field in ('manual', 'craft', 'mastery', 'keep_last'):
            self.assertEqual(row[field], rules[field], field)
        self.assertEqual(row['available'], 0)
        self.assertTrue(row['reason'].strip())
        self.assertFalse(plan['drafts'])
        self.engine.trade.publish.assert_not_called()

    def test_keep_last_prevents_a_manual_sale_until_released(self):
        item = mod('Solo', quantity=1)
        self.load_items(item)
        rules = {'key': item.key, 'manual': 0, 'craft': 0, 'mastery': 0, 'keep_last': True}
        self.assertFalse(self.plan(item=rules)['drafts'])
        sale = {'key': item.key, 'quantity': 1, 'platinum': 15}
        with self.assertRaises((ValueError, MarketAPIError)):
            self.engine.publish(sale)
        self.engine.trade.publish.assert_not_called()
        rules['keep_last'] = False
        self.plan(item=rules)
        result = self.engine.publish(sale)
        self.assertEqual(result['results'][0]['status'], 'published')
        self.engine.trade.publish.assert_called_once()

    def test_unpriced_stale_and_unverified_variants_have_no_automatic_draft(self):
        unknown_charges = mod('UnknownCharges', rank=None, charges=None, max_charges=3,
                              game_ref='/Lotus/Upgrades/Mods/Immortal/ImmortalOneMod')
        blocked = [mod('NoQuote', best_sell=None),
                   mod('Stale', price_checked=time.time() - MAX_PRICE_AGE - 1),
                   mod('Incomparable', sell_per_trade=4),
                   mod('UnknownRank', rank=None), unknown_charges,
                   mod('DisplayOnly', market_id='', slug='', market_candidate_slug='display_only')]
        self.load_items(self.item, *blocked)
        plan = self.plan()
        draft, = plan['drafts']
        self.assertEqual(draft['key'], self.item.key)
        self.assertTrue(draft['reason'].strip())
        rows = {r['key']: r for r in plan['rows']}
        for item in blocked:
            with self.subTest(item=item.name):
                self.assertFalse(rows[item.key]['planned'])
                self.assertTrue(rows[item.key]['reason'].strip())
        self.engine.trade.publish.assert_not_called()

    def test_limit_is_applied_before_confirming_only_the_selected_drafts(self):
        self.load_items(*(mod(f'Stack{i}', best_sell=10 + i) for i in range(5)))
        plan = self.plan(limit=2)
        self.assertTrue(plan['can_publish'])
        self.assertEqual(len(plan['drafts']), 2)
        self.engine.trade.publish.assert_not_called()
        result = self.engine.publish_prepared({'confirm': True, 'plan_id': plan['plan_id']})
        self.assertEqual([r['status'] for r in result['results']], ['published'] * 2)
        sent = [(call.args[0].item_key, call.args[0].quantity)
                for call in self.engine.trade.publish.call_args_list]
        expected = [(draft['key'], draft['quantity']) for draft in plan['drafts']]
        self.assertCountEqual(sent, expected)

    def test_fresh_hidden_order_blocks_a_previously_possible_publication(self):
        plan = self.plan()
        self.assertTrue(plan['drafts'])
        self.engine.trade.my_orders.reset_mock()
        self.orders.append(order(self.item, 'sell', self.item.quantity, visible=False))
        try:
            result = self.engine.publish_prepared({'confirm': True, 'plan_id': plan['plan_id']})
        except (ValueError, MarketAPIError) as error:
            self.assertTrue(str(error).strip())
        else:
            self.assertTrue(result['results'])
            self.assertTrue(all(row['status'] != 'published' and row['note']
                                for row in result['results']))
        self.engine.trade.my_orders.assert_called()
        self.engine.trade.publish.assert_not_called()

    def test_old_confirmation_cannot_publish_replanned_or_replaced_inventory(self):
        other = mod('Other')
        self.load_items(self.item, other)
        first = self.plan()
        self.assertEqual(len(first['drafts']), 2)
        revised = self.plan(item={'key': self.item.key, 'manual': self.item.quantity,
                                  'craft': 0, 'mastery': 0, 'keep_last': False})
        self.assertEqual([draft['key'] for draft in revised['drafts']], [other.key])
        with self.assertRaises((ValueError, MarketAPIError)):
            self.engine.publish_prepared({'confirm': True, 'plan_id': first['plan_id']})
        second = self.plan(item={'key': self.item.key, 'manual': 0, 'craft': 0,
                                  'mastery': 0, 'keep_last': False})
        self.assertTrue(second['drafts'])
        self.engine.snapshot.fingerprint = 'next-snapshot'
        with self.assertRaises((ValueError, MarketAPIError)):
            self.engine.publish_prepared({'confirm': True, 'plan_id': second['plan_id']})
        self.engine.trade.publish.assert_not_called()

    def test_inventory_changed_during_order_refresh_stops_the_write(self):
        plan = self.plan()

        def finish_read_after_sync():
            self.engine.snapshot = Snapshot(None, None, 'later', [], 0, fingerprint='next')
            self.engine.items = self.engine.snapshot.items
            return []

        self.engine.trade.my_orders.side_effect = finish_read_after_sync
        with self.assertRaises((ValueError, MarketAPIError)):
            self.engine.publish_prepared({'confirm': True, 'plan_id': plan['plan_id']})
        self.engine.trade.my_orders.assert_called()
        self.engine.trade.publish.assert_not_called()

    def test_incomplete_inventory_cannot_be_confirmed_as_a_full_snapshot(self):
        plan = self.plan()
        self.assertTrue(plan['drafts'])
        self.engine.snapshot.verified_for_trading = False
        with self.assertRaises((ValueError, MarketAPIError)):
            self.engine.publish_prepared({'confirm': True, 'stock_confirmed': True,
                                          'plan_id': plan['plan_id']})
        with self.assertRaises(ValueError):
            self.plan()
        self.engine.trade.publish.assert_not_called()


    def add_bundle(self, price=48, name='test_prime_set', barrel_count=2, with_stock=True):
        if with_stock:
            self.barrel = Item('barrel', 'MiscItems', '/Lotus/Barrel', barrel_count,
                               slug='test_barrel', name='Ствол', tradable=True, market_id='b',
                               price_checked=time.time(), best_sell=12)
            self.blueprint = Item('blueprint', 'Recipes', '/Lotus/Blueprint', 1,
                                  slug='test_blueprint', name='Чертёж', tradable=True, market_id='p',
                                  price_checked=time.time(), best_sell=9)
            self.load_items(self.barrel, self.blueprint)
            self.engine.catalog = [dict(id=i.market_id, slug=i.slug, gameRef=i.game_ref,
                                        quantityInSet=n, tradable=True, i18n={'ru':{'name':i.name}})
                                   for i, n in [(self.barrel, 2), (self.blueprint, 1)]]
        self.engine.catalog.append(dict(id=name, slug=name, setRoot=True, tradable=True, setParts=['b','p']))
        self.engine.price_cache.save(Item('root', 'PrimeSet', '', 0, market_id=name, slug=name,
                                          best_sell=price, price_checked=time.time()))

    def test_set_consumes_each_member_once_and_only_publishes_the_root(self):
        self.add_bundle()
        inventory = copy.deepcopy(self.engine.items)
        plan = self.plan()
        group, = plan['sets']
        self.assertEqual((group['parts_price'], group['price'], group['choice']), (33, 48, 'set'))
        self.assertEqual([d['slug'] for d in plan['drafts']], ['test_prime_set'])
        self.assertEqual(inventory, self.engine.items)
        self.engine.trade.publish.assert_not_called()
        self.engine.publish_prepared({'confirm':True, 'plan_id':plan['plan_id']})
        draft, item = self.engine.trade.publish.call_args.args
        self.assertEqual((item.market_id, draft.quantity, draft.platinum), ('test_prime_set', 1, 48))
        self.assertEqual(inventory, self.engine.items)

    def test_split_is_indivisible_at_limit_and_multiplies_part_quantities(self):
        self.add_bundle(price=30)
        self.assertEqual(self.plan(limit=1)['drafts'], [])
        plan = self.plan(limit=2)
        self.assertEqual(plan['sets'][0]['choice'], 'parts')
        self.assertEqual([(d['key'], d['quantity']) for d in plan['drafts']], [('barrel', 2), ('blueprint', 1)])
        self.assertEqual(sum(d['platinum_total'] for d in plan['drafts']), 33)
        self.engine.publish_prepared({'confirm':True, 'plan_id':plan['plan_id']})
        self.assertEqual([c.args[0].market_id for c in self.engine.trade.publish.call_args_list], ['b', 'p'])

    def test_competing_sets_cannot_reuse_the_same_parts(self):
        self.add_bundle()
        self.add_bundle(name='other_prime_set', price=57, with_stock=False)
        plan = self.plan()
        self.assertEqual([d['slug'] for d in plan['drafts']], ['other_prime_set'])
        self.assertEqual(sum(bool(g['choice']) for g in plan['sets']), 1)

    def test_reserve_set_partial_shortage_and_manual_conflict_survive_resync(self):
        self.add_bundle(barrel_count=1)
        plan = self.plan(set={'slug':'test_prime_set', 'quantity':1},
                         item=dict(key='barrel', manual=1, craft=0, mastery=0, keep_last=False))
        barrel, blueprint = plan['rows']
        self.assertEqual((barrel['sets'], barrel['reserved'], barrel['available']), (2, 1, 0))
        self.assertIn('Не хватает', barrel['reason'])
        self.assertEqual((blueprint['reserved'], blueprint['available']), (1, 0))
        self.assertFalse(plan['drafts'])
        self.barrel.quantity = 3
        self.assertFalse(self.plan()['drafts'])
        self.assertEqual(self.plan(set={'slug':'test_prime_set', 'quantity':0})['sets'][0]['choice'], 'set')

    def test_hidden_set_sell_and_part_sell_rechecked_before_post(self):
        self.add_bundle()
        before = self.plan()
        self.orders.append(dict(id='set-order', type='sell', itemId='test_prime_set', visible=False, quantity=1))
        with self.assertRaises(ValueError):
            self.engine.publish_prepared({'confirm':True, 'plan_id':before['plan_id']})
        plan = self.plan()
        self.assertFalse(plan['drafts'])
        self.assertEqual([r['listed'] for r in plan['rows']], [2,1])
        with self.assertRaises(ValueError):
            self.engine.publish({'key':'barrel', 'quantity':1, 'platinum':10})
        self.orders[:] = [order(self.barrel, 'sell', 1)]
        plan = self.plan()
        self.assertEqual(plan['sets'][0]['available'], 0)
        self.assertNotIn('test_prime_set', [d['slug'] for d in plan['drafts']])
        self.engine.trade.publish.assert_not_called()

    def test_no_silent_split_with_missing_price_or_unknown_reserved_composition(self):
        self.add_bundle(price=None)
        plan = self.plan()
        self.assertFalse(plan['drafts'])
        self.assertIsNone(plan['sets'][0]['price'])
        self.assertIn('неизвестна', plan['sets'][0]['reason'])
        self.plan(set={'slug':'test_prime_set', 'quantity':1})
        self.engine.catalog[-1].pop('setParts')
        blocked = self.plan()
        self.assertTrue(blocked['warning'])
        self.assertFalse(blocked['sets'][0]['known'])
        self.assertIsNone(blocked['sets'][0]['available'])
        self.assertFalse(blocked['drafts'])
        self.assertFalse(blocked['can_publish'])

    def test_unavailable_or_invalid_orders_never_imply_zero_listed(self):
        for bad in ([order(self.item, 'sell', 1, rank='1')],
                    [dict(type='sell',itemId='gone',quantity=2)],
                    [order(self.item, 'sell', None)], TimeoutError()):
            with self.subTest(bad=bad):
                self.engine.trade.my_orders.side_effect = [bad]
                result = self.plan()
                self.assertIsNone(result['rows'][0]['listed'])
                self.assertTrue(result['warning'])
                self.assertFalse(result['drafts'])

    def test_close_cannot_reoffer_sold_copies_without_sync(self):
        self.orders[:] = [order(self.item, 'sell', 8)]
        self.engine.trade.close_order.side_effect = lambda *a: self.orders.clear()
        self.engine.close_order({'id':self.orders[0]['id'], 'quantity':8})
        self.assertFalse(self.plan()['can_publish'])
        with self.assertRaises(ValueError):
            self.engine.publish(dict(key=self.item.key, quantity=1, platinum=9))
        self.engine.trade.publish.assert_not_called()

    def test_reimport_cannot_reset_sale_even_after_restart(self):
        from tests.inventory.test_inventory_provider050 import full_root
        from market_stock import snapshot_issue
        root = full_root()
        part = root['MiscItems'][0]
        part['ItemCount'] = 1
        source = self.directory / 'inventory.json'
        sold = int(time.time()) - 90

        def load(stamp, indent=None, helper=False):
            root['LastInventorySync'] = {'$oid': f'{stamp:08x}' + '0'*16 if stamp else 'bad'}
            source.write_text(json.dumps(root, indent=indent, sort_keys=bool(indent)))
            os.utime(source, (sold + 30, sold + 30))
            self.engine.catalog = [dict(gameRef=part['ItemType'], id='part', slug='part', tradable=True)]
            with patch('electron_bridge.save_last_snapshot'):
                if helper:
                    from inventory_provider import load_inventory_file
                    with (patch('electron_bridge.ensure_helper'),
                          patch('electron_bridge.acquire_with_helper', return_value=load_inventory_file(source))):
                        self.engine.sync_helper({})
                else:
                    self.engine.import_inventory({'path': str(source)})
            return self.engine.items[0]

        item = load(sold - 20)
        initial = self.engine.snapshot.fingerprint
        self.assertFalse(snapshot_issue(self.engine))
        self.orders[:] = [order(item, 'sell', 1)]
        self.engine.trade.close_order.side_effect = lambda *a: self.orders.clear()
        with patch('electron_bridge.time.time', return_value=sold):
            self.engine.close_order({'id': self.orders[0]['id'], 'quantity': 1})
        for restart, indent in [(False, None), (False, 4), (True, None), (True, 2)]:
            if restart:
                self.engine = self.new_engine()
            item = load(sold - 20, indent)
            with self.assertRaisesRegex(ValueError, 'обмена'):
                self.engine.publish(dict(key=item.key, quantity=1, platinum=9))
            self.engine.trade.publish.assert_not_called()
            self.assertEqual(self.engine.snapshot.fingerprint, initial)
        for stamp in (None, sold - 30, sold, sold + 3600):
            load(stamp, helper=True)
            self.assertTrue(snapshot_issue(self.engine))
        load(sold + 1, helper=True)
        self.assertFalse(snapshot_issue(self.engine))
        self.engine = self.new_engine()
        load(sold - 20, 1)
        self.assertTrue(snapshot_issue(self.engine))

    def test_sell_increase_checked_against_same_get_that_precedes_patch(self):
        self.plan(item=dict(key=self.item.key, manual=6, craft=0, mastery=0, keep_last=False))
        self.engine.trade = WFMTradeClient()
        self.engine.trade._token = 'offline'
        self.addCleanup(self.engine.trade.disconnect)
        current = order(self.item, 'sell', 1)
        with patch.object(self.engine.trade, '_request', return_value=[current]) as http:
            with self.assertRaises(ValueError):
                self.engine.update_order(dict(id=current['id'],quantity=4))
        self.assertEqual(http.call_count, 1)
        self.assertEqual(http.call_args.args, ('GET', '/orders/my'))

    def test_changed_recipe_requires_another_confirmation_at_same_price(self):
        self.add_bundle(barrel_count=3)
        plan = self.plan()
        self.engine.catalog[0]['quantityInSet'] = 3
        with self.assertRaises(ValueError):
            self.engine.publish_prepared({'confirm':True, 'plan_id':plan['plan_id']})
        self.engine.trade.publish.assert_not_called()

    def test_corrupt_rules_and_invalid_inputs_cannot_clear_a_saved_reserve(self):
        rule = dict(key=self.item.key, manual=3, craft=0, mastery=0, keep_last=False)
        self.plan(item=rule)
        for value in (True, -1, 0.1, '1', 10000):
            with self.assertRaises(ValueError):
                self.plan(item=dict(rule, manual=value))
        self.assertEqual(self.plan()['rows'][0]['reserved'], 3)
        (self.directory / 'sale_reserves_v1.json').write_text('{', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'резервы'):
            self.plan()
        with self.assertRaisesRegex(ValueError, 'резервы'):
            self.engine.publish(dict(key=self.item.key, quantity=7, platinum=9))
        self.engine.trade.publish.assert_not_called()

    def test_missing_mod_ids_and_inactive_loadouts_never_enter_stock(self):
        from core import snapshot_from_root
        from snapshot_cache import load_last_snapshot, save_last_snapshot
        def instance(uid):
            return dict(ItemType='/Lotus/Mods/A', ItemId=uid, UpgradeFingerprint={'lvl':1})
        snap = snapshot_from_root({'MiscItems':[], 'Upgrades':[instance('a'), instance('b'), instance(None)],
                                   'Suits':[{'Configs':[{}, {'Upgrades':[{'ItemId':{'$oid':'a'}}]}]}]})
        it, = snap.items
        self.assertEqual((it.quantity, it.equipped_quantity, it.unverified_quantity), (1,1,1))
        path = self.directory / 'test.json'
        save_last_snapshot(snap, path)
        self.assertEqual(load_last_snapshot(path)[0].items[0].unverified_quantity, 1)
        it.slug, it.market_id, it.max_rank, it.tradable = 'exact', 'exact', 5, True
        it.best_sell, it.price_checked = 8, time.time()
        self.load_items(it)
        row, = self.plan()['rows']
        self.assertEqual((row['total'],row['equipped'],row['unverified'],row['available']), (3,1,1,1))
        with self.assertRaises(ValueError):
            self.engine.publish(dict(key=it.key,quantity=2,platinum=8))
        self.engine.trade.publish.assert_not_called()


if __name__ == '__main__':
    unittest.main()
