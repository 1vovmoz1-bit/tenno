"""Focused tests for fast portable Windows build caching."""
from pathlib import Path
import tempfile
import unittest

from backend_build_cache import fingerprint, is_current, record, restore


class FastBuildTests(unittest.TestCase):
    def test_reuse_only_after_successful_engine_build(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / 'electron_bridge.py').write_text('print("ok")', encoding='utf-8')
            (root / 'requirements.txt').write_text('pillow>=10', encoding='utf-8')
            self.assertFalse(is_current(root))
            engine = root / 'electron_ui' / 'backend_dist' / 'tenno_engine' / 'tenno_engine.exe'
            stamp = root / 'electron_ui' / '_pybuild' / '.tenno_engine_sha256'
            stamp.parent.mkdir(parents=True)
            engine.parent.mkdir(parents=True)
            engine.write_bytes(b'mocked')
            stamp.write_text(fingerprint(root), encoding='ascii')
            self.assertTrue(is_current(root))
            (root / 'electron_bridge.py').write_text('print("changed")', encoding='utf-8')
            self.assertFalse(is_current(root))

    def test_build_scripts_do_not_invalidate_engine(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / 'electron_bridge.py').write_text('print(1)', encoding='utf-8')
            (root / 'requirements.txt').write_text('', encoding='utf-8')
            before = fingerprint(root)
            (root / 'BUILD_ELECTRON_WINDOWS.cmd').write_text('echo changed', encoding='utf-8')
            (root / 'frontend_build_cache.py').write_text('print(1)', encoding='utf-8')
            (root / 'build_native_webview2.py').write_text('print(2)', encoding='utf-8')
            self.assertEqual(before, fingerprint(root))

    def test_reuse_engine_across_different_project_folders(self):
        with tempfile.TemporaryDirectory() as d:
            parent = Path(d)
            global_cache = parent / 'global_cache'
            one = parent / 'version1'
            two = parent / 'version2'
            for folder in (one, two):
                folder.mkdir()
                (folder / 'electron_bridge.py').write_text('unchanged backend', encoding='utf-8')
                (folder / 'requirements.txt').write_text('', encoding='utf-8')
            engine = one / 'electron_ui' / 'backend_dist' / 'tenno_engine'
            engine.mkdir(parents=True)
            (engine / 'tenno_engine.exe').write_bytes(b'portable-engine-test')
            (engine / 'python311.dll').write_bytes(b'fixture-dll')
            self.assertTrue(record(one, global_cache=global_cache))
            self.assertTrue(restore(two, global_cache=global_cache))
            self.assertTrue(is_current(two))
            self.assertEqual((two / 'electron_ui' / 'backend_dist' / 'tenno_engine' / 'python311.dll').read_bytes(),b'fixture-dll')
            (two / 'electron_bridge.py').write_text('modified backend', encoding='utf-8')
            self.assertFalse(is_current(two))
            self.assertFalse(restore(two, global_cache=global_cache))

    def test_tests_do_not_invalidate_engine(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / 'main.py').write_text('ok', encoding='utf-8')
            (root / 'requirements.txt').write_text('', encoding='utf-8')
            before = fingerprint(root)
            (root / 'test_thing.py').write_text('assert True', encoding='utf-8')
            self.assertEqual(before, fingerprint(root))


if __name__ == '__main__':
    unittest.main()
