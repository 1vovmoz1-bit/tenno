"""Targeted regressions for the localization endpoint and safe WFM item matching."""
from __future__ import annotations
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace

from mod_localization import URL, extract_russian_mods, load_one_mod_russian, load_mod_russian
from core import Item, attach_catalog


class MockResponse(io.BytesIO):
    def __enter__(self):return self
    def __exit__(self,*args):self.close()


class RussianEndpointTests(unittest.TestCase):
    ref='/lotus/upgrades/mods/galvanizedtest'
    def test_real_dedicated_locale_url(self):
        self.assertIn('/data/json/i18n/ru.json',URL)
    def test_localized_mod_collection_parsing(self):
        rows={self.ref:{'name':'Галерея Злобы','description':'Увеличивает урон','levelStats':[{'stats':['+20% урона']}]},
              '/lotus/upgrades/mods/another':{'description':'Чужой текст'}}
        output=extract_russian_mods(rows,[self.ref])
        self.assertEqual(output[self.ref]['description_ru'],'Увеличивает урон')
        self.assertEqual(output[self.ref]['stats_ru'][0],['+20% урона'])
        self.assertEqual(len(output),1)
    def test_english_only_text_never_reported_as_russian(self):
        rows={self.ref:{'description':'Increase weapon damage by 20%',
               'levelStats':[{'stats':['+20% damage']}]}}
        self.assertEqual(extract_russian_mods(rows,[self.ref]),{})
    def test_single_item_uses_exact_unique_name(self):
        calls=[]
        def get(request,timeout):
            calls.append(request.full_url)
            return MockResponse(json.dumps({self.ref:{'description':'Увеличивает урон'}},ensure_ascii=False).encode())
        with tempfile.TemporaryDirectory() as d:
            row=load_one_mod_russian(self.ref,'Gallery of Malice',file=Path(d)/'cache.json',opener=get)
        self.assertEqual(row['description_ru'],'Увеличивает урон')
        self.assertIn('/i18n/ru.json',calls[0])
    def test_missing_exact_id_never_falls_back_to_name(self):
        with tempfile.TemporaryDirectory() as d:
            def opener(req,timeout):
                return MockResponse(json.dumps({'/Lotus/Other':{'description':'Чужой текст'}},ensure_ascii=False).encode())
            self.assertIsNone(load_one_mod_russian(self.ref,'Gallery of Malice',file=Path(d)/'cache.json',opener=opener))
    def test_full_cache_download_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'Mods.ru.json'
            seen=[]
            def opener(req,timeout):
                seen.append(req.full_url)
                return MockResponse(json.dumps({self.ref:{'description':'Урон увеличен'}},ensure_ascii=False).encode())
            row=load_mod_russian([self.ref],file=path,opener=opener)
            self.assertEqual(row[self.ref]['description_ru'],'Урон увеличен')
            again=load_mod_russian([self.ref],file=path,opener=lambda *_a,**_kw:self.fail('Second request'))
            self.assertEqual(row,again)
            self.assertEqual(len(seen),1)

class SafeCatalogMatchTests(unittest.TestCase):
    def test_normalized_storeitems_ref_matches_exact_game_mod(self):
        with patch('core.load_detail_cache',return_value={}):
            item=Item(key='mod',source='Upgrades',game_ref='/Lotus/Upgrades/Mods/Example',quantity=1,rank=0)
            catalog=[{'id':'valid-id','slug':'example_mod',
                      'gameRef':'/Lotus/StoreItems/Upgrades/Mods/Example',
                      'i18n':{'en':{'name':'Example Mod'}}}]
            found,ambiguous=attach_catalog([item],catalog)
            self.assertEqual((found,ambiguous),(1,0))
            self.assertEqual(item.market_id,'valid-id')
    def test_unrelated_game_ref_cannot_publish(self):
        with patch('core.load_detail_cache',return_value={}):
            item=Item(key='mod',source='Upgrades',game_ref='/Lotus/Upgrades/Mods/Example',quantity=1,rank=0)
            item.game_name='Example Mod'
            catalog=[{'id':'wrong-id','slug':'example_mod',
                      'gameRef':'/Lotus/Upgrades/Mods/Different',
                      'i18n':{'en':{'name':'Example Mod'}}}]
            found,_=attach_catalog([item],catalog)
            self.assertEqual(found,0)
            self.assertEqual(item.market_id,'')
            self.assertEqual(item.market_candidate_slug,'')

if __name__=='__main__':unittest.main()
