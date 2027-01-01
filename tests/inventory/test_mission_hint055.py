"""Offline helper failures. Never launch the installed helper or touch the real cache."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import inventory_provider as provider
from snapshot_cache import load_last_snapshot, save_last_snapshot
from tests.inventory.test_inventory_provider050 import full_root


class HelperFailureTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.exe = Path(tmp.name) / provider.HELPER_FILENAME
        self.exe.write_bytes(b'MZ')

    def invoke(self, code, payload=None, engine=None):
        def launch(*args, cwd, **kwargs):
            path = Path(cwd) / 'inventory.json'
            self.assertFalse(path.exists())
            if payload is not None:
                path.write_text(payload, encoding='utf8')
            return Mock(poll=Mock(return_value=code))

        with (patch.object(provider, 'HELPER_DIGEST', provider.hashlib.sha256(b'MZ').hexdigest()),
              patch.object(provider.sys, 'platform', 'win32'),
              patch.object(provider.subprocess, 'Popen', side_effect=launch)):
            if engine is None:
                return provider.acquire_with_helper(self.exe, timeout=1)
            with patch('electron_bridge.ensure_helper', return_value=self.exe):
                return engine.sync_helper({'invalidate_only': True})

    def test_exit_codes_and_local_file_errors_are_distinct(self):
        for code, payload, reason in (
            (3, None, 'Запрос инвентаря не отправлен'),
            (3, json.dumps(full_root()), 'авторизации'),
            (5, None, 'выполнить запрос'),
            (6, None, 'некорректный ответ'),
            (7, None, 'код helper: 7'),
            (0, None, 'без inventory.json'),
            (0, '{', 'корректный JSON'),
            (0, '{}', 'структуры инвентаря'),
        ):
            with self.subTest(code=code, reason=reason):
                with self.assertRaisesRegex(provider.InventorySourceError, reason) as caught:
                    self.invoke(code, payload)
                self.assertEqual(isinstance(caught.exception, provider.InventoryNotReadyError), code == 3)

    def test_game_log_extra_fields(self):
        root = full_root()
        root['Suits'][0]['UnlockLevel'] = 1
        root['Upgrades'] = [{'ItemType': '/Lotus/Upgrades/Mods/Test',
                             'UpgradeFingerprint': {'lvl': 0}}]
        root['RawUpgrades'] = [{'ItemType': '/Lotus/Upgrades/Mods/Other', 'ItemCount': 0}]
        root.update(CrewMembers=[{'IsNew': True}], Mailbox={}, WebFlags=[],
                    DialogueHistory={'Dialogues': [{'WeeklyRewardDate': 0}]})
        sn = self.invoke(0, json.dumps(root))
        self.assertTrue(sn.verified_for_trading)
        self.assertEqual(sn.items[0].quantity, 12)

    def test_failed_sync_keeps_restored_cache_and_does_not_notify(self):
        from tests.inventory.test_inventory_paging import fixture
        engine = fixture(1)
        cache = self.exe.parent / 'last_inventory_snapshot.json'
        save_last_snapshot(self.invoke(0, json.dumps(full_root())), cache)
        original = cache.read_bytes()
        previous, _ = load_last_snapshot(cache)
        engine.snapshot = previous
        engine.items = previous.items
        engine._restored_inventory = True
        partial = full_root()
        del partial['Upgrades']
        partial['Recipes'] = [{'ItemType': '/Lotus/Types/Recipes/Test', 'ItemCount': 1}]
        ref = '/Lotus/Types/Items/MiscItems/Test'
        malformed = []
        for section, row in [
            ('MiscItems', {}), ('MiscItems', {'ItemType': ref}),
            ('MiscItems', {'ItemType': '/Lotus/ ', 'ItemCount': 1}),
            ('MiscItems', {'ItemType': ref, 'ItemCount': '12'}),
            ('Recipes', {'ItemType': ref}), ('RawUpgrades', {'ItemType': ref, 'ItemCount': True}),
            ('Upgrades', {'ItemType': '/Lotus/', 'ItemCount': 1}),
            ('Upgrades', {'ItemType': ref, 'ItemCount': -1}),
        ]:
            broken = full_root()
            broken[section] = [row]
            malformed.append((0, json.dumps(broken)))
        with (patch('electron_bridge.send') as send, patch.object(engine, '_bind_catalog'),
              patch('electron_bridge.save_last_snapshot', side_effect=OSError('disk full')) as save):
            for code, payload in [(3, None), (0, '{'), (0, '{}'), (0, json.dumps(partial)), *malformed]:
                with self.assertRaises(provider.InventorySourceError):
                    self.invoke(code, payload, engine)
                self.assertIs(engine.snapshot, previous)
                self.assertIs(engine.items, previous.items)
            save.assert_not_called()
            with self.assertRaisesRegex(OSError, 'disk full'):
                self.invoke(0, json.dumps(full_root()), engine)
            self.assertIs(engine.snapshot, previous)
            self.assertIs(engine.items, previous.items)
            self.assertTrue(engine._restored_inventory)
            self.assertFalse(engine.snapshot.verified_for_trading)
            self.assertEqual(cache.read_bytes(), original)
            send.assert_not_called()
