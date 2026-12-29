"""Offline regression tests for WFCD exact-name matching and local last snapshot."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core import Item, Snapshot, attach_catalog
from item_metadata import apply_item_metadata, resolve_metadata
from snapshot_cache import save_last_snapshot, load_last_snapshot


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'snapshot.json'
    def tearDown(self): self.tmp.cleanup()
    def sample(self, verified=True):
        return Snapshot(14, 11, '2026-10-10 09:00 UTC',
                        [Item('Recipes:/Lotus/Types/Recipes/Weapons/BarrelBlueprint:None',
                              'Recipes', '/Lotus/Types/Recipes/Weapons/BarrelBlueprint', 2),
                         Item('RawUpgrades:/Lotus/Upgrades/Mods/Example:0',
                              'RawUpgrades', '/Lotus/Upgrades/Mods/Example', 0,
                              equipped_quantity=1, rank=0)], 9, fingerprint='some-sha',
                        verified_for_trading=verified)
    def test_round_trip_is_always_read_only(self):
        sn = self.sample()
        save_last_snapshot(sn, self.path)
        loaded, saved = load_last_snapshot(self.path)
        self.assertFalse(loaded.verified_for_trading)
        self.assertEqual(loaded.items[0].quantity, 2)
        self.assertEqual(loaded.items[1].equipped_quantity, 1)
        self.assertEqual(loaded.items[1].rank, 0)
        self.assertTrue(saved)
    def test_warm_snapshot_restores_display_names_only(self):
        sn = self.sample()
        item = sn.items[0]
        attach_catalog([item], [dict(id='wfm-id', slug='wfm_listing', gameRef=item.game_ref,
            i18n={'en': {'name': 'Display Title'}, 'ru': {'name': 'Чертёж детали'}},
            aliases=['Альтернативное название'])])
        save_last_snapshot(sn, self.path)
        restored, _ = load_last_snapshot(self.path)
        row = restored.items[0]
        self.assertEqual((row.name, row.name_ru, row.name_en, row.aliases),
                         ('Чертёж детали', 'Чертёж детали', 'Display Title', ['Альтернативное название']))
        self.assertEqual((row.slug, row.market_id, row.tradable), ('', '', None))
        self.assertFalse(restored.verified_for_trading)

    def test_cache_never_contains_ids_or_auth_data(self):
        sn = self.sample()
        save_last_snapshot(sn, self.path)
        raw = self.path.read_text()
        obj = json.loads(raw)
        self.assertEqual(set(obj['items'][0]), {'source', 'game_ref', 'quantity', 'equipped_quantity', 'rank', 'charges'})
        self.assertNotIn('PlayerId', raw)
        self.assertNotIn('ItemId', raw)
        self.assertNotIn('session', raw.lower())
    def test_partial_snapshot_does_not_replace_valid_cache(self):
        save_last_snapshot(self.sample(), self.path)
        before=self.path.read_bytes()
        save_last_snapshot(self.sample(False), self.path)
        self.assertEqual(before, self.path.read_bytes())
    def test_corrupt_cache_does_not_load(self):
        self.path.write_text('{broken', encoding='utf-8')
        self.assertIsNone(load_last_snapshot(self.path))
    def test_rejects_negative_quantities(self):
        save_last_snapshot(self.sample(), self.path)
        obj=json.loads(self.path.read_text())
        obj['items'][0]['quantity']=-100
        self.path.write_text(json.dumps(obj))
        self.assertIsNone(load_last_snapshot(self.path))


class NameResolutionTests(unittest.TestCase):
    def test_exact_relic_ref_includes_refinement(self):
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)
            rows=[{'uniqueName':'/Lotus/Types/Game/Projections/T1VoidProjectionCitrinePrimeABronze',
                   'name':'Lith C3 Relic (Intact)','tradable':True},
                  {'uniqueName':'/Lotus/Types/Game/Projections/T1VoidProjectionCitrinePrimeASilver',
                   'name':'Lith C3 Relic (Exceptional)','tradable':True}]
            (folder/'Relics.json').write_text(json.dumps(rows))
            # Local cache prevents any real HTTP call.
            # No imageName is intentional: the fixture must not be replaced by
            # live WFCD names on computers with an internet connection.
            with patch('item_metadata.urlopen', side_effect=AssertionError('NETWORK REQUEST IN OFFLINE TEST')) as network:
                data, errors=resolve_metadata(('Relics',),directory=folder)
                network.assert_not_called()
            self.assertFalse(errors)
            items=[Item('relic:1','MiscItems',rows[1]['uniqueName'],2)]
            apply_item_metadata(items,data)
            self.assertEqual(items[0].name,'Lith C3 Relic (Exceptional)')
            self.assertEqual(items[0].slug,'')
            self.assertTrue(items[0].game_tradable)
    def test_optional_icon_upgrade_is_explicit(self):
        from io import BytesIO
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            original = [{'uniqueName': '/Lotus/Types/Game/Projections/T1VoidProjectionCitrinePrimeASilver',
                         'name': 'Lith C3 Relic (Exceptional)', 'tradable': True}]
            (folder/'Relics.json').write_text(json.dumps(original), encoding='utf-8')
            remote = [dict(original[0], imageName='lith-c3-relic.png')]
            class FakeReply(BytesIO):
                def __enter__(self): return self
                def __exit__(self, *_args): self.close()
            with patch('item_metadata.urlopen', return_value=FakeReply(json.dumps(remote).encode('utf-8'))) as network:
                data, errors = resolve_metadata(('Relics',), directory=folder, upgrade_missing_images=True)
            self.assertFalse(errors)
            network.assert_called_once()
            ref = original[0]['uniqueName'].lower()
            self.assertEqual(data[ref]['name'], 'Lith C3 Relic (Exceptional)')
            self.assertEqual(data[ref]['imageName'], 'lith-c3-relic.png')

    def test_original_inventory_title_and_alias_survive_rebinding_without_game_name(self):
        item = Item('r', 'Recipes', '/Lotus/Types/Recipes/Part', 2, name='Original Inventory Title')
        market = dict(id='wfm-id', slug='wfm_part', gameRef=item.game_ref,
                      i18n={'en': {'name':'Market Title'}}, aliases=['Public Alias'])
        metadata = {item.game_ref.lower(): {'name_ru':'Чертёж детали'}}
        for _ in range(2):
            attach_catalog([item], [market], metadata=metadata)
            self.assertEqual((item.name, item.name_en, item.game_name), ('Чертёж детали', 'Market Title', ''))
            self.assertEqual(set(item.aliases), {'Original Inventory Title', 'Public Alias'})

    def test_stored_name_survives_wfm_remap(self):
        it=Item('x','MiscItems','/Lotus/Types/Items/MiscItems/Ferrite',2)
        data={'/lotus/types/items/miscitems/ferrite': {'name':'Ferrite','category':'Resources','tradable':False}}
        apply_item_metadata([it],data)
        self.assertEqual(it.name,'Ferrite')
        attach_catalog([it],[])
        apply_item_metadata([it],data)
        self.assertEqual(it.name,'Ferrite')
        self.assertFalse(it.tradable)
        self.assertFalse(it.slug)
    def test_game_storeitem_alias_is_exact(self):
        it=Item('r','Recipes','/Lotus/StoreItems/Types/Recipes/Weapons/SomethingBlueprint',1)
        data={'/lotus/types/recipes/weapons/somethingblueprint': {'name':'Example Blueprint','category':'Components','tradable':False}}
        apply_item_metadata([it],data)
        self.assertEqual(it.name,'Example Blueprint')
        self.assertFalse(it.tradable)
    def test_unknown_not_guessed(self):
        it=Item('r','Recipes','/Lotus/Types/Recipes/OtherBlueprint',1)
        apply_item_metadata([it],{'/lotus/types/recipes/other': {'name':'Wrong','category':'Components','tradable':True}})
        self.assertEqual(it.name,'')
        self.assertIsNone(it.tradable)

if __name__=='__main__': unittest.main()
