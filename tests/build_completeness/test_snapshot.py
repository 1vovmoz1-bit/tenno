"""Offline build view contracts with a synthetic WFM catalog and local price cache."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import RLock
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from core import Item, Snapshot
from features import build_completeness as builds
from inventory_prices import InventoryPriceCache, PRICE_TTL

MOD = '/Lotus/Upgrades/Test'
VARIANT = MOD + 'Prime'
FRAME = '/Lotus/Powersuits/Example'
NOW = 9_000_000


class BuildSnapshot(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name)
        for key in ('DATA_DIR', 'CACHE_DIR'):
            override = patch.object(builds, key, path)
            override.start()
            self.addCleanup(override.stop)
        locale = patch.object(builds, 'load_mod_russian', return_value={MOD.lower(): {'name_ru': 'Усиление'}})
        self.locale = locale.start()
        self.addCleanup(locale.stop)
        clock = patch.object(builds.time, 'time', return_value=NOW)
        clock.start()
        self.addCleanup(clock.stop)
        self.frame_ref = '/Lotus/StoreItems/Powersuits/Example'
        (path / 'Warframes.json').write_text(json.dumps([
            dict(ref=self.frame_ref, category='Warframes', name='Example', image='frame.png')
        ]), encoding='utf-8')
        (path / 'Mods.json').write_text(json.dumps([
            dict(uniqueName=MOD, category='Mods', name='Boost', rarity='Rare', polarity='Madurai',
                 baseDrain=4, fusionLimit=5, imageName='boost.png',
                 drops=[dict(location='Venus/Test (Survival), Rotation B', chance=5)]),
            dict(uniqueName=VARIANT, category='Mods', name='Boost', imageName='wfm/full_card.png'),
        ]), encoding='utf-8')
        self.snapshot = Snapshot(None, None, '', [], 0, fingerprint='sample')
        self.catalog = [dict(id='1', slug='boost', gameRef='/Lotus/StoreItems/Upgrades/Test',
                             tags=['mod'], i18n={'en': {'name': 'Boost', 'aliases': ['Amplifier']}})]
        self.cache = InventoryPriceCache(path / 'quotes.json', now=lambda: NOW)
        self.engine = SimpleNamespace(lock=RLock(), catalog=self.catalog, snapshot=self.snapshot,
                                      metadata={}, price_cache=self.cache)

    def project(self):
        return {row['id']: row for row in builds.build_snapshot(self.engine)['items']}

    def test_local_mod_text_and_rank_values_without_inventory_or_market(self):
        self.engine.snapshot = None
        self.engine.catalog = []
        description = 'При попадании в голову:\n' + 'Эффект действует на союзников. ' * 14 + 'Не суммируется.'
        levels = [['+2% к урону'], [], ['+6% к урону', 'Длительность 3 с']]
        self.locale.return_value[MOD.lower()].update(description_ru=description, stats_ru=levels)
        rows = self.project()
        mod = rows[MOD]
        self.assertEqual((mod['description_ru'], mod['stats_ru']), (description, levels))
        self.assertEqual((mod['base_drain'], mod['max_rank'], mod['rarity'], mod['polarity']),
                         (4, 5, 'rare', 'madurai'))
        self.assertEqual((mod['stacks'], mod['prices']), (None, []))
        self.assertFalse(rows[VARIANT].get('description_ru'))
        self.assertFalse(rows[VARIANT].get('stats_ru'))
        self.assertNotIn('stats_ru', rows[FRAME])
        self.assertTrue(self.locale.call_args.kwargs['cache_only'])

    def test_prepare_mod_text_even_if_equipment_download_fails(self):
        engine = SimpleNamespace(_metadata_refresh_lock=RLock())
        mods = [dict(uniqueName=MOD, compatName='Warframe', levelStats=[['+2% Damage']])]
        with patch('item_metadata._read_data', side_effect=[mods, OSError('offline')]) as read:
            result = builds.prepare_catalog(engine, {})
        self.assertEqual(result['missing'], [next(iter(builds.PRODUCTS))])
        self.assertTrue(read.call_args_list[0].kwargs['upgrade_missing_descriptions'])
        self.locale.assert_called_once_with([MOD])

    def test_exact_rank_fallback_with_stale_metadata_and_partial_translation(self):
        path = builds.DATA_DIR / 'Mods.json'
        mods = json.loads(path.read_text(encoding='utf-8'))
        mods[0].update(description='Boosts damage', levelStats=[
            ['+2% Damage'], ['+4% Damage'], {'stats': ['+6% Damage']}, ['+8% Damage']])
        path.write_text(json.dumps(mods), encoding='utf-8')
        self.engine.metadata[MOD.lower()] = dict(
            category='Mods', description='', levelStats=[], baseDrain=8, fusionLimit=1,
            stats_ru=[['+1% к урону'], ['+4% к урону']])
        self.locale.return_value[MOD.lower()].update(
            stats_ru=[['+2% к урону'], [], None, ['+8% к урону', None]])
        mod = self.project()[MOD]
        self.assertEqual((mod['base_drain'], mod['max_rank']), (4, 5))
        self.assertEqual(mod['description_en'], 'Boosts damage')
        self.assertFalse(mod.get('description_ru'))
        self.assertEqual(mod['stats_ru'], [['+2% к урону'], ['+4% к урону'], [], ['+8% к урону']])
        self.assertEqual(mod['stats_en'], [[], [], ['+6% Damage'], []])
        farm = builds.build_snapshot(self.engine, selected=[MOD], farm=True)['items'][0]
        self.assertFalse({'description_ru', 'description_en', 'stats_ru', 'stats_en'} & farm.keys())

    def test_exact_id_not_mastery_or_title(self):
        self.snapshot.progress_xp[FRAME.lower()] = 1000000
        self.snapshot.progress_known = True
        self.snapshot.items = [Item('base', 'RawUpgrades', MOD, 3, rank=0),
                               Item('rank', 'Upgrades', MOD, 0, rank=4, equipped_quantity=1)]
        rows = self.project()
        self.assertIsNone(rows[FRAME]['stacks'])
        self.assertEqual(rows[VARIANT]['stacks'], [])
        self.assertEqual(rows[VARIANT]['image'], '')
        mod = rows[MOD]
        self.assertEqual(mod['stacks'], [dict(rank=0, quantity=3), dict(rank=4, quantity=1)])
        self.assertEqual((mod['name_ru'], mod['name_en']), ('Усиление', 'Boost'))
        self.assertIn('Amplifier', mod['aliases'])
        self.assertEqual((mod['rarity'], mod['polarity'], mod['max_rank'], mod['base_drain'], mod['image']),
                         ('rare', 'madurai', 5, 4, 'boost.png'))
        self.assertEqual(mod['sources'][0]['chance'], 5)
        self.locale.assert_called_once()
        self.assertTrue(self.locale.call_args.kwargs['cache_only'])
        self.snapshot.collection_sections.add('Suits')
        self.assertEqual(self.project()[FRAME]['stacks'], [])
        self.snapshot.collection_quantities[FRAME.lower()] = 1
        self.assertEqual(self.project()[FRAME]['stacks'], [dict(rank=None, quantity=1)])

    def test_wfm_store_wrapper_survives_first_wfcd_sync_and_preserves_case(self):
        path = builds.DATA_DIR / 'Mods.json'
        wfcd = path.read_text(encoding='utf-8')
        path.unlink()
        wfm_only = self.project()
        self.assertIn(MOD, wfm_only)
        self.assertNotIn(self.catalog[0]['gameRef'], wfm_only)
        path.write_text(wfcd, encoding='utf-8')
        self.snapshot.items = [Item('stack', 'RawUpgrades', MOD, 2, rank=0)]
        result = builds.build_snapshot(self.engine)
        self.assertEqual([x['id'] for x in result['items'] if x['name_en'] == 'Boost' and
                          x['id'] != VARIANT], [MOD])
        self.assertEqual(result['sales_keys'][MOD], {'0': 'stack'})
        self.assertEqual(next(x for x in result['items'] if x['id'] == MOD)['stacks'],
                         [dict(rank=0, quantity=2)])

    def test_missing_and_partial_inventory_do_not_prove_absence(self):
        self.engine.snapshot = None
        self.assertTrue(all(i['stacks'] is None for i in self.project().values()))
        self.engine.snapshot = self.snapshot
        self.snapshot.verified_for_trading = False
        self.snapshot.items = [Item('unknown', 'Upgrades', MOD, 0, unverified_quantity=1)]
        self.assertIsNone(self.project()[MOD]['stacks'])
        self.assertIsNone(self.project()[VARIANT]['stacks'])
        self.snapshot.items = [Item('damaged', 'Upgrades', MOD, 1, rank=6)]
        self.assertEqual(self.project()[MOD]['stacks'], [dict(rank=None, quantity=1)])

    def test_partial_mod_counts_and_equipment_section_coverage_are_independent(self):
        self.snapshot.verified_for_trading = False
        self.snapshot.items = [Item('visible', 'RawUpgrades', MOD, 1, rank=0)]
        self.snapshot.collection_quantities[FRAME.lower()] = 1
        partial = self.project()
        self.assertEqual(partial[MOD]['stacks'], [dict(rank=0, quantity=1)])
        self.assertIsNone(partial[VARIANT]['stacks'])
        self.assertEqual(partial[FRAME]['stacks'], [dict(rank=None, quantity=1)])
        self.assertTrue(all(not partial[k]['stacks_complete'] for k in (MOD, VARIANT, FRAME)))
        self.snapshot.collection_sections.add('Suits')
        covered = self.project()
        self.assertTrue(covered[FRAME]['stacks_complete'])
        self.assertFalse(covered[MOD]['stacks_complete'])
        self.snapshot.verified_for_trading = True
        self.assertTrue(self.project()[MOD]['stacks_complete'])
        self.snapshot.collection_quantities[FRAME.lower()] = None
        damaged = self.project()[FRAME]
        self.assertIsNone(damaged['stacks'])
        self.assertFalse(damaged['stacks_complete'])

    def test_only_unique_verified_free_ranks_can_be_reserved(self):
        self.snapshot.items = [Item('a', 'RawUpgrades', MOD, 2, rank=0),
                               Item('b', 'Upgrades', MOD, 1, rank=0),
                               Item('c', 'Upgrades', MOD, 0, rank=2, equipped_quantity=1),
                               Item('d', 'Upgrades', MOD, 1, rank=3),
                               Item('e', 'Upgrades', MOD, 1, rank=None)]
        data = builds.build_snapshot(self.engine)
        self.assertEqual(data['sales_keys'], {MOD: {'3': 'd'}})
        self.assertEqual(data['fingerprint'], 'sample')
        self.snapshot.verified_for_trading = False
        self.assertEqual(builds.sales_keys(self.snapshot, [MOD]), {})

    def test_only_online_exact_rank_unit_quotes_and_no_wfm_access(self):
        for rank, fields in enumerate([{}, {'timestamp': NOW + 1}, {'scope': 'all'},
                                       {'sell_per_trade': 2}, {'sell': False},
                                       {'timestamp': NOW - PRICE_TTL}]):
            self.cache.entries[f'verified:boost|r:{rank}|c:-'] = dict(
                {'timestamp': NOW, 'sell': 12}, **fields)
        with patch('core.request_json', side_effect=AssertionError('unexpected network')):
            result = self.project()
        self.assertEqual(result[MOD]['prices'], [
            dict(rank=0, platinum=12, at=NOW, stale=False),
            dict(rank=5, platinum=12, at=NOW - PRICE_TTL, stale=True)])
        self.assertEqual(result[VARIANT]['prices'], [])
        self.catalog.append(dict(id='2', slug='other', gameRef=MOD))
        self.assertEqual(self.project()[MOD]['prices'], [])

    def test_filtered_projection_and_bounded_farm_ids(self):
        self.snapshot.items = [Item('stack', 'RawUpgrades', MOD, 3, rank=0)]
        expected = self.project()[MOD]
        selected = builds.build_snapshot(self.engine, selected={MOD.lower()})
        self.assertEqual(selected['items'], [expected])
        self.assertEqual(selected['sales_keys'], {MOD: {'0': 'stack'}})
        with patch.object(builds, '_prices', side_effect=AssertionError('farm does not need quotes')), \
                patch.object(builds, 'sales_keys', side_effect=AssertionError('farm does not need sales keys')), \
                patch.object(builds, 'PAGE_CHARS', 50):
            part = builds.read_page(self.engine, {'ids': [self.catalog[0]['gameRef'], MOD, '/Lotus/Unknown']})
            chunks = [part['text']]
            while part['cursor']:
                part = builds.read_page(self.engine, {'cursor': part['cursor']})
                chunks.append(part['text'])
            self.assertEqual(json.loads(''.join(chunks)), {'items': [expected]})
            self.assertGreater(len(chunks), 1)
            self.assertEqual(set(self.locale.call_args.args[0]), {MOD.lower()})
        for invalid in [[], None, MOD, [MOD]*65, [None], ['guide:x'], ['/Lotus/a b'], ['/Lotus/' + 'a'*593]]:
            with self.subTest(ids=invalid), self.assertRaises(ValueError):
                builds.read_page(self.engine, {'ids': invalid})
        with self.assertRaises(ValueError):
            builds.read_page(self.engine, {'cursor': 'foreign', 'ids': [MOD]})

    def test_private_expiring_cursor_and_utf8_roundtrip(self):
        self.locale.return_value[MOD.lower()].update(
            description_ru='Увеличивает урон.\nСрабатывает при попадании.', stats_ru=[['+5% к урону']])
        with patch.object(builds, 'PAGE_CHARS', 50):
            first = builds.read_page(self.engine, {})
            self.assertTrue(first['cursor'])
            with self.assertRaises(ValueError):
                builds.read_page(self.engine, {'cursor': 'foreign'})
            part = first
            chunks = [part['text']]
            while part['cursor']:
                part = builds.read_page(self.engine, {'cursor': part['cursor']})
                self.assertLessEqual(len(part['text']), 50)
                chunks.append(part['text'])
            self.assertEqual(json.loads(''.join(chunks)), builds.build_snapshot(self.engine))
            with self.assertRaises(ValueError):
                builds.read_page(self.engine, {'cursor': first['cursor']})
            with self.assertRaises(ValueError):
                builds.read_page(self.engine, {'refresh': True})
