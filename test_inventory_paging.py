"""Offline large-inventory IPC regressions; no helper, catalog network or WFM."""
import json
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
