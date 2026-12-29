import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from item_database import load_database, TTL
from mod_localization import load_mod_russian


class GameGuideTest(unittest.TestCase):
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

    def test_build_cache_cannot_reuse_a_bundle_missing_the_guide(self):
        from frontend_build_cache import renderer_outputs_exist
        with tempfile.TemporaryDirectory() as tmp:
            ui = Path(tmp)
            (ui / 'dist').mkdir()
            (ui / 'dist' / 'index.html').touch()
            (ui / 'game-guide.html').touch()
            self.assertFalse(renderer_outputs_exist(ui))
            (ui / 'dist' / 'game-guide.html').touch()
            self.assertTrue(renderer_outputs_exist(ui))
