"""Offline recovery, including a verified empty inventory. No executable or account."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from inventory_provider import InventoryNotReadyError, load_inventory_file
from snapshot_cache import load_last_snapshot, save_last_snapshot
from tests.inventory.test_inventory_paging import fixture
from tests.inventory.test_inventory_provider050 import full_root


class SyncRecovery(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / 'inventory.json'
        self.cache = Path(tmp.name) / 'cache.json'
        self.engine = e = fixture(0)
        del e.state
        e.trade = Mock(connected=False, username='')
        e.sessions = Mock(baro_enabled=False)
        e.orders, e.auto, e._restored_inventory = [], False, False
        e._relic_status = Mock(return_value={})
        e.stock_changes = Mock()
        self.events = self.enterContext(patch('electron_bridge.send'))
        self.save = self.enterContext(patch('electron_bridge.save_last_snapshot',
                                            side_effect=lambda sn: save_last_snapshot(sn, self.cache)))

    def write(self, root):
        self.file.write_text(json.dumps(root))
        return {'path': str(self.file), 'invalidate_only': True}

    def test_result_from_previous_account_is_not_applied(self):
        self.write(full_root())
        sn = load_inventory_file(self.file)
        def switch_account(_):
            self.engine._history_epoch += 1
            return sn
        with patch('electron_bridge.ensure_helper'), patch('electron_bridge.acquire_with_helper', side_effect=switch_account):
            with self.assertRaisesRegex(ValueError, 'Аккаунт изменился'):
                self.engine.sync_helper({})
        self.save.assert_not_called()
        self.events.assert_not_called()

    def test_empty_is_known_only_after_complete_snapshot(self):
        e = self.engine
        self.assertIsNone(e.state()['inventory_count'])
        root = full_root()
        root['MiscItems'] = []
        data = e.import_inventory(self.write(root))['state']
        self.assertEqual(data['inventory_count'], 0)
        self.assertEqual(data['inventory_source'], 'file')
        self.assertTrue(data['inventory_saved_at'])
        cached, stamp = load_last_snapshot(self.cache)
        self.assertEqual(cached.items, [])
        self.assertFalse(cached.verified_for_trading)
        self.assertTrue(stamp)
        self.cache.write_text('{"schema":1,"items":[]}')
        self.assertIsNone(load_last_snapshot(self.cache))
        self.cache.write_text('{"schema":1,"items":[],"item_count":0}')
        self.assertIsNone(load_last_snapshot(self.cache))

    def test_partial_auth_failure_disk_failure_and_retry(self):
        e = self.engine
        e.import_inventory(self.write(full_root()))
        before = e.snapshot, e.state(), e._relic_revision
        self.events.reset_mock()
        e.stock_changes.accept.reset_mock()
        partial = full_root()
        partial.pop('Upgrades')
        partial['Recipes'] = [{'ItemType':'/Lotus/Types/Recipes/Test','ItemCount':1}]
        self.assertTrue(e.import_inventory(self.write(partial))['preview_ignored'])
        e.stock_changes.accept.reset_mock()
        root = full_root()
        root['MiscItems'][0]['ItemCount'] = 7
        self.write(root)
        new = load_inventory_file(self.file)
        with patch('electron_bridge.ensure_helper'), patch('electron_bridge.acquire_with_helper',
                side_effect=[InventoryNotReadyError('код 3'), new, new]):
            with self.assertRaises(InventoryNotReadyError):
                e.sync_helper({})
            with patch('electron_bridge.save_last_snapshot', side_effect=OSError):
                with self.assertRaises(OSError):
                    e.sync_helper({})
            self.assertEqual((e.snapshot, e.state(), e._relic_revision), before)
            self.events.assert_not_called()
            e.stock_changes.accept.assert_not_called()
            data = e.sync_helper({'invalidate_only': True})
        self.assertEqual(data['state']['inventory_source'], 'helper')
        self.assertEqual(e.items[0].quantity, 7)
        e.stock_changes.accept.assert_called_once_with(new)
        self.events.assert_called_once_with({'event': 'inventory_changed', 'observations': True})
