"""Focused relic rewards and Russian mod localization contracts; no network."""
from __future__ import annotations
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace

import relic_contents as rc
from mod_localization import extract_russian_mods, load_mod_russian
from electron_bridge import Engine


class MockResponse(io.BytesIO):
    def __enter__(self):return self
    def __exit__(self,*_args):self.close()


class RelicTests(unittest.TestCase):
    def test_english_and_game_ref_identity(self):
        self.assertEqual(rc.identity('Axi A13 Intact')['state'],'Intact')
        self.assertEqual(rc.identity('Реликвия Axi A13','/Lotus/Types/Game/Projections/AxiA13Platinum')['state'],'Radiant')
        self.assertIsNone(rc.identity('Unrelated item'))

    def test_rewards_only_for_exact_refinement(self):
        rows={'tier':'Axi','relicName':'A13','rewards':{'Intact':[{'itemName':'Bronco Prime Barrel','rarity':'Common','chance':25.33}],
                    'Radiant':[{'itemName':'Bronco Prime Barrel','rarity':'Common','chance':16.67},
                               {'itemName':'Rare Item','rarity':'Rare','chance':10}]}}
        self.assertEqual(rc.parse_response(rows,state='Radiant')['rewards'][1]['chance'],10)
        self.assertEqual(len(rc.parse_response(rows,state='Intact')['rewards']),1)
        self.assertEqual(rc.parse_response(rows,state='Flawless')['rewards'],[])
        self.assertEqual(rc.parse_response(rows,state=None)['rewards'],[])

    def test_fetch_caches_exact_relic_and_works_offline(self):
        row={'tier':'Axi','relicName':'A13','rewards':{'Intact':[{'itemName':'Prime Blueprint','rarity':'Rare','chance':2}]}}
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp)
            seen=[]
            def get(request,timeout):
                seen.append(request.full_url)
                return MockResponse(json.dumps(row).encode())
            first=rc.get_relic_contents('Axi A13 Intact',directory=folder,opener=get)
            self.assertEqual(first['rewards'][0]['rarity'],'Редкая')
            self.assertTrue(seen[0].endswith('/Axi/A13.json'))
            second=rc.get_relic_contents('Axi A13 Intact',directory=folder,
                  opener=lambda *x,**kw: self.fail('No fetch expected on fresh cache'))
            self.assertEqual(second['rewards'],first['rewards'])

    def test_refuses_mismatched_server_relic(self):
        row={'tier':'Axi','relicName':'A22','rewards':{'Intact':[{'itemName':'Wrong','rarity':'Rare','chance':2}]}}
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ValueError,'недоступна'):
                rc.get_relic_contents('Axi A13 Intact',directory=Path(temp),
                    opener=lambda *_args,**_kw:MockResponse(json.dumps(row).encode()))

    def test_real_wfcd_name_field_rejects_wrong_origin_in_network_and_old_cache(self):
        def data(code, **extra):
            return json.dumps(dict(tier='Lith', name=code, rewards={'Intact':[
                {'itemName':'Zephyr Prime Systems Blueprint','chance':2}]}, **extra)).encode()
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'Lith_Z1.json'
            path.write_bytes(data('Z2'))
            def get(*args, **kwargs):
                return MockResponse(data('Z1', relicName='Z2'))
            with self.assertRaisesRegex(ValueError, 'недоступна'):
                rc.get_relic_contents('Lith Z1 Intact', directory=path.parent, opener=get)
            result=rc.get_relic_contents('Lith Z1 Intact', directory=path.parent,
                opener=lambda *a, **k: MockResponse(data('Z1')))
            self.assertEqual(result['rewards'][0]['chance'], 2)

    def test_bridge_rejects_non_relic(self):
        eng=Engine.__new__(Engine)
        eng._item=lambda key: SimpleNamespace(name='Khra',game_ref='/Lotus/Upgrades/Mods/Other',source='Upgrades',slug='',key=key)
        with self.assertRaisesRegex(ValueError,'не является реликвией'):
            eng.relic_contents({'key':'mod'})


class RussianLocalizationTests(unittest.TestCase):
    def setUp(self):self.key='/lotus/upgrades/mods/examplemod'
    def test_extract_item_first_and_lang_first(self):
        entry={'name':'Пример','description':'Увеличивает урон','levelStats':[{'stats':['+15% урон']}]}
        for src in [{self.key:{'ru':entry}}, {'ru':{self.key:entry}}, {self.key:entry}]:
            result=extract_russian_mods(src,[self.key])
            self.assertEqual(result[self.key]['stats_ru'][0],['+15% урон'])
            self.assertEqual(result[self.key]['description_ru'],'Увеличивает урон')
    def test_missing_translation_is_not_english(self):
        self.assertFalse(extract_russian_mods({self.key:{'en':{'description':'English only'}}},[self.key]))
    def test_disk_cache_avoids_fetch(self):
        with tempfile.TemporaryDirectory() as temp:
            file=Path(temp)/'Mods.ru.json'
            file.write_text(json.dumps({'_format':2,'items':{self.key:{'description_ru':'Привет','stats_ru':[]}}}),encoding='utf-8')
            value=load_mod_russian([self.key],file=file,opener=lambda *_args,**_kw:self.fail('Unexpected network'))
            self.assertEqual(value[self.key]['description_ru'],'Привет')

if __name__=='__main__':unittest.main()
