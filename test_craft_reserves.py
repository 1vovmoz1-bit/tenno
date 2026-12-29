"""Exercise the real dispatcher against an isolated reserve file, never WFM."""
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch, Mock

from core import snapshot_from_root
from electron_bridge import Engine
from sales_planner import ReserveBook


class CraftReservesTest(unittest.TestCase):
    def setUp(self):
        cache = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch('electron_bridge.CACHE_DIR', cache))
        self.path = cache / 'sale_reserves_v1.json'
        engine = self.engine = Engine.__new__(Engine)
        engine.lock = threading.RLock()
        engine.trade = Mock(spec=[])
        engine._restored_inventory = engine._sales_dirty = False
        engine._sales_changed_at = 0
        engine.snapshot = snapshot_from_root(dict(LastInventorySync=f'{int(time.time()):08x}'+'0'*16, MiscItems=[
            dict(ItemType='/Lotus/Part', ItemCount=3), dict(ItemType='/Lotus/Second', ItemCount=4)]))
        engine.items = engine.snapshot.items
        self.key = engine.items[0].key
        self.args = dict(fingerprint=engine.snapshot.fingerprint, needs={'/Lotus/Part': 2, '/Lotus/Second': 1})

    def test_preview_explicit_confirm_once_and_preserve(self):
        rule = dict(key=self.key, keep_last=True, manual=1, mastery=1, craft=0)
        ReserveBook(self.path).change(dict(item=rule), self.engine.items, [])
        before = self.path.read_bytes()
        offer = self.engine.dispatch('craft_reserve_preview', self.args)
        self.assertEqual(len(offer['rows']), 2)
        with self.assertRaises(ValueError):
            self.engine.dispatch('craft_reserve_confirm', dict(ticket=offer['ticket']))
        self.assertEqual(before, self.path.read_bytes())
        args = dict(ticket=offer['ticket'], confirmed=True)
        self.assertEqual(self.engine.dispatch('craft_reserve_confirm', args), {'changed': 2})
        with self.assertRaises(ValueError):
            self.engine.dispatch('craft_reserve_confirm', args)
        self.assertEqual(ReserveBook(self.path).items[self.key], dict(keep_last=True, manual=1, mastery=1, craft=2))
        self.assertEqual([item.quantity for item in self.engine.items], [3, 4])
        self.assertEqual(self.engine.dispatch('craft_reserve_preview', self.args)['rows'], [])
        self.assertEqual(self.engine.trade.mock_calls, [])

    def test_changed_rule_aborts_whole_batch(self):
        offer = self.engine.dispatch('craft_reserve_preview', self.args)
        rule = dict(key=self.key, keep_last=False, manual=1, mastery=0, craft=0)
        ReserveBook(self.path).change(dict(item=rule), self.engine.items, [])
        before = self.path.read_bytes()
        with self.assertRaises(ValueError):
            self.engine.dispatch('craft_reserve_confirm', dict(ticket=offer['ticket'], confirmed=True))
        self.assertEqual(before, self.path.read_bytes())

    def test_bad_request_changed_snapshot_and_stale_stock(self):
        for needs in [{}, {'/Lotus/Part':True}, {'/Lotus/Part':4}, {'/Lotus/Other':1}]:
            with self.assertRaises(ValueError):
                self.engine.dispatch('craft_reserve_preview', dict(self.args, needs=needs))
        offer = self.engine.dispatch('craft_reserve_preview', self.args)
        self.engine.snapshot = snapshot_from_root({'MiscItems':[]})
        with self.assertRaises(ValueError):
            self.engine.dispatch('craft_reserve_confirm', dict(ticket=offer['ticket'], confirmed=True))
        self.engine._restored_inventory = True
        with self.assertRaises(ValueError):
            self.engine.dispatch('craft_reserve_preview', self.args)
        self.assertFalse(self.path.exists())
