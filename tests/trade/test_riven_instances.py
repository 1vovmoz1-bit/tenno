import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from inventory_provider import load_inventory_file
from riven_instances import display_rivens
from snapshot_cache import save_last_snapshot

REF = '/Lotus/Upgrades/Mods/Randomized/LotusRifleRandomModRare'
FP = {'lvl': 0, 'rerolls': 4, 'polarity': 'madurai', 'family': 'Винтовка',
      'veiled': False, 'compat': '/Lotus/Weapons/Mock', 'weapon': 'Mock',
      'attributes': [{'name': 'Damage', 'name_ru': 'Урон', 'value': 142.5, 'unit': '%', 'positive': True},
                     {'name': 'Магазин', 'value': -12, 'unit': '%', 'positive': False}]}


def mod(uid, fp=FP, count=1):
    return {'ItemType': REF, 'ItemId': {'$oid': uid}, 'ItemCount': count,
            'UpgradeFingerprint': json.dumps(fp)}


class RivenTests(unittest.TestCase):
    def load(self, upgrades, raw=None, complete=True):
        root = dict(Suits=[{'ItemType': '/Lotus/Suits/Mock'}], MiscItems=[], Recipes=[],
                    Upgrades=upgrades, RawUpgrades=raw or [])
        if complete:
            root.update(RegularCredits=0, PlayerLevel=1, TradesRemaining=1)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'mock.json'
            path.write_text(json.dumps({'InventoryJson': json.dumps(root)}), encoding='utf8')
            return load_inventory_file(path)

    def test_identity_across_reorder_and_reroll_no_trade_or_cache(self):
        a, b = mod('private-id-1'), mod('private-id-2')
        snapshot = self.load([a, b, a])
        first, second = snapshot.rivens
        self.assertNotEqual(first['key'], second['key'])
        self.assertEqual(self.load([b, mod('private-id-1', dict(FP, rerolls=8))]).rivens[1]['key'], first['key'])
        self.assertFalse(snapshot.items)
        rows = display_rivens(snapshot.rivens, {'/lotus/weapons/mock': {'name_ru': 'Макет'}})
        self.assertEqual(rows[0]['weapon'], 'Макет')
        self.assertEqual(rows[0]['rank'], 0)
        self.assertEqual([a['name'] for a in rows[0]['attributes']], ['Урон', 'Магазин'])
        self.assertNotIn('private-id', json.dumps(rows))
        self.assertNotIn('/Lotus/', json.dumps(rows))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'cache.json'
            save_last_snapshot(snapshot, path)
            self.assertNotIn(first['key'], path.read_text(encoding='utf8'))

    def test_no_id_stack_and_conflict(self):
        snapshot = self.load([mod(None), mod(None), mod('same'), mod('same', {'veiled': True})],
                             [mod(None, {}, 4)])
        self.assertEqual(len({r['key'] for r in snapshot.rivens}), 4)
        self.assertTrue(all(r['uncertain'] for r in snapshot.rivens))
        self.assertEqual(snapshot.rivens[-1]['count'], 4)
        self.assertEqual(snapshot.rivens[2]['riven_state'], 'unknown')
        self.assertFalse(snapshot.rivens[2]['attributes'])

    def test_no_hidden_or_inferred_attributes(self):
        for fp in [dict(FP, veiled=True), dict(FP, riven_state='veiled'),
                   dict(FP, veiled=None), {}, None]:
            row, = self.load([mod('a', fp)]).rivens
            self.assertFalse(row['attributes'] or row['weapon'] or row['weapon_ref'])
        row, = self.load([mod('a', {'veiled': False, 'buffs': [{'Value': 23}]})]).rivens
        self.assertEqual(row['attributes'], [])
        self.assertIsNone(row['cycles'])
        self.assertIsNone(row['rank'])

    def test_missing_data_or_unverified_preview(self):
        self.assertEqual(self.load([]).rivens, [])
        self.assertEqual(self.load([mod('a')], complete=False).rivens, [])
        self.assertEqual(self.load([dict(mod('a'), ItemType='/Lotus/Mods/Normal')]).rivens, [])

    def test_import_response_is_separate_from_trade_page(self):
        from tests.inventory.test_inventory_paging import fixture
        engine = fixture(0)
        snapshot = self.load([mod('private-id')])
        engine.metadata['/lotus/weapons/mock'] = {'name_ru': 'Макет'}
        with patch.object(engine, '_bind_catalog'), patch('electron_bridge.save_last_snapshot'):
            response = engine._accept_inventory(snapshot, {'invalidate_only': True})
            self.assertEqual(response['rivens'][0]['weapon'], 'Макет')
            self.assertNotIn('items', response)
            self.assertNotIn('rivens', engine.inventory())
            self.assertEqual(engine.items, [])
            snapshot.verified_for_trading = False
            self.assertEqual(engine._accept_inventory(snapshot, {})['rivens'], [])
