"""Single-item WFM publication from an authenticated saved inventory snapshot.

No real network request is made; publish_batch is mocked.
"""
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from core import Item
from electron_bridge import Engine


class SavedModPublicationTests(unittest.TestCase):
    def setUp(self):
        self.engine = Engine.__new__(Engine)  # avoid background watchers/login
        self.engine.lock = threading.RLock()
        self.engine._restored_inventory = True
        self.engine.snapshot = SimpleNamespace(
            fingerprint="saved-snapshot", verified_for_trading=False)
        self.engine.trade = SimpleNamespace(connected=True)
        self.mod = Item(
            key="RawUpgrades:/Lotus/Upgrades/Mods/TestMod:5",
            source="RawUpgrades", game_ref="/Lotus/Upgrades/Mods/TestMod",
            quantity=2, rank=5, max_rank=5, name="Тестовый мод",
            slug="test_mod", market_id="test-wfm-id", tradable=None,
            best_sell=10, price_checked=time.time())
        self.engine.items = [self.mod]
        self.args = dict(key=self.mod.key, quantity=1, platinum=10)
        self.published = []

    def publish(self, args=None):
        def stub_publish(client, drafts, rows, fingerprint):
            self.published.extend(drafts)
            return [(drafts[0], "published", "mock")]
        with patch("electron_bridge.publish_batch", side_effect=stub_publish):
            return self.engine.publish(self.args if args is None else args)

    def test_unknown_tradability_saved_mod_is_allowed(self):
        result = self.publish()
        self.assertEqual(result["results"][0]["status"], "published")
        self.assertEqual(len(self.published), 1)
        self.assertTrue(self.published[0].is_manual_tradability)

    def test_verified_tradeability_does_not_require_manual_check(self):
        self.mod.tradable = True
        self.publish()
        self.assertFalse(self.published[0].is_manual_tradability)

    def test_explicit_untradable_mod_still_blocked(self):
        self.mod.tradable = False
        with self.assertRaisesRegex(ValueError, "tradable=false"):
            self.publish()
        self.assertFalse(self.published)

    def test_missing_exact_market_id_still_blocked(self):
        self.mod.market_id = ""
        with self.assertRaises(ValueError):
            self.publish()
        self.assertFalse(self.published)

    def test_quantity_cannot_exceed_saved_stock(self):
        with self.assertRaises(ValueError):
            self.publish({**self.args, "quantity": 3})
        self.assertFalse(self.published)

    def test_unrestored_unverified_snapshot_is_not_authorized(self):
        self.engine._restored_inventory = False
        with self.assertRaisesRegex(ValueError, "синхронизирован"):
            self.publish()
        self.assertFalse(self.published)

    def test_nonmod_still_needs_explicit_stock_confirmation(self):
        other = Item(
            key="MiscItems:/Lotus/Types/Items/Resource:0",
            source="MiscItems", game_ref="/Lotus/Types/Items/Resource",
            quantity=2, name="Ресурс", slug="test_resource",
            market_id="resource-id", tradable=True,
            best_sell=10, price_checked=time.time())
        self.engine.items = [other]
        self.args["key"] = other.key
        with self.assertRaisesRegex(ValueError, "Подтверди вручную"):
            self.publish()
        self.assertFalse(self.published)
        self.publish({**self.args, "stock_confirmed": True})
        self.assertEqual(len(self.published), 1)

    def test_price_is_still_required_to_be_fresh(self):
        self.mod.price_checked = time.time() - 3600
        with self.assertRaisesRegex(ValueError, "Цена устарела"):
            self.publish()
        self.assertFalse(self.published)


if __name__ == "__main__":
    unittest.main()
