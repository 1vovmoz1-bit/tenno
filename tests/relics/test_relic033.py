import os
import sys
import unittest
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from relic_scanner import (normalize_name, validate_roi, crop_reward_slots,
                           best_catalog_match, recognize_rewards, DEFAULT_ROI)

CATALOG = [
    {'slug':'forma_blueprint','i18n':{'ru':{'name':'Чертёж Формы'},'en':{'name':'Forma Blueprint'}},'ducats':0},
    {'slug':'braton_prime_barrel','i18n':{'ru':{'name':'Ствол Братон Прайм'},'en':{'name':'Braton Prime Barrel'}},'ducats':15},
    {'slug':'burston_prime_stock','i18n':{'ru':{'name':'Приклад Бёрстон Прайм'},'en':{'name':'Burston Prime Stock'}},'ducats':45},
    {'slug':'paris_prime_string','i18n':{'ru':{'name':'Тетива Парис Прайм'},'en':{'name':'Paris Prime String'}},'ducats':25},
]

class RelicTests(unittest.TestCase):
    def test_name_normalization(self):
        self.assertEqual(normalize_name('БЁРСТОН:   ПРАЙМ!'), 'берстон прайм')
    def test_roi_bad(self):
        for roi in [(-1,0,.9,.5),(.2,.2,.1,.9),(0,.4,.2,.6)]:
            with self.assertRaises(ValueError):validate_roi(roi)
    def test_crop_four_equal(self):
        im=Image.new('RGB',(1600,900),'black')
        crops=crop_reward_slots(im,(.1,.4,.9,.7))
        self.assertEqual(len(crops),4)
        self.assertEqual({i.width for i in crops},{320})
    def test_full_match(self):
        result=best_catalog_match(['Тетива Парис Прайм'],CATALOG)
        self.assertEqual(result.slug,'paris_prime_string')
        self.assertEqual(result.ducats,25)
    def test_english_match(self):
        result=best_catalog_match(['Braton Prime Barrel'],CATALOG)
        self.assertEqual(result.slug,'braton_prime_barrel')
    def test_ambiguous_refuse(self):
        result=best_catalog_match(['Обломок мусора'],CATALOG)
        self.assertEqual(result.slug,'')
        self.assertTrue(result.problem)
    def test_blank_refuse(self):
        self.assertFalse(best_catalog_match([''],CATALOG).slug)
    def test_four_separate(self):
        im=Image.new('RGB',(1600,900))
        words=iter(['Чертёж Формы','Ствол Братон Прайм','Приклад Бёрстон Прайм','Тетива Парис Прайм'])
        result=recognize_rewards(im,CATALOG,(.1,.3,.9,.7),ocr_func=lambda i:[next(words)])
        self.assertEqual([r.slug for r in result],[x['slug'] for x in CATALOG])
    def test_only_readonly(self):
        # scanner is image-only, no filesystem/API/game-process interactions
        text=(Path(__file__).resolve().parents[2] / 'relic_scanner.py').read_text(encoding='utf-8')
        for banned in ('WriteProcessMemory','pymem','ReadProcessMemory','EE.log','win32api.SendInput'):
            self.assertNotIn(banned,text)

if __name__=='__main__':unittest.main()
