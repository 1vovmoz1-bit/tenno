"""Targeted tests: only build cache invalidation, no UI or trading changes."""
import tempfile
import unittest
from pathlib import Path

from backend_build_cache import fingerprint as backend_fingerprint
from frontend_build_cache import fingerprint, is_current


class FrontendCacheTests(unittest.TestCase):
    def test_ui_change_invalidates_ui_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            ui=root/'electron_ui'; (ui/'src').mkdir(parents=True)
            (ui/'dist').mkdir(parents=True)
            (ui/'_ui_build').mkdir(parents=True)
            (ui/'index.html').write_text('<div>test</div>',encoding='utf-8')
            (ui/'dist'/'index.html').write_text('built',encoding='utf-8')
            source=ui/'src'/'App.svelte';source.write_text('v1',encoding='utf-8')
            (root/'electron_bridge.py').write_text('trade bridge',encoding='utf-8')
            (root/'requirements.txt').write_text('',encoding='utf-8')
            (ui/'_ui_build'/'.tenno_vite_sha256').write_text(fingerprint(root),encoding='ascii')
            self.assertTrue(is_current(root))
            python_before=backend_fingerprint(root)
            source.write_text('v2',encoding='utf-8')
            self.assertFalse(is_current(root))
            self.assertEqual(python_before,backend_fingerprint(root))

    def test_native_code_or_windows_scripts_dont_invalidate_vite(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            ui=root/'electron_ui'; (ui/'src').mkdir(parents=True)
            (ui/'src'/'App.svelte').write_text('ui',encoding='utf-8')
            before=fingerprint(root)
            (ui/'native').mkdir()
            (ui/'native'/'main.cjs').write_text('background',encoding='utf-8')
            (root/'BUILD_ELECTRON_WINDOWS.cmd').write_text('echo build',encoding='utf-8')
            self.assertEqual(before,fingerprint(root))

    def test_public_assets_trigger_new_vite_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            ui=root/'electron_ui';(ui/'public'/'wukong').mkdir(parents=True)
            art=ui/'public'/'wukong'/'hero.svg'
            art.write_text('one',encoding='utf-8')
            before=fingerprint(root)
            art.write_text('two',encoding='utf-8')
            self.assertNotEqual(before,fingerprint(root))

if __name__=='__main__':unittest.main()
