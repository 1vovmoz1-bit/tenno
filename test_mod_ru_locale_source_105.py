"""Targeted regressions for WFCD's real per-language Russian locale catalog."""
from __future__ import annotations
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
import mod_localization as ml


class Response(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self,*args): self.close()


class RuLocaleTests(unittest.TestCase):
    MOD='/Lotus/Upgrades/Mods/Archwing/Rifle/ArchwingRifleFireRateMod'
    OTHER='/Lotus/Upgrades/Mods/Example'
    def setUp(self):
        self.dir=tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.file=Path(self.dir.name)/'Mods.ru.json'
        self.log=Path(self.dir.name)/'mod_ru.log'
        logger=patch.object(ml,'LOG_FILE',self.log)
        logger.start();self.addCleanup(logger.stop)
        self.payload={
            self.MOD:{'name':'Быстрый возврат','levelStats':[{'stats':['+20% скорострельности']}], 'description':'Увеличивает скорострельность'},
            self.OTHER:{'name':'Второй мод','description':'Другой русский мод'},
            '/Lotus/Other/Decor':{'name':'Декор','description':'Украшение'},
        }
    def mock_opener(self,seen=None):
        def opener(req,timeout):
            if seen is not None: seen.append(req.full_url)
            return Response(json.dumps(self.payload,ensure_ascii=False).encode())
        return opener
    def test_uses_actual_locale_file_not_generic_mods_collection(self):
        self.assertIn('/data/json/i18n/ru.json',ml.URL)
        self.assertNotIn('api.warframestat.us/mods?',ml.URL)
        self.assertEqual(ml.extract_russian_mods(self.payload,[self.MOD.lower()])[self.MOD.lower()]['description_ru'],'Увеличивает скорострельность')
    def test_cyrillic_stats_and_exact_normalized_ids(self):
        rows=ml.extract_russian_mods(self.payload,[self.MOD,'/Lotus/Different'])
        self.assertEqual(list(rows),[self.MOD.lower()])
        self.assertEqual(rows[self.MOD.lower()]['stats_ru'],[['+20% скорострельности']])
    def test_english_only_collection_is_not_falsely_applied(self):
        payload=[{'uniqueName':self.MOD,'description':'Increase fire rate','levelStats':[{'stats':['+20% fire rate']}]}]
        self.assertEqual(ml.extract_russian_mods(payload,[self.MOD]),{})
    def test_urgent_populates_whole_cache_for_background_and_restart(self):
        seen=[]
        urgent=ml.load_one_mod_russian(self.MOD,'Quick Return',mod_refs=[self.MOD,self.OTHER],file=self.file,opener=self.mock_opener(seen))
        self.assertEqual(urgent['description_ru'],'Увеличивает скорострельность')
        self.assertEqual(len(seen),1)
        cache=json.loads(self.file.read_text(encoding='utf8'))
        self.assertEqual(cache['_format'],2)
        self.assertIn(self.OTHER.lower(),cache['items'])
        later=ml.load_mod_russian([self.OTHER],file=self.file,opener=lambda *_a,**_k:self.fail('Downloaded twice'))
        self.assertEqual(later[self.OTHER.lower()]['name_ru'],'Второй мод')
    def test_fallback_after_github_http_error(self):
        seen=[]
        def opener(req,timeout):
            seen.append(req.full_url)
            if len(seen)==1:raise HTTPError(req.full_url,404,'missing',{},None)
            return Response(json.dumps(self.payload,ensure_ascii=False).encode())
        found=ml.load_mod_russian([self.MOD],file=self.file,opener=opener)
        self.assertIn(self.MOD.lower(),found)
        self.assertEqual(len(seen),2)
        self.assertIn('mirror=1',ml.read_mod_ru_log(file=self.log))
    def test_missing_translation_cannot_match_by_similar_name(self):
        self.payload={self.OTHER:{'name':'Same English Name','description':'Чужой текст'}}
        missing=ml.load_one_mod_russian(self.MOD,'Same English Name',mod_refs=[self.MOD,self.OTHER],file=self.file,opener=self.mock_opener())
        self.assertIsNone(missing)
        self.assertIn('no_ru_fields',ml.read_mod_ru_log(file=self.log))

if __name__=='__main__':unittest.main()
