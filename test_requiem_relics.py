"""Offline Requiem contracts. IDs and legacy slots from WFCD, Eterna from DE Update 42."""
import unittest
from unittest.mock import Mock, patch

from core import Item
from electron_bridge import Engine
from features.farm_routes.relics import relic_sources
from features.farm_routes.sources import farm_sources
from inventory_paging import inventory_names, item_name, query_inventory
from item_database import _locations
from relic_contents import get_relic_contents, identity, requiem_contents

PREFIX = '/Lotus/Types/Game/Projections/T5VoidProjectionImmortal'


class RequiemRelicTests(unittest.TestCase):
    def test_exact_legacy_variants_before_stale_labels(self):
        codes = [('A', 'I', 'Lohk', 'Xata'), ('B', 'II', 'Jahu', 'Vome'),
                 ('C', 'III', 'Ris', 'Fass'), ('D', 'IV', 'Netra', 'Khra')]
        grades = [('Bronze', 'Intact', 2, 11, 25.33), ('Silver', 'Exceptional', 4, 13, 23.33),
                  ('Gold', 'Flawless', 6, 17, 20), ('Platinum', 'Radiant', 10, 20, 16.67)]
        for letter, code, first, second in codes:
            for suffix, state, rare, mod, other in grades:
                ref = PREFIX + letter + suffix
                with self.subTest(ref=ref):
                    found = identity('Requiem Eterna Relic', ref)
                    self.assertEqual(found, {'tier': 'Requiem', 'code': code, 'state': state})
                    self.assertEqual(identity(f'Requiem {code} {state}'), found)
                    item = Item('r', 'MiscItems', ref, 1)
                    self.assertEqual(identity(item_name(item)), found)
                    data = get_relic_contents('', ref, opener=Mock(side_effect=AssertionError('network')))
                    self.assertIn('Палладино', data['source'])
                    self.assertEqual([r['name'] for r in data['rewards']], [
                        'Exilus Weapon Adapter Blueprint', first, second, '1200X Kuva',
                        'Ayatan Amber Star', 'Riven Sliver'])
                    self.assertEqual([r['chance'] for r in data['rewards']], [rare, mod, mod, other, other, other])

    def test_inventory_recognizes_exact_ref_without_metadata_in_both_languages(self):
        item = Item('r', 'MiscItems', PREFIX + 'OmniA', 3)
        for query in ('Этерна', 'Requiem Eterna'):
            page = query_inventory([item], {'category': 'relics', 'keyword': query},
                                   lambda row: inventory_names(row, None))
            self.assertEqual(page['total'], 1)
            self.assertEqual(page['items'][0]['name'], 'Реликвия Реквием Этерна')
            self.assertEqual(page['items'][0]['name_en'], 'Requiem Eterna Relic')
        self.assertEqual((item.slug, item.tradable, item.quantity), ('', None, 3))

    def test_eterna_never_uses_an_intact_table_or_refinement(self):
        with patch('relic_contents.urlopen', side_effect=AssertionError('network')), \
                patch('relic_contents.Path.read_text', side_effect=AssertionError('cache')):
            data = get_relic_contents('Requiem IV Radiant', PREFIX + 'OmniA')
        self.assertEqual(data['available_states'], ['Unrefinable'])
        self.assertEqual(data['state'], 'Unrefinable')
        self.assertEqual(data['name_ru'], 'Реквием Этерна')
        self.assertEqual([r['chance'] for r in data['rewards']], [12.5] * 8)
        self.assertEqual([r['name_ru'] for r in data['rewards']],
                         ['Лок', 'Ксета', 'Джаху', 'Воум', 'Риз', 'Фэз', 'Нетра', 'Кхра'])
        self.assertFalse(requiem_contents('Eterna', 'Radiant')['rewards'])
        self.assertFalse(get_relic_contents('Реликвия Реквием IV')['rewards'])
        self.assertEqual(identity('Реликвия Реквием Этерна'), identity('Requiem Eterna Relic'))

    def test_rejects_generic_and_unknown_references(self):
        for ending in ('', 'EPlatinum', 'OmniABronze', 'ABronzeMore', 'OmniB'):
            self.assertIsNone(identity('Requiem I Intact', PREFIX + ending))
        for name in ('Requiem A1', 'Requiem V', 'Requiem IIII', 'Реквием IVX', 'Requiem Eternals'):
            self.assertIsNone(identity(name))
        self.assertIsNone(identity('', '/Lotus/Upgrades/Mods/Immortal/ImmortalOneMod'))

    def test_non_requiem_ref_cannot_be_promoted_by_a_stale_label(self):
        for ref in ('/Lotus/Types/Game/Projections/T1VoidProjectionCitrinePrimeABronze',
                    '/Lotus/StoreItems/Types/Game/Projections/T1VoidProjectionCitrinePrimeABronze',
                    '/Lotus/Upgrades/Mods/Immortal/ImmortalOneMod'):
            for label in ('Requiem Eterna Relic', 'Реликвия Реквием IV (Сияющая)'):
                with self.subTest(ref=ref, label=label):
                    self.assertIsNone(identity(label, ref))
        # Recover an independently parseable ordinary ref instead of using the mismatched name.
        self.assertEqual(identity('Requiem Eterna Relic', '/Lotus/Types/Game/Projections/AxiA13Platinum'),
                         {'tier': 'Axi', 'code': 'A13', 'state': 'Radiant'})
        self.assertEqual(identity('Реквием Этерна')['state'], 'Unrefinable')

    def test_only_exact_wfcd_links_may_request_prices(self):
        engine = Engine.__new__(Engine)
        engine._item = lambda key: Item(key, 'MiscItems', PREFIX + 'OmniA', 1)
        engine.catalog = [
            {'slug': 'lohk', 'gameRef': '/Lotus/Upgrades/Mods/Immortal/ImmortalOneMod'},
            {'slug': 'xata', 'gameRef': '/Lotus/Other'},
            {'slug': 'jahu_canticle', 'name': 'Jahu'},
        ]
        engine.relic_prices = Mock()
        engine.relic_prices.snapshot.return_value = {'sell': None}
        with patch('electron_bridge.best_catalog_match', side_effect=AssertionError('fuzzy match')):
            result = engine.relic_contents({'key': 'r'})
        engine.relic_prices.schedule.assert_called_once_with(['lohk'], urgent=True)
        first, *rest = result['rewards']
        self.assertEqual((first['name'], first['slug'], first['market']['sell']), ('Лок', 'lohk', None))
        self.assertEqual(rest[0]['name'], 'Ксета')
        self.assertFalse(any('market' in row or 'slug' in row for row in rest))

    def test_encyclopedia_and_routes_discard_stale_eterna_probabilities(self):
        drop = {'location': 'Requiem Eterna Relic (Intact)', 'chance': 9.5}
        title = 'Реликвия Реквием Этерна'
        self.assertEqual(_locations([drop]), [title])
        item = {'category': 'Mods', 'name_en': 'Lohk', 'id': 'lohk'}
        hint, = farm_sources(item, {'drops': [drop]}, {})
        self.assertEqual((hint['location'], hint['chance'], hint['available']), (title, 12.5, None))
        self.assertFalse(farm_sources(dict(item, name_en='Oull'), {'drops': [drop]}, {}))
        stack = {'id': 'Requiem Eterna', 'state': 'Unrefinable', 'quantity': 1}
        snapshot = {'inventory': [stack], 'tables': [dict(stack, rewards=[{'id': 'lohk', 'chance': 12.5}])]}
        fissure = {'node': 'Крепость Кувы', 'tier': 'Requiem', 'expiry': 200}
        route, = relic_sources([item], snapshot, [fissure, dict(fissure, tier='Omnia')], now=100)['lohk']
        self.assertEqual((route['relic'], route['chance'], route['available']), (title, 12.5, True))
        self.assertIn('42', route['source'])
