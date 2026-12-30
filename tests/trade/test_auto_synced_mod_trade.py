"""Synced owned mod listing must not require a redundant button press."""
import time
import unittest

from core import Item
from planner import auto_confirm_synced_mod, eligible, make_draft


def mod_item(**changes):
    values = dict(
        key='owned_mod', source='RawUpgrades',
        game_ref='/Lotus/Upgrades/Mods/TestMod', quantity=3,
        slug='test_mod', market_id='exact_wfm_id',
        name='Test Mod', tradable=None, game_tradable=None,
        rank=0, max_rank=5, best_sell=9, sell_per_trade=1,
        price_checked=time.time(),
    )
    values.update(changes)
    return Item(**values)


class SyncedModPermissionTests(unittest.TestCase):
    def test_verified_mod_draft_needs_no_user_toggle(self):
        item = mod_item()
        self.assertFalse(eligible(item)[0])
        self.assertTrue(auto_confirm_synced_mod(item, True))
        draft = make_draft(item, 'fingerprint', quantity=1, platinum=9,
                           manual_check=auto_confirm_synced_mod(item, True))
        self.assertEqual(draft.market_id, 'exact_wfm_id')
        self.assertTrue(draft.is_manual_tradability)

    def test_unverified_stock_is_never_approved(self):
        self.assertFalse(auto_confirm_synced_mod(mod_item(), False))

    def test_known_nontradable_is_never_approved(self):
        self.assertFalse(auto_confirm_synced_mod(mod_item(tradable=False), True))
        self.assertFalse(eligible(mod_item(tradable=False), manual_check=True)[0])
        self.assertFalse(auto_confirm_synced_mod(mod_item(game_tradable=False), True))

    def test_non_mods_and_unmatched_items_not_approved(self):
        self.assertFalse(auto_confirm_synced_mod(mod_item(source='Recipes'), True))
        self.assertFalse(auto_confirm_synced_mod(mod_item(slug=''), True))
        self.assertFalse(auto_confirm_synced_mod(mod_item(market_id=''), True))

    def test_unsafe_variants_empty_stock_rank_are_rejected(self):
        self.assertFalse(auto_confirm_synced_mod(mod_item(variant_unhandled=True), True))
        self.assertFalse(auto_confirm_synced_mod(mod_item(quantity=0), True))
        self.assertFalse(auto_confirm_synced_mod(mod_item(rank=2, max_rank=None), True))

    def test_ranked_requiem_instances_with_known_charges_qualify(self):
        ref='/Lotus/Upgrades/Mods/Immortal/ImmortalOneMod'
        self.assertTrue(auto_confirm_synced_mod(mod_item(
            game_ref=ref,charges=3,max_charges=3,max_rank=None), True))
        self.assertTrue(auto_confirm_synced_mod(mod_item(
            game_ref=ref,charges=1,max_rank=None), True))
        self.assertTrue(auto_confirm_synced_mod(mod_item(
            game_ref=ref,source='Upgrades',charges=3,max_rank=None), True))
        self.assertFalse(auto_confirm_synced_mod(mod_item(
            game_ref=ref,source='Upgrades',charges=None,max_rank=None), True))


if __name__ == '__main__':
    unittest.main()
