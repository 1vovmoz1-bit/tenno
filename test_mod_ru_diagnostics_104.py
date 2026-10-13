"""No-network tests for actionable mod translation diagnostics."""
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from types import SimpleNamespace
import threading
import time
import mod_localization as ml
from electron_bridge import Engine


class Result(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *_): self.close()


class DiagnosticTests(unittest.TestCase):
    REF='/Lotus/Upgrades/Mods/Test'

    def test_http_error_is_logged_without_raw_body(self):
        with tempfile.TemporaryDirectory() as d, patch.object(ml,'LOG_FILE',Path(d)/'log.txt'):
            def failing(req, timeout):
                raise HTTPError(req.full_url, 404, 'secret response content', {}, None)
            self.assertIsNone(ml.load_one_mod_russian(self.REF,'Test Mod',opener=failing))
            lines=ml.read_mod_ru_log()
            self.assertIn('HTTP 404',lines)
            self.assertIn('by=uniqueName',lines)
            self.assertIn('mirror=2',lines)
            self.assertNotIn('secret response content',lines)

    def test_english_only_or_wrong_identifier_explains_failure(self):
        with tempfile.TemporaryDirectory() as d, patch.object(ml,'LOG_FILE',Path(d)/'log.txt'):
            def get(req,timeout):
                row={'uniqueName':self.REF,'name':'Test Mod','description':'+20% damage'}
                if 'by=name' in req.full_url: row['uniqueName']='/Lotus/Upgrades/Mods/Other'
                return Result(json.dumps(row).encode())
            self.assertIsNone(ml.load_one_mod_russian(self.REF,'Test Mod',opener=get))
            lines=ml.read_mod_ru_log()
            self.assertIn('no_ru_fields',lines)
            self.assertIn('no_ru_fields',lines)

    def test_log_is_bounded_and_read_only(self):
        with tempfile.TemporaryDirectory() as d:
            file=Path(d)/'log.txt'
            for i in range(6): ml.mod_ru_log('status','/Lotus/Example',str(i),'ok',file=file)
            text=ml.read_mod_ru_log(2,file=file)
            self.assertEqual(len(text.splitlines()),2)
            self.assertIn('result=5',text)
            self.assertNotIn('result=0',text)

    def test_background_status_is_not_claimed_when_not_running(self):
        engine=Engine.__new__(Engine)
        engine.lock=threading.RLock()
        engine._mod_ru_requested=False
        engine._mod_ru_started=False
        engine._mod_ru_catalog_ready=False
        engine._mod_ru_next_retry=time.time()+100
        engine.metadata={self.REF.casefold():{'name':'Test Mod','category':'Mods'}}
        engine._item=lambda _key:SimpleNamespace(key='example',game_ref=self.REF,source='Upgrades',name='Test Mod',game_name='Test Mod',slug='',market_id='',quantity=1)
        with tempfile.TemporaryDirectory() as d, patch.object(ml,'LOG_FILE',Path(d)/'log.txt'):
            with patch('electron_bridge.load_one_mod_russian',return_value=None):
                result=engine.mod_localization_item({'key':'example'})
            self.assertFalse(result['ready'])
            self.assertIn('не удалось',result['reason'])
            self.assertNotIn('загружается в фоне',result['reason'])
            with patch('electron_bridge.read_mod_ru_log',return_value='diagnostics'):
                self.assertEqual(engine.dispatch('mod_localization_log',{'limit':12}),{'text':'diagnostics'})

if __name__=='__main__': unittest.main()
