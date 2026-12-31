"""Public WFCD identities and schema; synthetic XP/holdings. No game or market I/O."""
from datetime import datetime, timezone
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import RLock
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from core import snapshot_from_root
from features.collection_crafting.projection import collection_snapshot
from features.goal_engine import sources
from item_database import compact, with_progress, _read_category


BRAMMA = '/Lotus/Weapons/Grineer/Bows/GrnBow/GrnBowWeapon'
KUVA_HEK = '/Lotus/Weapons/Grineer/KuvaLich/LongGuns/Hek/KuvaHekWeapon'
PARACESIS = '/Lotus/Weapons/Orokin/BallasSword/BallasSwordWeapon'
HEK = '/Lotus/Weapons/Tenno/Shotgun/QuadShotgun'
AYANGA = '/Lotus/Weapons/Grineer/HeavyWeapons/GrnHeavyGrenadeLauncher'


class MasteryEvidence(unittest.TestCase):
    def test_exact_xp_thresholds_and_partial_ownership_through_all_three_views(self):
        rows = compact('Primary', [dict(name='Kuva Bramma', uniqueName=BRAMMA, maxLevelCap=40),
                    dict(name='Kuva Hek', uniqueName=KUVA_HEK, maxLevelCap=40),
                    dict(name='Hek', uniqueName=HEK)])
        rows += compact('Melee', [dict(name='Paracesis', uniqueName=PARACESIS, maxLevelCap=40)])
        rows += compact('Arch-Gun', [dict(name='Kuva Ayanga', uniqueName=AYANGA, maxLevelCap=40)])
        xp_rows = [dict(ItemType=ref, XP=xp) for ref, xp in
                   [(BRAMMA, 450000), (KUVA_HEK, 799999), (PARACESIS, 800000), (HEK, 450000)]]
        for extra_sections, expected_bramma_stock in (({}, None), ({'LongGuns': []}, 0),
                ({'LongGuns': [None]}, None), ({'LongGuns': [dict(ItemType=BRAMMA)]}, 1)):
            with self.subTest(extra_sections=extra_sections):
                sn = snapshot_from_root(dict(MiscItems=[], XPInfo=xp_rows, Melee=[],
                                             SpaceGuns=[dict(ItemType=AYANGA)], **extra_sections))
                sn.synced_utc = datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')
                engine = SimpleNamespace(lock=RLock(), snapshot=sn, catalog={}, metadata={}, price_cache=None,
                                         _sales_dirty=False, _restored_inventory=False, _sales_changed_at=0)
                view, _ = with_progress(rows, sn)
                guide = {r['ref']: r for r in view}
                with patch('item_database.load_database', return_value=(rows, [])), \
                     patch('mod_localization.load_mod_russian', return_value={}), \
                     patch('features.collection_crafting.projection.cached_ingredient_art', return_value={}), \
                     patch.object(sources, '_cached_category', return_value=[]), \
                     patch.object(sources, 'relic_snapshot', return_value={}), \
                     patch.object(sources, 'project_routes', return_value=dict(items=[], warnings=[])), \
                     patch.object(sources, '_offers', return_value=([], {}, None, [])):
                    collection = {r['id']: r for r in collection_snapshot(engine, local_only=True)['items']}
                    goals = {r['id']: r for r in sources.snapshot(engine, {'masteryId': BRAMMA})['items']}
                for ref, expected in ((BRAMMA, False), (KUVA_HEK, False), (PARACESIS, True),
                                      (HEK, True), (AYANGA, None)):
                    self.assertIs(guide[ref]['mastered'], expected)
                    self.assertIs(goals[ref]['mastered'], expected)
                    self.assertEqual(collection[ref]['mastery']['status'],
                                     {True:'mastered', False:'unmastered', None:'unknown'}[expected])
                for ref, count in ((BRAMMA, expected_bramma_stock), (PARACESIS, 0), (AYANGA, 1)):
                    self.assertIs(guide[ref]['owned'], None if count is None else count > 0)
                    self.assertEqual(collection[ref]['quantity'], count)
                    self.assertEqual(goals[ref]['owned'], count)

    def test_legacy_cache_offline_then_refresh_once_in_public_schema(self):
        source = [dict(name='Kuva Bramma', uniqueName=BRAMMA, maxLevelCap=40),
                  dict(name='Hek', uniqueName=HEK),
                  dict(name='Not in pinned export', uniqueName='/Lotus/Test/FutureGun', maxLevelCap=40)]
        old = [dict(category='Primary', ref=r['uniqueName'], name=r['name'], maxLevel=30,
                    recipe=None, combat={}, _component_refs=[]) for r in source]
        sn = snapshot_from_root(dict(MiscItems=[], XPInfo=[
            dict(ItemType=r['uniqueName'], XP=450000) for r in source]))
        def states(rows):
            return [r['mastered'] for r in with_progress(rows, sn)[0]]
        with TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory/'Primary.json').write_text(json.dumps(old), encoding='utf-8')
            stale = []
            with patch('item_database.urlopen', side_effect=AssertionError('offline')) as net:
                cached = _read_category('Primary', directory, local_only=True, stale=stale)
                self.assertEqual(states(cached), [False, True, None])
                self.assertEqual(stale, ['Primary'])
                net.assert_not_called()
            with patch('item_database.urlopen', return_value=BytesIO(json.dumps(source).encode())) as net:
                fresh = _read_category('Primary', directory)
                self.assertEqual(states(fresh), [False, True, False])
                self.assertEqual(states(_read_category('Primary', directory)), states(fresh))
                net.assert_called_once()

    def test_malformed_cap_and_xp_do_not_become_confirmed_mastery(self):
        row, = compact('Primary', [dict(name='Unknown', uniqueName='/Lotus/Future/Example', maxLevelCap=True)])
        sn = snapshot_from_root(dict(MiscItems=[], XPInfo=[dict(ItemType=row['ref'], XP=800000)]))
        self.assertIsNone(with_progress([row], sn)[0][0]['mastered'])
        row, = compact('Primary', [dict(name='Kuva Hek', uniqueName=KUVA_HEK, maxLevel=30, maxLevelCap=40)])
        for xp in (None, True, -1):
            sn = snapshot_from_root(dict(MiscItems=[], XPInfo=[dict(ItemType=KUVA_HEK, XP=xp)]))
            self.assertIsNone(with_progress([row], sn)[0][0]['mastered'])
        self.assertEqual(row['maxLevelCap'], 40)
