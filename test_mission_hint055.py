"""Regression: helper exit 3 guides user to Orbiter/Mods; other errors remain distinct."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import inventory_provider as provider


class MockProcess:
    def __init__(self, code):
        self.code = code
    def poll(self):
        return self.code
    def wait(self, timeout=None):
        return self.code


class MissionHint055Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.exe = Path(self.tmp.name) / provider.HELPER_FILENAME
        self.exe.write_bytes(b'MZ')

    def invoke_helper(self, code):
        with patch.object(provider.sys, 'platform', 'win32'), patch.object(
            provider.subprocess, 'Popen', return_value=MockProcess(code)
        ):
            return provider.acquire_with_helper(self.exe, timeout=1.0)

    def test_code3_advises_orbiter_and_mods(self):
        with self.assertRaises(provider.InventoryNotReadyError) as caught:
            self.invoke_helper(3)
        message = str(caught.exception)
        self.assertIn('Орбитер', message)
        self.assertIn('Моды', message)
        self.assertIn('повтори', message)
        self.assertIn('3', message)
        self.assertNotIn('токен', message.lower())

    def test_other_code_is_generic_not_misclassified(self):
        with self.assertRaises(provider.InventorySourceError) as caught:
            self.invoke_helper(7)
        self.assertNotIsInstance(caught.exception, provider.InventoryNotReadyError)
        self.assertIn('код 7', str(caught.exception))

    def test_hint_is_explicit_in_current_provider_and_sync_remains_in_ui(self):
        hint = provider.ORBITER_MODS_HINT
        self.assertIn('Орбитер', hint)
        self.assertIn('Моды', hint)
        self.assertIn('повтори синхронизацию', hint)
        ui=(Path(__file__).parent/'electron_ui'/'src'/'App.svelte').read_text(encoding='utf-8')
        self.assertIn("'sync_helper'", ui)



if __name__ == '__main__':
    unittest.main()
