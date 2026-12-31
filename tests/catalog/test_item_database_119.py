import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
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

    @staticmethod
    def database():
        from electron_bridge import Engine
        db = Engine.__new__(Engine)
        db.lock = threading.RLock()
        db.catalog = [{'slug':'unrelated'}]
        db.snapshot = None
        return db

    def test_database_locale_is_bound_by_game_ref_without_changing_search_names(self):
        db = self.database()
        rows = compact('Primary', [dict(uniqueName='/Lotus/A', name='Corvas Prime', description='English'),
                                   dict(uniqueName='/Lotus/B', name='Corvas', description='Other')])
        localized = {'/lotus/a': {'name_ru':'Корвас Прайм', 'description_ru':'Пушка'}}
        with patch('item_database.load_database', return_value=(rows, [])), \
                patch('mod_localization.load_mod_russian', return_value=localized):
            result = db.item_database({'local_only': True})
        first, second = result['items']
        self.assertEqual((first['name'], first['name_ru']), ('Corvas Prime', 'Корвас Прайм'))
        self.assertNotIn('description_ru', first)
        def detail(row):
            return db.item_database({'revision': result['revision'], 'detail_ref': row['ref']})['detail']
        self.assertEqual(detail(first)['description_ru'], 'Пушка')
        self.assertEqual(detail(second)['description_ru'], '')
        self.assertIsNone(first['mastered'])
        self.assertFalse(result['progress_known'])
        self.assertEqual(db.item_database({'revision': result['revision'], 'progress': 'missing'})['total'], 0)

    def test_database_filters_full_catalog_before_paging_without_reopening(self):
        db = self.database()
        db.snapshot = SimpleNamespace(progress_known=True, progress_xp={'/lotus/a73':450000, '/lotus/a5':0},
                                      owned_equipment={'/lotus/a7'}, synced_utc='sync-1')
        rows = compact('Primary', [dict(uniqueName=f'/Lotus/A{i}', name=f'Rifle {i}',
                                        description='Weapon', criticalChance=0.25) for i in range(74)])
        rows.append(dict(ref='guide:norg', name='Norg', search_alias='Норг', category='Fish',
                         zone='Равнины Эйдолона', habitat='Озёра'))
        def source(*, stale, **kwargs):
            stale.append('Melee')
            return rows, ['Archwing']
        with patch('item_database.load_database', side_effect=source) as load, \
                patch('mod_localization.load_mod_russian', return_value={'/lotus/a73':{'name_ru':'Ружьё'}}) as ru:
            first = db.dispatch('item_database', {})
            def query(**kwargs):
                return db.item_database(dict(revision=first['revision'], **kwargs))
            self.assertEqual((len(first['items']), first['page'], first['total']), (72, 0, 75))
            self.assertEqual(first['failed'], ['Archwing'])
            self.assertEqual(first['stale'], ['Melee'])
            self.assertTrue(ru.call_args.kwargs['cache_only'])
            self.assertEqual(query(page=1)['items'][0]['ref'], '/Lotus/A72')
            self.assertEqual(len(query(page=100)['items']), 3)
            for term in ('  Ружье ', 'RIFLE 73'):
                result = query(keyword=term, category='Primary', progress='mastered')
                self.assertEqual([x['ref'] for x in result['items']], ['/Lotus/A73'])
                self.assertEqual((result['total'], result['count'], result['owned_count'],
                                  result['mastered_count'], result['synced']), (1, 75, 1, 1, 'sync-1'))
                self.assertFalse({'criticalChance', 'description', 'wiki', 'market', 'xp'} & result['items'][0].keys())
            self.assertEqual(query(keyword='Rifle', category='Fish')['items'], [])
            for term in ('норГ', 'эйдолона', 'Озера'):
                self.assertEqual(query(category='Fish', keyword=term)['total'], 1)
            self.assertEqual([r['ref'] for r in query(progress='missing')['items']], ['/Lotus/A5'])
            self.assertEqual(query(progress='owned')['items'][0]['ref'], '/Lotus/A7')
            selected = query(detail_ref='/Lotus/A73')
            self.assertEqual(set(selected), {'detail'})
            self.assertEqual(selected['detail']['criticalChance'], 0.25)
            with self.assertRaises(ValueError):
                query(detail_ref='/Lotus/A')
            load.assert_called_once()
            ru.assert_called_once()
            db.snapshot = None
            fresh = db.item_database({'refresh':True})
            query(release=True)
            with self.assertRaises(ValueError):
                query(page=0)
            self.assertFalse(db.item_database({'revision': fresh['revision']})['progress_known'])
            db.item_database({'revision': fresh['revision'], 'release': True})
            self.assertIsNone(db._database_view)

    def test_database_rejects_bad_requests_before_io(self):
        db = self.database()
        with patch('item_database.load_database') as load:
            for args in ({'page':-1}, {'page':True}, {'progress':'invalid'}, {'category':[]},
                         {'keyword':None}, {'keyword':'x'*1025}, {'detail_ref':'x'}, {'revision':True}):
                with self.subTest(args=args), self.assertRaises(ValueError):
                    db.item_database(args)
            load.assert_not_called()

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
