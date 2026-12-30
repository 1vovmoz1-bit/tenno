import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from item_database import load_database, TTL
from mod_localization import load_mod_russian


class GameGuideTest(unittest.TestCase):
    def test_public_guide_description_matches_russian_database(self):
        from item_database import guide_catalog
        rows = [dict(name='Corvas', description='English', description_ru='Пушка'),
                dict(name='Other', description='English')]
        first, second = guide_catalog(rows, None, [], [])['items']
        self.assertEqual(first, dict(name='Corvas', description='Пушка'))
        self.assertEqual(second, dict(name='Other'))


    def test_first_offline_launch_is_searchable_without_synthetic_game_ids_or_images(self):
        with tempfile.TemporaryDirectory() as tmp, patch('item_database.urlopen') as network:
            rows, missing = load_database(Path(tmp), local_only=True)
            network.assert_not_called()
            self.assertIn('Primary', missing)
            fish = next(row for row in rows if row['name'] == 'Norg')
            self.assertEqual(fish['search_alias'], 'Норг')
            self.assertEqual(fish['ref'], 'guide:norg')
            self.assertIn('Peram', fish['equipment'])
            self.assertNotIn('image', fish)
            self.assertEqual(next(r for r in rows if r['name']=='Pyrol')['refinement'], 'Pyrotic Alloy')
            self.assertEqual(next(r for r in rows if r['name']=='Azurite')['refinement'], 'Tear Azurite')

    def test_stale_wfcd_cache_merges_exact_species_and_preserves_equipment_offline(self):
        with tempfile.TemporaryDirectory() as tmp, patch('item_database.urlopen',side_effect=OSError('offline')):
            directory=Path(tmp)
            for name,rows in [('Fish',[{'ref':'/Lotus/Norg','name':'Norg','category':'Fish','image':'Norg.png'}]),
                              ('Primary',[{'ref':'/Lotus/Braton','name':'Braton','category':'Primary'}])]:
                file=directory/(name+'.json')
                file.write_text(json.dumps(rows),encoding='utf-8')
                os.utime(file,(TTL,TTL))
            for local_only in (True,False):
                stale=[]
                rows,missing=load_database(directory,local_only=local_only,stale=stale)
                self.assertEqual(set(stale),{'Fish','Primary'})
                self.assertIn('Melee',missing)
                fish=[r for r in rows if r['name']=='Norg']
                self.assertEqual(len(fish),1)
                self.assertEqual(fish[0]['image'],'Norg.png')
                self.assertEqual(fish[0]['ref'],'/Lotus/Norg')
                self.assertIn('Peram',fish[0]['equipment'])
                self.assertTrue(any(r['name']=='Braton' for r in rows))

    def test_russian_gear_names_use_shared_disk_locale_without_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            file=Path(tmp)/'locale.json'
            file.write_text(json.dumps({'_format':2,'items':{'/lotus/braton':{'name_ru':'Брэйтон'}}}))
            with patch('mod_localization.urlopen') as network:
                self.assertEqual(load_mod_russian(['/Lotus/Braton'],file=file,cache_only=True),
                                 {'/lotus/braton':{'name_ru':'Брэйтон'}})
                network.assert_not_called()


class GuideRelicTest(unittest.TestCase):
    def setUp(self):
        import threading
        from electron_bridge import Engine
        from unittest.mock import Mock
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch('relic_contents.CACHE_DIR', self.root))
        self.enterContext(patch('electron_bridge.CACHE_DIR', self.root))
        self.enterContext(patch('relic_planner_v2.bridge.CACHE_DIR', self.root))
        self.network = self.enterContext(patch('relic_contents.urlopen', side_effect=AssertionError('WFCD')))
        self.enterContext(patch('core.request_json', side_effect=AssertionError('WFM')))
        self.database = self.enterContext(patch('item_database.load_database', return_value=([], [])))
        self.engine = Engine.__new__(Engine)
        self.engine.lock = threading.RLock()
        self.engine.catalog = []
        self.engine.relic_prices = Mock(ttl=100)
        self.engine.relic_prices.snapshot.return_value = {}
        self.engine.price_cache = Mock()
        self.engine.price_cache.get.return_value = None

    def guide(self, **args):
        return self.engine.item_database(dict(guide_only=True, **args))

    def test_guide_includes_public_catalog_even_without_game_ref_and_keeps_detail_rows(self):
        self.database.return_value = ([dict(category='Primary', name='Braton', ref='/Lotus/Braton',
                                          acquisition='Магазин', tradable=True)], [])
        self.engine.catalog = [
            dict(id='1', slug='braton', gameRef='/Lotus/StoreItems/Braton',
                 i18n={'en':{'name':'Braton'}, 'ru':{'name':'Брэйтон'}}),
            dict(id='2', slug='example_mod', owned=True, i18n={'en':{'name':'Example Mod'},'ru':{'name':'Пример'}}),
            dict(id='3', slug='bad/path', i18n={'en':{'name':'Invalid'}}),
            dict(id='4', slug='lith_a1_relic', i18n={'en':{'name':'Lith A1 Relic'}}),
        ]
        with patch('mod_localization.load_mod_russian',return_value={}):
            result = self.guide(local_only=True)
            rows = [r for r in result['items'] if r['category']!='Relics']
            self.assertEqual([r['name'] for r in rows],['Braton','Example Mod'])
            self.assertEqual(rows[0]['name_ru'],'Брэйтон')
            self.assertEqual(rows[0]['acquisition'],'Магазин')
            self.assertEqual(rows[1]['name_ru'],'Пример')
            self.assertEqual(rows[1]['market'],'https://warframe.market/items/example_mod')
            self.assertNotIn('owned',rows[1])
            self.engine.catalog[1]['i18n']['ru']['name']='Другой'
            updated=self.guide(local_only=True,known_revision=result['revision'])
            self.assertNotEqual(updated['revision'],result['revision'])
            self.assertEqual(len([r for r in updated['items'] if r['name']=='Lith A1']),1)

    def test_unique_english_market_alias_enriches_cold_guide_without_merging_ambiguity(self):
        rich = dict(category='Fish', name='Namaes', ref='/Lotus/Types/Items/Fish/Namaes',
                    habitat='Дувири', tradable=True)
        other = dict(category='Fish', name='Haav', ref='/Lotus/Haav', name_ru='Старое имя')
        dups = [dict(category='Fish', name='Example', ref='/Lotus/Example'+str(i))
                for i in range(2)]
        unique = dict(category='Fish', name='Xiran', ref='/Lotus/Fish/Xiran')
        self.database.return_value = ([rich, other, *dups, unique], [])
        self.engine.catalog = [
            dict(id='1', slug='namaes', gameRef='/Lotus/Types/Gameplay/DuviriFish/Namaes',
                 i18n={'en':{'name':'Namaes'}, 'ru':{'name':'Намэс'}}),
            dict(id='2', slug='haav', gameRef='/Lotus/OtherHaav',
                 i18n={'en':{'name':'Haav'}, 'ru':{'name':'Хаав'}}),
            dict(id='3', slug='example', i18n={'en':{'name':'Example'}, 'ru':{'name':'Пример'}}),
            dict(id='4', slug='xiran_a', i18n={'en':{'name':'Xiran'}, 'ru':{'name':'Ксиран'}}),
            dict(id='5', slug='xiran_b', i18n={'en':{'name':'Xiran'}, 'ru':{'name':'Другое'}}),
        ]
        with patch('mod_localization.load_mod_russian',return_value={}):
            rows = self.guide(local_only=True)['items']
        matches = [r for r in rows if r['name'] == 'Namaes']
        self.assertEqual(len(matches), 1)
        self.assertEqual((matches[0]['ref'], matches[0]['name_ru']), (rich['ref'], 'Намэс'))
        self.assertEqual(matches[0]['habitat'], 'Дувири')
        self.assertEqual(next(r for r in rows if r['name']=='Haav')['name_ru'], 'Старое имя')
        ambiguous = [r for r in rows if r['name']=='Example']
        self.assertEqual(len(ambiguous), 3)
        self.assertTrue(all(not r.get('name_ru') for r in ambiguous if r['category']=='Fish'))
        self.assertEqual(next(r for r in ambiguous if r['category']=='Market')['name_ru'], 'Пример')
        xiran = [r for r in rows if r['name']=='Xiran']
        self.assertEqual(len(xiran), 3)
        self.assertFalse(next(r for r in xiran if r['category']=='Fish').get('name_ru'))
        self.assertEqual({r['name_ru'] for r in xiran if r['category']=='Market'}, {'Ксиран','Другое'})
        self.network.assert_not_called()

    def test_market_guide_uses_cached_russian_details_by_game_ref(self):
        self.engine.catalog = [dict(id='1', slug='example_mod', gameRef='/Lotus/StoreItems/Mods/Example',
                                    i18n={'en':{'name':'Example Mod'}})]
        translations={'/lotus/mods/example':dict(name_ru='Пример',description_ru='Описание мода')}
        with patch('mod_localization.load_mod_russian',return_value=translations) as locale:
            result = self.guide(local_only=True)
            locale.assert_called_once_with(['/lotus/mods/example'],cache_only=True)
            item=next(r for r in result['items'] if r['category']=='Market')
            self.assertEqual((item['name_ru'], item['description']),('Пример','Описание мода'))

    def test_public_relic_catalog_merges_disk_market_cache_and_bundled_requiem(self):
        rows = [dict(id='1', slug='lith_a1_relic'), dict(id='2', slug='other'),
                dict(id='3', slug='other_relic', i18n={'en': {'name':'Meso B2 Relic'}})]
        (self.root / 'market_items.json').write_text(json.dumps(rows))
        for filename in ('Lith_A1', 'Axi_Z12', 'Neo_Eterna', 'Requiem_V', 'bad'):
            (self.root / (filename + '.json')).touch()
        result = self.guide(local_only=True)
        items = result['items']
        self.assertEqual(len(items), 8)
        self.assertEqual(len({r['ref'] for r in items}), 8)
        self.assertEqual({r['name'] for r in items}, {'Lith A1', 'Meso B2', 'Axi Z12', 'Requiem I',
                         'Requiem II', 'Requiem III', 'Requiem IV', 'Requiem Eterna'})
        self.assertTrue(all(r['category'] == 'Relics' and r['search_alias'] and r['name_ru'] for r in items))
        self.assertTrue(self.guide(known_revision=result['revision'])['unchanged'])
        (self.root / 'Neo_C3.json').touch()
        self.assertNotEqual(self.guide(known_revision=result['revision'])['revision'], result['revision'])
        self.network.assert_not_called()
        self.engine.snapshot = None
        self.assertEqual(self.engine.item_database({'local_only':True})['items'], [])

    def test_requiem_tables_use_only_public_fields_without_inventory_or_network(self):
        eterna = self.guide(guide_relic='Requiem Eterna')
        self.assertEqual(set(eterna), {'tables'})
        table, = eterna['tables']
        self.assertEqual(set(table), {'state', 'rewards'})
        self.assertEqual(table['state'], 'Unrefinable')
        self.assertEqual([r['chance'] for r in table['rewards']], [12.5] * 8)
        self.assertEqual(table['rewards'][0], dict(name_ru='Лок', name_en='Lohk', chance=12.5,
                                                   price=None, expires=None))
        legacy = self.guide(guide_relic='Requiem I')['tables']
        self.assertEqual([row['rewards'][1]['chance'] for row in legacy], [11, 13, 17, 20])
        self.database.assert_not_called()
        self.network.assert_not_called()
        self.engine.relic_prices.schedule.assert_not_called()

    def test_exact_requiem_link_only_and_explicitly_stale_price_is_hidden(self):
        self.engine.catalog = [dict(id='1', slug='lohk'), dict(id='2', slug='xata', gameRef='/Lotus/Other')]
        self.engine.relic_prices.snapshot.return_value = dict(sell=7, checked=990, status='stale')
        with patch('relic_planner_v2.time.time', return_value=1000):
            rewards = self.guide(guide_relic='Requiem Eterna')['tables'][0]['rewards']
        self.engine.relic_prices.snapshot.assert_called_once_with('lohk')
        self.assertTrue(all(row['price'] is None and row['expires'] is None for row in rewards))

    def test_rejects_noncanonical_detail_before_database_or_network(self):
        for name in (None, 42, [], '../Lith A1', 'Lith A1 Radiant', 'Requiem IIII', 'Neo Eterna', 'Lith A1 '):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.guide(guide_relic=name)
        self.database.assert_not_called()
        self.network.assert_not_called()

    def test_one_wfcd_fetch_and_only_current_verified_unit_prices(self):
        import io
        self.engine.catalog = [dict(id='1', slug='lex_prime_barrel',
                                    i18n={'en': {'name':'Lex Prime Barrel'}, 'ru': {'name':'Лекс Прайм: Ствол'}})]
        self.engine.relic_prices.snapshot.return_value = dict(sell=7, checked=980)
        self.engine.price_cache.get.return_value = dict(sell=9, timestamp=990)
        lookup = dict(guide_relic='Lith A1')
        self.assertEqual(self.guide(**lookup, local_only=True), {'tables': []})
        drops = {state: [dict(itemName='Lex Prime Barrel', chance=chance)] for
                 state, chance in [('Intact', 2), ('Radiant', 10)]}
        self.network.side_effect = [io.BytesIO(json.dumps(dict(tier='Lith', relicName='A1', rewards=drops)).encode())]
        with patch('relic_planner_v2.time.time', return_value=1000):
            tables = self.guide(**lookup)['tables']
            self.assertEqual([t['state'] for t in tables], ['Intact', 'Radiant'])
            self.assertEqual(tables[1]['rewards'], [dict(name_ru='Лекс Прайм: Ствол', name_en='Lex Prime Barrel',
                                                         price=9, expires=1090, chance=10)])
            self.engine.relic_prices.snapshot.assert_called_once_with('lex_prime_barrel')
            self.engine.price_cache.get.return_value = None
            for stamp in (900, None, 1001):
                self.engine.relic_prices.snapshot.return_value = dict(sell=7, checked=stamp)
                reward = self.guide(**lookup, local_only=True)['tables'][0]['rewards'][0]
                self.assertIsNone(reward['price'])
                self.assertIsNone(reward['expires'])
        self.database.assert_not_called()
        self.network.assert_called_once()
        self.engine.relic_prices.schedule.assert_not_called()
