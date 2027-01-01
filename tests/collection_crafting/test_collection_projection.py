"""Offline contract between WFCD compaction, inventory sync and the craft planner."""
import json
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, RLock
import unittest
from unittest.mock import patch, Mock

from core import snapshot_from_root
from electron_bridge import Engine, main
from features.collection_crafting.projection import sales_keys
from item_database import compact, load_database
from snapshot_cache import load_last_snapshot, save_last_snapshot


GUN = '/Lotus/Weapons/Test'
BP = '/Lotus/Types/Recipes/TestBlueprint'
PART = '/Lotus/Part'
ORE = '/Lotus/Ore'
TRACES = '/Lotus/Types/Items/MiscItems/VoidTearDrop'


def catalog():
    return compact('Primary', [
        dict(name='Test', uniqueName=GUN, buildQuantity=1, buildPrice=100, buildTime=3600,
             components=[dict(uniqueName=BP, itemCount=1),
                         dict(uniqueName='/Lotus/StoreItems/Part', itemCount=2)]),
        dict(name='Other', uniqueName=GUN + '2')
    ]) + compact('Components', [
        dict(name='Blueprint', uniqueName=BP),
        dict(name='Stock', uniqueName=PART, components=[dict(uniqueName=ORE, itemCount=2)])
    ])


class CollectionProjection(unittest.TestCase):
    def test_exact_purchase_and_route_for_recipe_only(self):
        import time
        from features.collection_crafting.projection import craft_details
        engine = Engine.__new__(Engine)
        engine.lock = RLock()
        engine.price_cache = Mock()
        engine.price_cache.get.return_value = dict(sell=8, timestamp=time.time())
        engine.catalog = [dict(id='ore', slug='ore', i18n={'en': {'name':'Ore'}})]
        root = dict(id=GUN, name_en='Test', category='Primary',
                    recipe={'ingredients':[dict(id=ORE, quantity=2)]})
        ore = dict(id=ORE, name_en='Ore', category='Resources')
        data = dict(items=[root,ore])
        drops = [dict(ref=ORE,drops=[dict(type='Ore',location='Venus/Test (Survival), Rotation B',chance=10)])]
        with patch('item_database._cached_category',return_value=drops), patch(
                'relic_planner_v2.bridge.relic_snapshot',return_value={}):
            craft_details(engine,data)
            self.assertEqual(ore['purchase']['unit'],8)
            self.assertEqual(ore['origins'][0]['chance'],10)
            self.assertNotIn('origins',root)
            engine.price_cache.get.return_value['sell_per_trade']=2
            fresh=dict(ore)
            fresh.pop('purchase')
            craft_details(engine,dict(items=[root,fresh]))
            self.assertNotIn('purchase',fresh)

    def test_currency_absent_is_not_zero_and_no_implicit_conversions(self):
        snap=snapshot_from_root(dict(MiscItems=[],RegularCredits=0,FusionPoints=True,PremiumCredits='3'))
        self.assertEqual(snap.balances,{'credits':0})

    def test_incomplete_offline_snapshot_can_recover_on_reopen(self):
        engine = Engine.__new__(Engine)
        incomplete = dict(items=[], failed=['Primary'], stale=[])
        recovered = dict(items=[{'id': GUN}], failed=[], stale=[])
        with patch('features.collection_crafting.projection.collection_snapshot',
                   side_effect=[incomplete, incomplete, incomplete, recovered]):
            first = engine.collection_snapshot({'planner': True})
            retry = engine.collection_snapshot({'planner': True, 'known': first['version']})
            self.assertEqual(retry['items'], recovered['items'])

    def test_warm_projection_preserves_compact_response_and_ordinary_reads(self):
        engine = Engine.__new__(Engine)
        result = dict(items=[{'id': GUN}], failed=['Secondary'], stale=['Primary'])
        with patch('features.collection_crafting.projection.collection_snapshot',
                   return_value=result) as projection:
            self.assertEqual(engine.collection_snapshot({'warm_only': True}),
                             dict(count=1, failed=['Secondary'], stale=['Primary']))
            projection.assert_called_once_with(engine, local_only=False)
            self.assertEqual(engine.collection_snapshot({'local_only': True}), result)
            projection.assert_called_with(engine, local_only=True)

    def test_planner_retries_stale_category_even_with_cached_recipes(self):
        engine = Engine.__new__(Engine)
        stale = dict(items=[{'id': GUN, 'recipe': {'ingredients': []}}],
                     failed=[], stale=['Primary'])
        fresh = dict(items=stale['items'], failed=[], stale=[])
        cancelled = Event()
        with patch('features.collection_crafting.projection.collection_snapshot',
                   side_effect=[stale, fresh]) as projection:
            result = engine.collection_snapshot({'planner': True}, cancelled)
            self.assertEqual(result['stale'], [])
            self.assertIn('version', result)
            self.assertEqual([x.kwargs['local_only'] for x in projection.call_args_list],
                             [True, False])
            self.assertTrue(all(x.kwargs['cancelled'] is cancelled
                                for x in projection.call_args_list))

    def test_leave_before_worker_starts_skips_projection_and_replies_small(self):
        requests = [json.dumps(dict(id=i, command='collection_snapshot',
                                    args=dict(planner=True, request='a', cancel=bool(i))))
                    for i in range(2)]
        with patch('electron_bridge.Engine') as factory, patch('electron_bridge.log_world_start'), \
                patch('electron_bridge.send') as send, patch('sys.stdin', requests), \
                patch('item_database.load_database') as load:
            engine = factory.return_value
            engine.collection_snapshot.side_effect = Engine.collection_snapshot.__get__(engine)
            main()
            engine.pool.submit.assert_called_once()
            engine.pool.submit.call_args.args[0]()
            load.assert_not_called()
            send.assert_called_with({'id': 0, 'ok': True, 'data': {'cancelled': True}})

    def test_planner_revalidates_all_fields_despite_category_completion_order(self):
        engine = Engine.__new__(Engine)
        engine.lock, engine.snapshot, engine.metadata = RLock(), None, {}
        args = {'planner': True}
        with patch('item_database.load_database', side_effect=[
                (catalog(), []), (catalog()[::-1], []), (catalog(), [])]), \
                patch('mod_localization.load_mod_russian', return_value={}):
            first = engine.dispatch('collection_snapshot', args)
            args['known'] = first['version']
            self.assertEqual(engine.dispatch('collection_snapshot', args), {'unchanged': True})
            engine.metadata[GUN.lower()] = {'name_ru': 'Новое имя'}
            updated = engine.dispatch('collection_snapshot', args)
            self.assertNotEqual(updated['version'], first['version'])
            self.assertTrue(updated['items'])

    def test_leave_stops_queued_downloads_and_keeps_completed_cache(self):
        cancelled = Event()
        def finish(*args, **kwargs):
            cancelled.set()
            return BytesIO(json.dumps([dict(uniqueName=GUN, name='Test')]).encode())
        with TemporaryDirectory() as temp, patch('item_database.urlopen', side_effect=finish) as opened, \
                patch('item_database.WFCD_SOURCE_SLOTS', RLock()):
            load_database(Path(temp), collection=True, cancelled=cancelled)
            self.assertEqual(opened.call_count, 1)
            self.assertEqual(len(list(Path(temp).glob('*.json'))), 1)

    def setUp(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch('item_metadata.DATA_DIR', directory))

    def project(self, snapshot, rows=None, metadata=None):
        engine = Engine.__new__(Engine)
        engine.lock, engine.snapshot = RLock(), snapshot
        engine.metadata = {ORE.lower(): dict(category='Misc', name='Ore')} if metadata is None else metadata
        with patch('item_database.load_database', return_value=(rows or catalog(), [])), \
                patch('mod_localization.load_mod_russian',
                      return_value={GUN.lower(): dict(name_ru='Тест')}) as locale:
            result = engine.dispatch('collection_snapshot', {'local_only': True})
            self.assertTrue(locale.call_args.kwargs['cache_only'])
        return {row['id']: row for row in result['items']}, result

    def test_artwork_uses_direct_component_inline_or_exact_metadata(self):
        source = compact('Primary', [dict(name='Test', uniqueName=GUN, imageName='Gun.png',
            components=[dict(uniqueName='/Lotus/StoreItems/Part', itemCount=1, imageName='Inline.png'),
                        dict(uniqueName=ORE, itemCount=2, imageName='Resources/Ore.webp'),
                        dict(uniqueName=BP, itemCount=1)])])
        parts = compact('Components', [dict(name='Stock', uniqueName=PART, imageName='Stock.png')])
        metadata = {BP.lower(): dict(imageName='blueprint.png', parentImageName='Gun.png')}
        rows, _ = self.project(None, source + parts, metadata)
        self.assertEqual([rows[key]['image'] for key in (GUN, PART, ORE, BP)],
                         ['Gun.png', 'Stock.png', 'Resources/Ore.webp', 'blueprint.png'])
        self.assertEqual(rows[GUN]['recipe']['ingredients'][0]['id'], PART)

    def test_artwork_rejects_bad_keys_parent_images_and_name_only_matches(self):
        metadata = {PART.lower(): dict(parentImageName='Gun.png'),
                    '/lotus/unrelated': dict(name='Stock', imageName='Unrelated.png')}
        for unsafe in ('../bad.png', '/bad.png', 'bad.svg', 'wfm/bad.png', 'https://x/bad.png',
                       'bad.png?query', 'a' * 221 + '.jpg', 'a..png'):
            source = catalog()
            source[0]['image'] = unsafe
            source[0]['recipe']['ingredients'][1]['image'] = unsafe
            metadata[PART.lower()]['imageName'] = unsafe
            rows, _ = self.project(None, source, metadata)
            self.assertFalse(rows[GUN].get('image'))
            self.assertFalse(rows[PART].get('image'))
            self.assertNotIn(unsafe, json.dumps(rows, ensure_ascii=False))

    def test_legacy_parts_reuse_existing_metadata_on_cold_start(self):
        source = catalog()
        for row in source:
            row.pop('image', None)
        with TemporaryDirectory() as tmp, patch('item_metadata.DATA_DIR', Path(tmp)), \
                patch('item_metadata.urlopen') as network:
            for category, ref, name, image in (
                ('Components', '/Lotus/StoreItems/Part', 'Stock', 'Stock.png'),
                ('Misc', ORE, 'Ore', 'Ore.png'),
            ):
                data = [dict(uniqueName=ref, name=name, category=category, imageName=image)]
                (Path(tmp)/(category + '.json')).write_text(json.dumps(data), encoding='utf-8')
            rows, _ = self.project(None, source, {})
            self.assertEqual(rows[PART]['image'], 'Stock.png')
            self.assertEqual(rows[ORE]['image'], 'Ore.png')
            self.assertEqual(rows[ORE]['name'], 'Ore')
            partial = {ORE.lower(): dict(name='Ore', category='Misc', imageName=None)}
            rows, _ = self.project(None, source, partial)
            self.assertEqual(rows[ORE]['image'], 'Ore.png')
            network.assert_not_called()

    def test_exact_ownership_recipes_xp_and_sales_mapping(self):
        snapshot = snapshot_from_root({
            'LongGuns': [{'ItemType': GUN}, {'ItemType': GUN}],
            'XPInfo': [{'ItemType': GUN+'2', 'XP': 450000}],
            'MiscItems': [{'ItemType': PART, 'ItemCount': 3}, {'ItemType': PART, 'ItemCount': 2}],
            'Recipes': [{'ItemType': BP, 'ItemCount': 1}],
        })
        snapshot.items[0].quantity = 1  # Sales availability must not supply ownership.
        rows, result = self.project(snapshot)
        self.assertEqual(rows[GUN]['quantity'], 2)
        self.assertEqual(rows[GUN]['mastery']['status'], 'unknown')
        self.assertEqual(rows[GUN+'2']['quantity'], 0)
        self.assertEqual(rows[GUN+'2']['mastery'], dict(status='mastered', source='XPInfo'))
        self.assertEqual(rows[GUN]['recipe'], dict(output=1, credits=100, seconds=3600,
                         ingredients=[dict(id=BP, quantity=1), dict(id=PART, quantity=2)]))
        self.assertEqual(rows[PART]['quantity'], 5)
        self.assertEqual(rows[PART]['name_en'], 'Test Stock')
        self.assertEqual(rows[PART]['name_ru'], 'Тест · Приклад')
        self.assertEqual(rows[PART]['recipe']['ingredients'], [dict(id=ORE, quantity=2)])
        self.assertEqual(rows[ORE]['quantity'], 0)
        self.assertEqual(rows[BP]['kind'], 'blueprint')
        self.assertEqual(result['sales_keys'], {PART: snapshot.items[0].key, BP: snapshot.items[1].key})
        self.assertEqual(result['fingerprint'], snapshot.fingerprint)
        json.dumps(result, allow_nan=False)

    def test_unknown_coverage_and_invalid_stack_are_not_zero(self):
        snapshot = snapshot_from_root({'MiscItems': [
            {'ItemType': PART, 'ItemCount': 2}, {'ItemType': PART, 'ItemCount': True}]})
        self.assertEqual(sales_keys(snapshot, [PART]), {})
        for sn in (None, snapshot):
            rows, _ = self.project(sn)
            for ref in (GUN, PART, BP):
                self.assertIsNone(rows[ref]['quantity'])
                self.assertIsNone(rows[ref]['owned'])

    def test_ambiguous_stacks_are_never_mapped_by_name_or_id(self):
        snapshot = snapshot_from_root({'MiscItems': [
            {'ItemType': PART, 'ItemCount': 1}, {'ItemType': '/Lotus/StoreItems/Part', 'ItemCount': 1}]})
        self.assertEqual(sales_keys(snapshot, [PART, 'Test Stock']), {})

    def test_no_partial_recipe_on_malformed_wfcd_data(self):
        for invalid in [None, dict(itemCount=1), dict(uniqueName=BP, itemCount=False),
                        dict(uniqueName=BP, itemCount=0), dict(uniqueName=BP)]:
            row, = compact('Primary', [dict(name='Test', uniqueName=GUN,
                components=[dict(uniqueName=PART, itemCount=1), invalid])])
            self.assertIsNone(row['recipe'])

    def test_unknown_ingredient_remains_required_even_without_translation(self):
        rows = compact('Primary', [dict(name='Test', uniqueName=GUN,
                       components=[dict(uniqueName=PART, itemCount=2)])])
        projected, _ = self.project(snapshot_from_root({'MiscItems': []}), rows)
        self.assertEqual(projected[GUN]['recipe']['ingredients'], [dict(id=PART, quantity=2)])
        self.assertEqual(projected[PART]['quantity'], 0)

    def test_existing_gear_used_as_component_keeps_catalog_identity_and_section(self):
        rows = catalog() + compact('Secondary', [dict(name='Twin Test', uniqueName='/Lotus/Twin',
                       components=[dict(uniqueName='/Lotus/StoreItems/Weapons/Test', itemCount=2)])])
        projected, _ = self.project(snapshot_from_root({'MiscItems': [], 'LongGuns':[{'ItemType': GUN}]}), rows)
        self.assertEqual(projected['/Lotus/Twin']['recipe']['ingredients'], [dict(id=GUN, quantity=2)])
        self.assertEqual(projected[GUN]['quantity'], 1)
        self.assertIsNone(projected['/Lotus/Twin']['quantity'])

    def test_exact_void_traces_and_private_data_absent_after_restore(self):
        for raw, expected in [(0, 0), (12, 12), (False, None), (-1, None), (None, None)]:
            sn = snapshot_from_root({'MiscItems': [{'ItemType': TRACES, 'ItemCount': raw}]})
            self.assertEqual(sn.void_traces, expected)
        self.assertIsNone(snapshot_from_root({'MiscItems': []}).void_traces)
        snapshot = snapshot_from_root({'MiscItems': [{'ItemType': TRACES, 'ItemCount': 7}],
            'Recipes': [], 'LongGuns': [{'ItemType': GUN, 'ItemId': 'private-id'}]})
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/'snapshot.json'
            save_last_snapshot(snapshot, path)
            self.assertNotIn('private-id', path.read_text(encoding='utf-8'))
            restored, _ = load_last_snapshot(path)
            self.assertFalse(restored.verified_for_trading)
            self.assertEqual(restored.void_traces, 7)
            self.assertEqual(restored.collection_quantities, snapshot.collection_quantities)
            rows, result = self.project(restored)
            self.assertEqual(rows[BP]['quantity'], 0)
            self.assertEqual(result['sales_keys'], {})
            saved = json.loads(path.read_text(encoding='utf-8'))
            del saved['collection_quantities'], saved['collection_sections']
            path.write_text(json.dumps(saved), encoding='utf-8')
            old, _ = load_last_snapshot(path)
            rows, _ = self.project(old)
            self.assertIsNone(rows[BP]['quantity'])
            self.assertTrue(rows[GUN]['owned'])
            self.assertIsNone(rows[GUN]['quantity'])

    def test_shared_local_database_keeps_guide_contract(self):
        with TemporaryDirectory() as tmp, patch('item_database.urlopen') as network:
            for category in ('Primary', 'Components'):
                data = [row for row in catalog() if row['category'] == category]
                (Path(tmp)/(category+'.json')).write_text(json.dumps(data), encoding='utf-8')
            rows, _ = load_database(Path(tmp), local_only=True, collection=True)
            projected, _ = self.project(None, rows)
            self.assertEqual(projected[PART]['name_en'], 'Test Stock')
            guide, _ = load_database(Path(tmp), local_only=True)
            self.assertFalse(any('recipe' in row or row['category'] == 'Components' for row in guide))
            network.assert_not_called()

    def test_pre_recipe_catalog_stays_available_but_needs_refresh(self):
        with TemporaryDirectory() as tmp, patch('item_database.urlopen') as network:
            data = [dict(name='Test', ref=GUN, category='Primary', _component_refs=[PART.lower()])]
            (Path(tmp)/'Primary.json').write_text(json.dumps(data), encoding='utf-8')
            stale = []
            rows, _ = load_database(Path(tmp), local_only=True, stale=stale, collection=True)
            self.assertIn('Primary', stale)
            projected, _ = self.project(None, rows)
            self.assertIsNone(projected[GUN]['recipe'])
            network.assert_not_called()
