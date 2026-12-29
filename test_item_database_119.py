import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core import snapshot_from_root
from item_database import compact, market_links, with_progress, _read_category
from snapshot_cache import save_last_snapshot, load_last_snapshot


class ItemDatabaseTest(unittest.TestCase):
    def test_syndicate_labels_from_legacy_cache(self):
        from item_database import _merge_sources
        row = dict(acquisition='Steel Meridian, Valiant', _component_refs=['/barrel', '/stock'])
        _merge_sources([row], [
            dict(ref='/Barrel', name='Barrel', locations=['Arbiters of Hexis, Authentic']),
            dict(ref='/Stock', name='Stock', locations=['Cephalon Suda, Intriguing']),
        ])
        self.assertEqual(row['acquisition'].splitlines(), [
            'Стальной Меридиан · ранг 2', 'Ствол — Арбитры Гексиса · ранг 2',
            'Приклад — Цефалон Суда · ранг 2',
        ])

    def frame(self):
        return {'uniqueName':'/Lotus/Powersuits/Wukong/Wukong','name':'Wukong',
                'isPrime':False,'imageName':'wukong.png',
                'masterable':True,'components':[{'drops':[{'location':'Sedna: mission'}]}]}

    def test_compact_source_and_missing_source(self):
        a=compact('Warframes',[self.frame()])[0]
        self.assertIn('Sedna',a['acquisition'])
        self.assertEqual(a['name'],'Wukong')
        b=compact('Primary',[{'uniqueName':'/Lotus/Weapons/Braton','name':'Braton'}])[0]
        self.assertEqual(b['acquisition'], '')

    def test_database_locale_is_bound_by_game_ref_without_changing_search_names(self):
        import threading
        from electron_bridge import Engine
        db = Engine.__new__(Engine)
        db.lock = threading.RLock()
        db.catalog = [{'slug':'unrelated'}]
        db.snapshot = None
        rows = compact('Primary', [dict(uniqueName='/Lotus/A', name='Corvas Prime', description='English'),
                                   dict(uniqueName='/Lotus/B', name='Corvas', description='Other')])
        localized = {'/lotus/a': {'name_ru':'Корвас Прайм', 'description_ru':'Пушка'}}
        with patch('item_database.load_database', return_value=(rows, [])), \
                patch('mod_localization.load_mod_russian', return_value=localized):
            result = db.item_database({'local_only': True})
        first, second = result['items']
        self.assertEqual((first['name'], first['name_ru'], first['description_ru']),
                         ('Corvas Prime', 'Корвас Прайм', 'Пушка'))
        self.assertEqual(second['description_ru'], '')
        self.assertIsNone(first['mastered'])
        self.assertFalse(result['progress_known'])

    def test_components_resolve_exact_refs_and_deduplicate_refinements(self):
        from item_database import _merge_sources
        rows = compact('Primary', [
            dict(uniqueName='/Lotus/A', name='A', components=[dict(uniqueName='/Lotus/A1')]),
            dict(uniqueName='/Lotus/B', name='B', components=[dict(uniqueName='/Lotus/B1')]),
            dict(uniqueName='/Lotus/C', name='C', tags=['Kuva Lich'], buildPrice=10000),
        ])
        parts = compact('Components', [dict(uniqueName='/Lotus/A1', name='Stock', drops=[
            dict(location='Lith B2 Relic (Radiant)'), dict(location='Lith B2 Relic (Intact)')])])
        _merge_sources(rows, parts)
        self.assertEqual(rows[0]['acquisition'], 'Приклад — Реликвия Лит B2')
        self.assertEqual(rows[1]['acquisition'], '')
        self.assertEqual(rows[2]['acquisition'], 'Лич Кувы')
        self.assertFalse(any('_component_refs' in row for row in rows))

    def test_market_only_exact_name(self):
        frame=self.frame()
        frame.update(name='Wukong Prime',isPrime=True)
        rows=compact('Warframes',[frame])
        market=[{'slug':'wukong_prime_set','i18n':{'en':{'name':'Wukong Prime Set'}}},
                {'slug':'totally_different','i18n':{'en':{'name':'Wukong'}}}]
        self.assertEqual(market_links(rows,market)[0]['market'],'https://warframe.market/items/wukong_prime_set')
        self.assertEqual(market_links(rows,[{'slug':'wukong_prime','i18n':{'en':{'name':'Unrelated Name'}}}])[0]['market'],'')

    def test_mastery_after_selling_and_unknown(self):
        root={'MiscItems':[{'ItemType':'/Lotus/Types/Items/MiscItems/OrokinCell','ItemCount':1}], 'Recipes':[], 'RawUpgrades':[], 'Upgrades':[],
              'XPInfo':[{'ItemType':'/Lotus/Powersuits/Wukong/Wukong','XP':900000},
                        {'ItemType':'/Lotus/Weapons/Braton','XP':225000}],
              'Suits':[], 'LongGuns':[{'ItemType':'/Lotus/Weapons/Braton'}]}
        snapshot=snapshot_from_root(root)
        rows=compact('Warframes',[self.frame()])+compact('Primary',[{'uniqueName':'/Lotus/Weapons/Braton','name':'Braton'}])
        merged,known=with_progress(rows,snapshot)
        self.assertTrue(known)
        self.assertTrue(merged[0]['mastered'])
        self.assertFalse(merged[0]['owned'])
        self.assertFalse(merged[1]['mastered'])
        self.assertTrue(merged[1]['owned'])
        with tempfile.TemporaryDirectory() as tmp:
            file=Path(tmp)/'snapshot.json'
            save_last_snapshot(snapshot,file)
            restored=load_last_snapshot(file)[0]
            rerun,known=with_progress(rows,restored)
            self.assertTrue(known)
            self.assertEqual(merged,rerun)
        root.pop('XPInfo')
        old=snapshot_from_root(root)
        result,known=with_progress(rows,old)
        self.assertFalse(known)
        self.assertIsNone(result[0]['mastered'])

    def test_max_rank_40_requires_max_experience(self):
        row={'uniqueName':'/Lotus/Weapons/KuvaExample','name':'Kuva Example','maxLevel':40}
        rows=compact('Primary',[row])
        root={'MiscItems':[], 'XPInfo':[{'ItemType':row['uniqueName'],'XP':450000}], 'LongGuns':[]}
        low=with_progress(rows,snapshot_from_root(root))[0][0]
        self.assertFalse(low['mastered'])
        root['XPInfo'][0]['XP']=800000
        high=with_progress(rows,snapshot_from_root(root))[0][0]
        self.assertTrue(high['mastered'])

    def test_offline_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/'Warframes.json'
            source.write_text('[{"ref":"/Lotus/Powersuits/Wukong/Wukong","name":"Wukong","category":"Warframes"}]',encoding='utf-8')
            with patch('item_database.urlopen',side_effect=OSError('offline')):
                result=_read_category('Warframes',Path(tmp),refresh=True)
            self.assertEqual(len(result),1)


if __name__=='__main__':
    unittest.main()
