import unittest

from features.build_completeness.rules import equipment_rules, mod_rules, validate

BRATON = '/Lotus/Weapons/Tenno/Rifle/Rifle'
SKANA = '/Lotus/Weapons/Tenno/Melee/LongSword/LongSword'
NIKANA = '/Lotus/Weapons/Tenno/Melee/Swords/KatanaAndWakizashi/Katana'
BLIND = '/Lotus/Weapons/Tenno/Melee/MeleeTrees/KatanaCmbThreeMeleeTree'
SERRATION = '/Lotus/Upgrades/Mods/Rifle/WeaponDamageAmountMod'


def equipment(ref, name, category='Melee', kind='Melee', product='Melee'):
    row = dict(uniqueName=ref, name=name, category=category, type=kind, productCategory=product)
    return dict(id=ref, kind='equipment', **equipment_rules(row))


def mod(ref, name, compat, kind, base, limit):
    row = dict(uniqueName=ref, name=name, type=kind, compatName=compat)
    return dict(id=ref, kind='mod', base_drain=base, max_rank=limit, polarity='madurai', **mod_rules(row))


class BuildRules(unittest.TestCase):
    def setUp(self):
        self.items = [equipment(BRATON, 'Braton', 'Primary', 'Rifle', 'LongGuns'),
                      equipment(SKANA, 'Skana'), equipment(NIKANA, 'Nikana'),
                      mod(BLIND, 'Blind Justice', 'Nikanas', 'Stance Mod', -2, 3),
                      mod(SERRATION, 'Serration', 'Rifle', 'Primary Mod', 4, 10)]

    def check(self, ref, slots, capacity=30):
        return validate(dict(name='Сборка', equipment=[dict(id=ref, slots=slots, capacity=capacity)]), self.items)

    def test_strict_identity_and_slot(self):
        self.assertNotIn('accepts', equipment(SERRATION, 'Skana'))
        self.assertNotIn('fits', mod(SKANA, 'Serration', 'Rifle', 'Primary Mod', 4, 10))
        stance = dict(id=BLIND, rank=3, polarity='universal')
        special = [dict(id='', rank=0, polarity=None)]*8 + [stance]
        self.assertTrue(self.check(NIKANA, special)['valid'])
        for ref, slots in [(SKANA, special), (NIKANA, [stance]), (SERRATION, []), (BRATON, special)]:
            with self.assertRaises(ValueError):
                self.check(ref, slots)

    def test_rank_capacity_and_duplicates(self):
        slot = dict(id=SERRATION, rank=10, polarity='madurai')
        self.assertTrue(self.check(BRATON, [slot], 7)['valid'])
        for slots, capacity in [([slot], 6), ([slot, slot], 30), ([slot], True), ([slot], 61),
                                ([dict(slot, rank=True)], 30), ([dict(slot, rank=11)], 30),
                                ([dict(slot, polarity=None)], 30), ([dict(slot, rank=0.0)], 30)]:
            with self.assertRaises(ValueError):
                self.check(BRATON, slots, capacity)


    def test_exact_weapon_tags_and_exclusions(self):
        semi = '/Lotus/Upgrades/Mods/Rifle/RifleSemiAutoFantasyMod'
        latron = '/Lotus/Weapons/Tenno/Rifle/SemiAutoRifle'
        self.items.extend([dict(mod(semi, 'Semi-Rifle Cannonade', 'Rifle', 'Primary Mod', 4, 5), polarity='vazarin'),
                           equipment(latron, 'Latron', 'Primary', 'Rifle', 'LongGuns')])
        socket = [dict(id=semi, rank=0, polarity='none')]
        with self.assertRaises(ValueError):
            self.check(BRATON, socket)
        self.assertTrue(self.check(latron, socket)['valid'])

        justice = '/Lotus/Upgrades/Mods/Syndicate/HekMod'
        hek = '/Lotus/Weapons/Tenno/Shotgun/QuadShotgun'
        vaykor = '/Lotus/Weapons/Syndicates/SteelMeridian/LongGuns/SMHek'
        self.items.extend([mod(justice, 'Scattered Justice', 'Hek', 'Shotgun Mod', 4, 3),
                           equipment(hek, 'Hek', 'Primary', 'Shotgun', 'LongGuns'),
                           equipment(vaykor, 'Vaykor Hek', 'Primary', 'Shotgun', 'LongGuns')])
        socket = [dict(id=justice, rank=0, polarity='none')]
        self.assertTrue(self.check(hek, socket)['valid'])
        with self.assertRaises(ValueError):
            self.check(vaykor, socket)

    def test_jade_and_tome_exceptions(self):
        jade = equipment('/Lotus/Powersuits/Choir/Choir', 'Jade', 'Warframes', 'Warframe', 'Suits')
        self.assertEqual(jade['sockets'], ['aura', 'aura', 'exilus'])
        tome = '/Lotus/Weapons/Tenno/Grimoire/TnGrimoire'
        self.items.append(dict(id=tome, kind='equipment', **equipment_rules(dict(uniqueName=tome,
            name='Grimoire', category='Secondary', type='Pistol', productCategory='Pistols', slot=0))))
        def card(ref, name, drain):
            path = '/Lotus/Upgrades/Grimoire/'+ref
            self.items.append(mod(path, name, 'Tome', 'Secondary Mod', drain, 3))
            return dict(id=path, rank=0, polarity='none')
        fass = card('FassAuraMod', 'Fass Canticle', 4)
        jahu = card('JahuAuraMod', 'Jahu Canticle', 4)
        xata = card('XataStrikeMod', 'Xata Invocation', 10)
        self.assertTrue(self.check(tome, [fass, xata])['valid'])
        with self.assertRaises(ValueError):
            self.check(tome, [fass, jahu])

    def test_smeeta_and_carrier_have_distinct_ten_slot_libraries(self):
        smeeta = '/Lotus/Types/Game/CatbrowPet/CheshireCatbrowPetPowerSuit'
        carrier = '/Lotus/Types/Sentinels/SentinelPowersuits/CarrierPowerSuit'
        charm = '/Lotus/Types/Friendly/Pets/CatbrowPetPrecepts/CatbrowLuckPrecept'
        self.items.extend([equipment(smeeta, 'Smeeta Kavat', 'Pets', 'Pets', 'KubrowPets'),
                           equipment(carrier, 'Carrier', 'Sentinels', 'Sentinel', 'Sentinels'),
                           mod(charm, 'Charm', 'Smeeta Kavat', 'Companion Mod', 3, 3)])
        slots = [dict(id='', rank=0, polarity=None)]*9 + [dict(id=charm, rank=3, polarity='none')]
        self.assertTrue(self.check(smeeta, slots)['valid'])
        for ref in (carrier, BRATON):
            with self.assertRaises(ValueError):
                self.check(ref, slots[-1:])
        with self.assertRaises(ValueError):
            self.check(smeeta, [dict(id=SERRATION, rank=0, polarity='none')])
