"""Offline tests for the source-curated fish and mineral encyclopedia."""
import unittest
from resource_guide import FISH, MINERALS, guide_for


class GuideTests(unittest.TestCase):
    def test_unique_species_and_mining_materials(self):
        self.assertEqual(len(FISH), 44)
        self.assertEqual(len(MINERALS), 30)
        self.assertEqual(sum(x['guide_category'] == 'Ores' for x in MINERALS.values()), 12)
        self.assertEqual(sum(x['guide_category'] == 'Gems' for x in MINERALS.values()), 18)

    def test_fish_excludes_boots_and_size_variants(self):
        for name in ('Boot', "Crewman's Boot", 'Stocking'):
            self.assertIsNone(guide_for('Fish', name))
        self.assertIsNotNone(guide_for('Fish', 'Murkray'))
        self.assertIsNone(guide_for('Fish', 'Murkray Large'))

    def test_murkray_conditions_and_russian_search_alias(self):
        fish = guide_for('Fish', 'Murkray')
        self.assertEqual(fish['zone'], 'Равнины Эйдолона')
        self.assertEqual(fish['habitat'], 'Океан')
        self.assertEqual(fish['bait'], 'Murkray Bait')
        self.assertEqual(fish['search_alias'], 'Мюркрей')
        self.assertEqual(fish['phase'], 'День и ночь')

    def test_duviri_fish_do_not_claim_traditional_spear(self):
        for name in ('Haav', 'Inaak', 'Namaes', 'Seonn', 'Xiran'):
            row = guide_for('Fish', name)
            self.assertIn('Золотая пасть', row['equipment'])
            self.assertEqual(row['zone'], 'Дувири')

    def test_deimos_ore_and_gem_veins_are_distinct(self):
        self.assertEqual(guide_for('Resources', 'Thaumica')['habitat'], 'Жёлтые жилы')
        self.assertEqual(guide_for('Resources', 'Xenorhast')['habitat'], 'Синие жилы')
        self.assertEqual(guide_for('Resources', 'Pyrol')['habitat'], 'Красные жилы')

    def test_invalid_and_unknown_names_fail_closed(self):
        self.assertIsNone(guide_for('Fish', None))
        self.assertIsNone(guide_for('Resources', 'Murkray'))
        self.assertIsNone(guide_for('Fish', 'Murkray Bait'))
        self.assertIsNone(guide_for('Resources', 'Venerol Blueprint'))
        self.assertIsNone(guide_for('Mods', 'Pyrol'))
        row = guide_for('Fish', 'Murkray')
        row['zone'] = 'wrong'
        self.assertEqual(guide_for('Fish', 'Murkray')['zone'], 'Равнины Эйдолона')


if __name__ == '__main__':
    unittest.main()
