"""Focused source/projection regression; no network, WFM, inventory or game calls."""
import unittest

from catalog_combat import combat_profile
from item_database import DatabaseView, compact


class CatalogCombatTest(unittest.TestCase):
    def test_pellet_modes_and_percent_units(self):
        # Minimal subset of WFCD/warframe-items@4d46e714, data/json/Primary.json, Hek.
        raw = dict(name='Hek', uniqueName='/Lotus/Weapons/Tenno/Shotgun/Shotgun',
                   totalDamage=75, criticalChance=.1, procChance=.10714287,
                   magazineSize=4, reloadTime=2, multishot=7, attacks=[
                       dict(name='Normal Attack', speed=2.17, crit_chance=10, crit_mult=2,
                            status_chance=10.7, damage=dict(impact=11.25, slash=15, puncture=48.75))])
        row = compact('Primary', [raw])[0]
        view = DatabaseView(1,[row],[],[],None)
        self.assertNotIn('combat', view.page('all','all',0,'')['items'][0])
        p = view.detail(row['ref'])['detail']['combat']
        mode, = p['modes']
        self.assertEqual((mode['total'], p['multishot'], mode['status_chance']), (75,7,10.7))
        self.assertEqual((p['magazineSize'],p['reloadTime']), (4,2))

    def test_attacks_are_not_summed_or_filled_from_base(self):
        # WFCD Acceltra names/damage; omit crit on the second mode to test incomplete data.
        p = combat_profile('Primary',dict(totalDamage=70,criticalChance=.32,attacks=[
            dict(name='Rocket Impact',damage=dict(impact=35),crit_chance=32),
            dict(name='Rocket Explosion',damage=dict(slash=8.8,puncture=35.2))]))
        first, second = p['modes']
        self.assertEqual((first['total'], second['total']), (35,44))
        self.assertNotIn('crit_chance',second)

    def test_missing_nonfinite_zero_and_categories(self):
        p = combat_profile('Melee',dict(damage=dict(impact=5,slash=None),procChance=0,
                                        criticalChance=float('nan'),range=2.5,magazineSize=0))
        mode, = p['modes']
        self.assertEqual(mode['damage'],{'impact':5})
        self.assertEqual(mode['status_chance'],0)
        self.assertNotIn('total',mode)
        self.assertNotIn('crit_chance',mode)
        self.assertNotIn('magazineSize',p)
        self.assertEqual(combat_profile('Warframes',dict(shield=0,armor=True)),{'kind':'frame','shield':0})
        self.assertIsNone(combat_profile('Fish',dict(armor=100)))

    def test_root_only_fraction_vs_attack_percent(self):
        p = combat_profile('Secondary',dict(criticalChance=.12,procChance=.06,damage={'total':24}))
        mode,=p['modes']
        self.assertEqual((mode['crit_chance'],mode['status_chance'],mode['total']), (12,6,24))

    def test_old_offline_cache_retries_once_not_on_every_open(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from item_database import _read_category, load_database

        with TemporaryDirectory() as tmp, patch('item_database.urlopen',side_effect=OSError('offline')) as network:
            directory = Path(tmp)
            row = dict(name='Hek',ref='/Lotus/Weapon',category='Primary',criticalChance=.1,recipe=None,_component_refs=[])
            file = directory/'Primary.json'
            file.write_text(json.dumps([row]),encoding='utf-8')
            # This legacy fixture has no verified equipment ID or saved rank cap.
            expected = {**row, 'maxLevelCap': None}
            for local_only in (True,False,False):
                stale = []
                self.assertEqual(_read_category('Primary',directory,local_only=local_only,stale=stale),[expected])
                self.assertEqual(stale,['Primary'])
            self.assertEqual(network.call_count,1)
            _read_category('Primary',directory,refresh=True)
            self.assertEqual(network.call_count,2)
            fresh = {**row,'maxLevelCap':30,'combat':{'kind':'gun','modes':[]}}
            file.write_text(json.dumps([fresh]),encoding='utf-8')
            collection,_ = load_database(directory,local_only=True,collection=True)
            self.assertNotIn('combat', next(r for r in collection if r['ref']==row['ref']))
            self.assertEqual(network.call_count,2)
