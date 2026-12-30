import unittest

from core import Item, filter_live_orders
from inventory_prices import InventoryPriceCache
import core


class RequiemPublicQuotes(unittest.TestCase):
    def setUp(self):
        # WFM /v2/item/fass advertises maxRank=3 and omits maxCharges.
        self.item = Item('fass', 'RawUpgrades', '/Lotus/Upgrades/Mods/Immortal/ImmortalSixMod',
                         0, slug='fass', market_id='fass', rank=0, charges=3, max_rank=3)

    def test_rank_only_catalog_does_not_infer_charges_from_unfiltered_top(self):
        rows = [dict(type='sell', platinum=price, rank=rank, user={'status': 'ingame'})
                for rank, price in [(3, 8), (0, 9), (None, 8)]]
        self.assertEqual(filter_live_orders(rows, self.item), [rows[1]])
        self.assertEqual(core.inventory_quote_variant(self.item), {'rank': 0})

    def test_charge_capability_and_zero_remaining(self):
        self.item.max_charges = 3
        self.item.rank, self.item.charges = 3, 0
        self.assertEqual(core.inventory_quote_variant(self.item), {'rank': 3, 'charges': 0})
        self.item.max_rank = None
        self.assertEqual(core.inventory_quote_variant(self.item), {'charges': 0})

    def test_old_unfiltered_quote_is_not_reused(self):
        self.assertNotEqual(InventoryPriceCache.key(self.item), 'verified:fass|r:0|c:3')

    def test_unknown_variant_cannot_supply_a_suggested_price(self):
        self.item.rank = self.item.charges = None
        with self.assertRaises(ValueError):
            core.inventory_quote_variant(self.item)

    def test_conflicting_top_variant_cannot_supply_a_price(self):
        for field, expected, actual in [('rank', 0, 3), ('charges', 3, 0), ('rank', 0, None)]:
            with self.subTest(field=field, actual=actual), self.assertRaises(RuntimeError):
                core._top_price([{'type': 'sell', 'platinum': 8, field: actual}], 'sell',
                                [(field, expected)])
