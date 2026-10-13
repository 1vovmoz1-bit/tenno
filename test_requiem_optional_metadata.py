"""Regression: a 3/3 stack does not need optional maxCharges metadata."""
import unittest
from core import Item
from planner import eligible

REF = '/Lotus/Upgrades/Mods/Immortal/ImmortalFiveMod'

def requiem(source='RawUpgrades',charges=3,max_charges=None):
    it=Item('key',source,REF,4,rank=0,charges=charges)
    it.slug='ris_requiem_mod'
    it.market_id='id'
    it.tradable=True
    it.max_charges=max_charges
    return it

class OptionalCharges(unittest.TestCase):
    def test_missing_max_charges_is_valid_for_raw_stack(self):
        ok,reason=eligible(requiem())
        self.assertTrue(ok,reason)
    def test_explicit_max_is_valid(self):
        self.assertTrue(eligible(requiem(max_charges=3))[0])
    def test_wrong_max_is_rejected(self):
        self.assertFalse(eligible(requiem(max_charges=2))[0])
    def test_unknown_charges_still_blocked(self):
        self.assertFalse(eligible(requiem(source='Upgrades',charges=None))[0])
    def test_non_raw_instance_is_not_assumed_clean(self):
        self.assertFalse(eligible(requiem(source='Upgrades'))[0])
    def test_installed_without_quantity_is_blocked(self):
        it=requiem();it.quantity=0;it.equipped_quantity=1
        self.assertFalse(eligible(it)[0])

if __name__=='__main__':unittest.main()
