"""Offline large-inventory IPC regressions; no helper, catalog network or WFM."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from inventory_paging import InventoryValuation
from inventory_prices import InventoryPriceCache, PRICE_TTL, MAX_STALE_AGE
from snapshot_cache import load_last_snapshot
import threading
import unittest
from unittest.mock import patch
from core import Item
from electron_bridge import Engine


def fixture(count=4000, chars=240):
    engine = Engine.__new__(Engine)
    engine.lock = threading.RLock()
    engine._sales_changed_at = 0
    engine._catalog_refresh_lock = threading.Lock()
    engine._catalog_stamp = None
    engine.snapshot = engine._art_index_source = None
    engine._art_index = {}
    engine.market_by_id = {}
    engine.market_by_slug = {}
    engine.catalog = []
    engine.items = [
        Item(key=f'row:{i}', source='RawUpgrades', game_ref=f'/Lotus/Mods/Mod{i:04}',
             quantity=i % 5 + 1, name=f'Мод {i:04}', slug=f'slug_{i:04}', market_id=f'id_{i}',
             rank=i % 7, best_sell=i, best_buy=count-i, price_checked=1234)
        for i in range(count)]
    engine.metadata = {i.game_ref.lower(): {'category': 'Mods', 'imageName': 'mod.png',
                       'description_ru': 'Ж' * chars, 'stats_ru': ['Мощь' * 24]} for i in engine.items}
    engine.state = lambda: {'inventory_count': len(engine.items)}
    return engine


class InventoryPaging(unittest.TestCase):
    def test_portfolio_excludes_unbound_and_offline_reference_quotes_even_after_restart(self):
        with TemporaryDirectory() as tmp:
            now = 1_800_000_000
            root = Path(tmp)
            items = fixture(3).items
            cache = InventoryPriceCache(root / 'quotes.json', lambda: now)
            book = InventoryValuation(root / 'valuation.json')
            for n, item in enumerate(items):
                item.slug = item.market_id = 'item' + str(n)
                item.best_sell, item.price_checked, item.quantity = 100, now, 2
            items[0].sell_per_trade = 2
            items[1].market_candidate_slug, items[1].slug, items[1].market_id = 'hint', '', ''
            items[2].price_scope = 'visible'
            for item in items:
                cache.save(item)
            before = book.calculate(items, {}, cache, bound=True)
            self.assertEqual((before['value'], before['referenceItems'], before['pricedItems']), (100, 2, 1))
            self.assertEqual((before['freshItems'], before['unpricedItems'], len(before['top'])), (1, 2, 1))
            for item in items:
                item.market_id = item.slug = item.market_candidate_slug = ''
            after = InventoryValuation(root / 'valuation.json').calculate(items, {}, cache, bound=False)
            self.assertEqual(before, after)
            self.assertTrue(all(not item.market_id for item in items))

    def test_cold_valuation_paging_restart_and_local_changes(self):
        with TemporaryDirectory() as tmp, patch('electron_bridge.CACHE_DIR', Path(tmp)), \
                patch('electron_bridge.fetch_top_orders', side_effect=AssertionError('network')), \
                patch('electron_bridge.load_catalog', side_effect=AssertionError('network')):
            root = Path(tmp)
            now = 1_800_000_000
            events = []
            prices = root / 'quotes.json'
            path = root / 'valuation.json'
            originals = fixture(205).items
            originals[100].quantity = 0
            rows = [dict(source=i.source, game_ref=i.game_ref, quantity=i.quantity,
                         equipped_quantity=0, rank=i.rank, name_ru=i.name) for i in originals]
            snapshot = root / 'snapshot.json'
            snapshot.write_text(json.dumps(dict(schema=1, items=rows)))
            catalog = root / 'market_items.json'
            catalog.write_text(json.dumps([dict(gameRef=i.game_ref, id=i.market_id, slug=i.slug)
                                           for i in originals]))

            def start():
                engine = fixture(0)
                engine.items = load_last_snapshot(snapshot)[0].items
                engine.price_cache = InventoryPriceCache(prices, lambda: now, on_update=lambda: events.append(1))
                engine.valuation = InventoryValuation(path)
                return engine

            def read():
                answer = e.dispatch('inventory', dict(valuation_only=True))
                self.assertNotIn('items', answer)
                return answer['valuation']

            e = start()
            first, last = originals[0], originals[-1]
            first.best_sell, first.price_checked = 12, now
            last.best_sell, last.sell_per_trade, last.price_checked = 100, 2, now-PRICE_TTL-1
            for i in (first, last, originals[100]):
                e.price_cache.save(i)
            with patch.object(e, '_row', side_effect=AssertionError('page projection')):
                stats = read()
            self.assertEqual(stats['value'], 262)
            self.assertEqual(stats['top'][0]['price'], 50)
            self.assertEqual((stats['totalItems'], stats['pricedItems'], stats['unpricedItems']), (204, 2, 202))
            self.assertEqual((stats['freshItems'], stats['staleItems'], stats['coverage']), (1, 1, 1))
            for args in [dict(page=1), dict(page=2), dict(category='prime'), dict(keyword='no match')]:
                self.assertNotIn('valuation', e.inventory(dict(args, page_only=True)))
                self.assertEqual(read(), stats)

            catalog.unlink()
            e = start()
            with patch('inventory_paging._valuation', side_effect=AssertionError('cache miss')):
                self.assertEqual(read(), stats)
            self.assertFalse(e.items[0].market_id)
            last.best_sell, last.price_checked = 40, now
            e.price_cache.save(last)
            self.assertEqual(len(events), 4)
            self.assertEqual(read()['value'], 112)
            e.items[-1].quantity = 2
            self.assertEqual(read()['value'], 52)
            now += PRICE_TTL+1
            self.assertEqual(read()['staleItems'], 2)
            now += MAX_STALE_AGE
            self.assertEqual(read()['pricedItems'], 0)
            self.assertEqual(read()['top'], [])

    def test_mod_illustration_is_shared_without_importing_variant_stats_or_market_frames(self):
        e = fixture(1)
        item = e.items[0]
        item.name = 'Quick Thinking'
        row = dict(id=item.market_id, gameRef=item.game_ref, tags=['mod', 'rare', 'warframe'],
                   i18n={'en': {'name': item.name, 'icon': 'full-card.png'}})
        e.market_by_id[item.market_id] = row
        beginner = dict(name=item.name, category='Mods', rarity='Common', imageName='clean.jpg',
                        fusionLimit=3, baseDrain=4, description_ru='Учебный вариант')
        e.metadata = {'beginner': beginner}
        detail = e._row(item)
        self.assertEqual(detail['images'], ['clean.jpg'])
        self.assertEqual(e._row(item, details=False)['images'], detail['images'])
        self.assertEqual(detail['rarity'], 'Rare')
        self.assertEqual((detail['fusion_limit'], detail['base_drain'], detail['description']), (None, None, ''))
        e.metadata = {'beginner': beginner, 'other': dict(beginner, imageName='other.jpg')}
        self.assertEqual(e._row(item)['images'], [])
        e.metadata = {'beginner': beginner}
        row['gameRef'] = '/Lotus/Other'
        self.assertEqual(e._row(item)['images'], [])
        self.assertIsNone(e._row(item)['rarity'])
        e.metadata = {item.game_ref.lower(): dict(beginner, imageName='original.jpg')}
        self.assertEqual(e._row(item)['images'], ['original.jpg'])
        self.assertEqual(e._row(item)['rarity'], 'Common')

    def test_late_russian_metadata_and_original_names_find_the_same_inventory_item(self):
        e = fixture(2)
        item = e.items[0]
        from core import attach_catalog
        row = dict(id='wfm-id', slug='unrelated_listing', gameRef=item.game_ref,
                   i18n={'en': {'name': 'Market Title'}, 'ru': {'name': 'Название на рынке'}},
                   search_aliases=['Название из чата'])
        item.game_name = 'WFCD Original Title'
        attach_catalog([item], [row])
        e.metadata[item.game_ref.lower()].update(name='WFCD Original Title', name_ru='Игровой перевод')
        for term in ('WFCD Original Title', 'Market Title', 'игровой перевод', 'из чата', 'на рынке'):
            result = e.dispatch('inventory', {'keyword':term})
            self.assertEqual([x['key'] for x in result['items']], [item.key])
            self.assertEqual(result['items'][0]['name'], 'Название на рынке')
        self.assertEqual((item.name_ru, item.name_en), ('Название на рынке', 'Market Title'))

    def test_large_page_never_projects_whole_inventory(self):
        e = fixture(4205)
        with patch.object(e, '_row', wraps=e._row) as project:
            result = e.dispatch('inventory', dict(category='mods', sort='name', page=42))
        self.assertLessEqual(project.call_count, 5)
        self.assertEqual(result['total'], 4205)
        self.assertEqual([x['key'] for x in result['items']], [f'row:{i}' for i in range(4200,4205)])
        self.assertNotIn('description', result['items'][0])
        self.assertNotIn('stats', result['items'][0])
        self.assertEqual(e.dispatch('detail', {'key':'row:4204'})['description'], 'Ж' * 240)
        wire = json.dumps(e.dispatch('inventory', {}), ensure_ascii=True)
        self.assertLess(len(wire), 250_000)

    def test_server_query_counts_and_sort_across_pages(self):
        e = fixture(220)
        e.items[-1].source = 'Recipes'
        for keyword in ('0219', 'SLUG_0219', '/lotus/mods/mod0219'):
            self.assertEqual(e.dispatch('inventory', {'keyword':keyword})['items'][0]['key'], 'row:219')
        self.assertEqual(e.dispatch('inventory', {'category':'prime'})['total'], 1)
        second=e.dispatch('inventory', {'category':'mods','sort':'sell','page':1})
        self.assertEqual(second['items'][0]['key'], 'row:118')
        self.assertEqual(second['priced'], 219)
        self.assertEqual(second['valuation']['totalItems'], 220)
        self.assertEqual(second['valuation']['top'][0]['name'], 'Мод 0219')
        self.assertEqual(e.dispatch('inventory', {'sort':'buy'})['items'][0]['key'], 'row:0')
        self.assertEqual(e.dispatch('inventory', {'sort':'quantity'})['items'][0]['key'], 'row:4')
        e.items[1].best_sell=9999
        updated=e.dispatch('inventory', {'sort':'sell'})
        self.assertEqual(updated['items'][0]['key'], 'row:1')
        self.assertEqual(updated['valuation']['top'][0]['name'], 'Мод 0001')
        self.assertEqual(e.dispatch('inventory', {'keyword':'not found','page':60})['page'], 0)
        self.assertEqual(e.dispatch('inventory', {'summary_only':True})['items'], [])
        for bad in ({'page_size':4000}, {'category':'bogus'}, {'page':-1}, {'keyword':[]}, {'sort':'bogus'}):
            with self.assertRaises(ValueError):
                e.dispatch('inventory', bad)

    def test_russian_collation_and_stable_variant_keys(self):
        names = ['Mod.1', 'A', 'Ёж', 'Жар', '_Mod', 'Еж', 'Ёжик', 'Mod_1', 'Йод', 'Иод', '-Mod', 'Еж']
        e = fixture(len(names))
        for item, name in zip(e.items, names):
            item.name = name
        rows = e.inventory({'sort':'name'})['items']
        self.assertEqual([x['name'] for x in rows],
                         ['_Mod','-Mod','Еж','Еж','Ёж','Ёжик','Жар','Иод','Йод','A','Mod_1','Mod.1'])
        self.assertEqual([x['key'] for x in rows if x['name']=='Еж'], ['row:5','row:11'])

    def test_bulk_sync_import_and_catalog_never_emit_a_full_snapshot(self):
        from types import SimpleNamespace
        from tempfile import NamedTemporaryFile
        e = fixture(4205)
        snap = SimpleNamespace(items=e.items,verified_for_trading=False)
        with patch.object(e, '_bind_catalog'), patch('electron_bridge.ensure_helper'), \
             patch('electron_bridge.acquire_with_helper',return_value=snap):
            data = e.sync_helper({'invalidate_only':True})
        self.assertTrue(data['invalidated'])
        self.assertNotIn('items', data)
        with NamedTemporaryFile() as f, patch.object(e, '_bind_catalog'), \
             patch('electron_bridge.load_inventory_file',return_value=snap):
            legacy = e.import_inventory({'path':f.name})
        self.assertEqual(len(legacy['items']),100)
        self.assertEqual(legacy['total'],4205)
        with patch.object(e,'_bind_catalog'), patch.object(e,'_reconcile_relic_auto'), \
             patch('electron_bridge.read_catalog_cache',return_value=(None,None)), \
             patch('electron_bridge.load_catalog',return_value=[]), patch('electron_bridge.catalog_index'):
            self.assertTrue(e.sync_catalog({'invalidate_only':True})['invalidated'])

    def test_new_snapshot_rejects_late_quote_for_same_key(self):
        e=fixture(2)
        old=e.items[0]
        from dataclasses import replace
        e.items=[replace(old)]
        with patch('electron_bridge.send') as send:
            e._emit_quote(old)
            send.assert_not_called()
            e._emit_quote(e.items[0])
            self.assertEqual(set(send.call_args.args[0]['value']),{'key','sell','buy','price_scope','price_checked'})
