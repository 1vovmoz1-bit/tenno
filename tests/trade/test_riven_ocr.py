import base64
import io
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

from PIL import Image

import riven_ocr as ocr


OLD = 'Торид Кри-Виси\n+123,4% Урон\n−12% Отдача\nРанг:8\nЦиклы: 0'
NEW = 'Torid Acri-visi\n+100.5% Damage\n-11% Recoil\nMod Rank 8\nRerolls: 1'
META = {'a': {'name':'Torid', 'name_ru':'Торид', 'category':'Primary'}}


class RivenOCR(unittest.TestCase):
    def test_localized(self):
        old, new = ocr.scan({'texts':[OLD, NEW]}, META)['cards']
        self.assertEqual((old['weapon'], new['weapon']), ('Торид','Torid'))
        self.assertEqual((old['rank'], old['cycles'], new['rank'], new['cycles']), (8,0,8,1))
        self.assertEqual(old['attributes'][0], dict(name='Урон', unit='%', value=123.4))
        self.assertEqual(new['attributes'][1], dict(name='Recoil', unit='%', value=-11))

    def test_unreliable(self):
        card = ocr.parse_card('Mastery Rank 8\nRank 9\nRolls 3\nRolls 5\n16\n100% Damage\n+1O% Recoil')
        self.assertEqual([card[k] for k in ('weapon','rank','cycles','attributes')], [None,None,None,[]])
        self.assertEqual(ocr.parse_card('+10% Damage\n+20% damage')['attributes'], [])

    def test_validation(self):
        for args in ({}, {'texts':[]}, {'texts':['a'*2401]}, {'pair':'1','image':''}):
            with self.assertRaises(ValueError):
                ocr.scan(args)

    @patch('riven_ocr.verify_ocr_runtime')
    @patch('pytesseract.image_to_data')
    def test_png_columns(self, tesseract, runtime):
        buf = io.BytesIO()
        Image.new('RGB',(800,400)).save(buf,format='PNG')
        tesseract.return_value = dict(text=['+10%','Damage','+11%','Damage','Rank','4'],
            conf=[95,95,95,95,95,26], left=[30,120,1050,1140,30,120],
            top=[30,30,30,30,70,70], width=[50]*6, block_num=[1,1,2,2,3,3],
            par_num=[1]*6,line_num=[1]*6)
        cards = ocr.scan({'image':base64.b64encode(buf.getvalue()).decode(), 'pair':True})['cards']
        self.assertEqual([c['attributes'][0]['value'] for c in cards],[10,11])
        self.assertIsNone(cards[0]['rank'])
        self.assertEqual(tesseract.call_args.kwargs['lang'],'rus+eng')

    @patch('relic_auto.capture_warframe_client')
    @patch('riven_ocr._read')
    def test_auto_unverified_never_captures_or_reads_game(self, read, capture):
        # Even a current opt-in/log hint must not permit general screen OCR.
        read.return_value=['chat private\n'+NEW,NEW]
        self.assertFalse(ocr.AUTO_SCREEN_VERIFIED)
        for action in (ocr.capture_single, ocr.capture_pair):
            self.assertIsNone(action(lambda:False, META))
            self.assertIsNone(action(lambda:True, META))
        capture.assert_not_called()
        read.assert_not_called()

    @patch('riven_ocr._read',return_value=[OLD,NEW])
    def test_native_file_sized_above_ipc_limit_without_inline_transfer(self, read):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'cards.PNG'
            Image.effect_noise((800,600),80).convert('RGB').save(path,format='PNG')
            self.assertGreater(path.stat().st_size,160000)
            args={'path':str(path),'pair':True}
            self.assertEqual(len(ocr.scan_file(args,META)['cards']),2)
            self.assertEqual(read.call_count,1)
            with self.assertRaises(ValueError):
                ocr.scan({'image':base64.b64encode(path.read_bytes()).decode(),'pair':True},META)
            for bad in ({'path':str(path),'pair':1},{'path':str(path.with_suffix('.json')),'pair':True}):
                with self.assertRaises(ValueError):
                    ocr.scan_file(bad,META)
            with path.open('wb') as f:
                f.truncate(ocr.MAX_PNG+1)
            with self.assertRaises(ValueError):
                ocr.scan_file(args,META)
            self.assertEqual(read.call_count,1)
