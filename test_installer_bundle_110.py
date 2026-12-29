"""Installer packaging structural regression checks (real EXE build requires Windows)."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import tesseract_bundle as ocr
import tenno_windows_builder as builder


def mzw(path, length=150000):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b'MZ' + b'\0' * (length - 2))


class TestOcrStaging(unittest.TestCase):
    def test_ocr_staging_embeds_exe_dll_and_both_languages(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            src=root/'Windows Tesseract OCR'
            mzw(src/'tesseract.exe')
            (src/'libtesseract-5.dll').write_bytes(b'dll')
            (src/'LICENSE').write_text('Apache-2.0')
            for lang in ('rus','eng'):
                folder=src/'tessdata'
                folder.mkdir(exist_ok=True)
                (folder/f'{lang}.traineddata').write_bytes(b'm'*150000)
            engine=root/'engine'
            mzw(engine/'tenno_engine.exe')
            target=ocr.stage(engine,source=src,allow_network=False)
            self.assertTrue(ocr.valid_payload(target))
            self.assertEqual((target/'libtesseract-5.dll').read_bytes(),b'dll')
            self.assertTrue((target/'LICENSE').exists())
            self.assertEqual(ocr.stage(engine,source=src,allow_network=False), target)

    def test_incomplete_ocr_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            src=root/'tesseract'
            mzw(src/'tesseract.exe')
            folder=src/'tessdata'
            folder.mkdir(parents=True)
            (folder/'eng.traineddata').write_bytes(b'm'*150000)
            engine=root/'engine'
            mzw(engine/'tenno_engine.exe')
            with self.assertRaises(ocr.OcrBundleError):
                ocr.stage(engine,source=src,allow_network=False)
            self.assertFalse(ocr.valid_payload(engine/'tools'/'tesseract'))


class TestFrozenOcrCheck(unittest.TestCase):
    def test_requires_frozen_current_version_and_both_real_title_reads(self):
        from scripts.smoke_windows_bundle import verify_frozen_ocr
        engine = Path('/staged/resources/tenno_engine/tenno_engine.exe')
        env = {'TESSDATA_PREFIX':str(engine.parent/'tools/tesseract/tessdata')}
        expected = json.loads((builder.UI/'package.json').read_text(encoding='utf-8'))['version']
        ok = {'check':'relic_ocr', 'ok':True, 'frozen':True,
              'languages':['rus','eng'], 'version':expected}
        for payload, code, succeeds in (
                (ok, 0, True), ({'event':'ready'}, 0, False),
                ({**ok, 'version':'obsolete'}, 0, False), ({**ok, 'frozen':False}, 0, False),
                ({**ok, 'languages':['eng']}, 0, False), ({**ok, 'ok':False}, 1, False)):
            with self.subTest(payload=payload, exit_code=code):
                result = subprocess.CompletedProcess([], code, json.dumps(payload).encode(), b'')
                with patch('subprocess.run', return_value=result) as run:
                    if succeeds:
                        verify_frozen_ocr(engine, env, expected)
                    else:
                        with self.assertRaises(RuntimeError):
                            verify_frozen_ocr(engine, env, expected)
                self.assertEqual(run.call_args.args[0], [str(engine), '--check-ocr'])
                self.assertIs(run.call_args.kwargs['env'], env)

    def test_source_probe_reports_missing_model_without_starting_engine(self):
        import electron_bridge
        with patch('electron_bridge.Engine', side_effect=AssertionError('unexpected Engine initialisation')), \
             patch('relic_scanner.verify_ocr_runtime', side_effect=RuntimeError('rus.traineddata missing')), \
             patch('electron_bridge.send') as send:
            self.assertEqual(electron_bridge.check_ocr(), 1)
            self.assertEqual(send.call_args.args[0], {
                'check':'relic_ocr', 'ok':False, 'error':'rus.traineddata missing'})

    def test_self_test_rejects_system_ocr_in_packaged_engine(self):
        import electron_bridge
        with patch.object(electron_bridge.sys, 'frozen', True, create=True), \
             patch('relic_scanner.verify_ocr_runtime', return_value='/system/tesseract.exe'), \
             patch('electron_bridge.send') as send:
            self.assertEqual(electron_bridge.check_ocr(), 1)
            self.assertFalse(send.call_args.args[0]['ok'])


class TestWindowsInstallerBuilder(unittest.TestCase):
    def test_installer_requires_ocr_and_preserves_prior_setup_on_failed_pack(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            ui=root/'electron_ui'
            prev=ui/'release'/'TENNO_TRADE_Setup_0.6.5-beta.1.exe'
            prev.parent.mkdir(parents=True)
            prev.write_bytes(b'previous working installer')
            (root/'requirements.txt').write_text('')
            (ui/'package.json').write_text('{"version":"0.6.5-beta.1"}')
            for path in ['electron/dist/electron.exe','.bin/vite.cmd','.bin/electron-builder.cmd','svelte']:
                f=ui/'node_modules'/path
                f.parent.mkdir(parents=True,exist_ok=True)
                if path == 'svelte': f.mkdir(exist_ok=True)
                else: f.write_bytes(b'installed')
            cmd=[]
            def fake_run(self, command, *, cwd=builder.ROOT, required=True, env=None):
                cmd.append(' '.join(map(str,command)))
                value=cmd[-1]
                if 'backend_build_cache.py check' in value or 'frontend_build_cache.py check' in value: return False
                if '-m PyInstaller' in value:
                    mzw(ui/'backend_dist'/'tenno_engine'/'tenno_engine.exe')
                if 'run build' in value:
                    dst=ui/'dist'/'index.html';dst.parent.mkdir(parents=True,exist_ok=True)
                    dst.write_text('compiled')
                if 'run pack:installer' in value:
                    raise builder.BuildError('Simulated NSIS failure')
                return True
            with patch.object(builder,'ROOT',root),patch.object(builder,'UI',ui),\
                 patch.object(builder,'RELEASE',ui/'release'),patch.object(builder,'STAGING',ui/'release_stage'),\
                 patch.object(builder.Build,'run',fake_run),patch.object(builder.shutil,'which',return_value='npm.cmd'),\
                 patch('tesseract_bundle.stage', return_value=root/'stub'),\
                 patch('tesseract_bundle.valid_payload',return_value=True):
                # dependencies and previous cache mocked; every pack error is fatal.
                b=builder.Build('installer')
                with self.assertRaises(builder.BuildError):b.build()
            self.assertIn('run pack:installer',' '.join(cmd))
            self.assertEqual(prev.read_bytes(),b'previous working installer')

if __name__ == '__main__': unittest.main()
