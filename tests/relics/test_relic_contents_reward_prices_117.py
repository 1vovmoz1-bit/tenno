from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from electron_bridge import Engine


class PriceStub:
    def __init__(self):
        self.calls = []
    def snapshot(self, slug):
        return {'sell': 42, 'buy': 35, 'checked': 123, 'status': 'fresh'}
    def schedule(self, slugs, *, urgent=False):
        self.calls.append((list(slugs), urgent))


class RelicRewardEnrichmentTests(unittest.TestCase):
    def test_relic_contents_adds_ru_name_platinum_and_ducats(self):
        engine = Engine.__new__(Engine)
        engine.catalog = [{
            'slug': 'forma_blueprint',
            'i18n': {'ru': {'name': 'Чертёж Формы'}, 'en': {'name': 'Forma Blueprint'}},
            'ducats': 0, 'search_aliases': ['Чертеж формы из чата'],
        }]
        engine.relic_prices = PriceStub()
        engine._item = lambda _key: SimpleNamespace(
            name='Axi A13 Intact',
            game_name='Axi A13 Intact',
            game_ref='/Lotus/Types/Game/Projections/AxiA13Bronze',
            source='Relics',
            slug='',
            key='relic:key',
        )
        fake = {'state': 'Intact', 'state_ru': 'Нетронутая', 'rewards': [
            {'name': 'Forma Blueprint', 'rarity': 'Необычная', 'chance': 11.0}
        ]}
        with patch('electron_bridge.get_relic_contents', return_value=fake):
            data = engine.relic_contents({'key': 'relic:key'})
        reward = data['rewards'][0]
        self.assertEqual(reward['name'], 'Чертёж Формы')
        self.assertEqual(reward['name_en'], 'Forma Blueprint')
        self.assertEqual(reward['name_ru'], 'Чертёж Формы')
        self.assertIn('Чертеж формы из чата', reward['aliases'])
        self.assertEqual(reward['slug'], 'forma_blueprint')
        self.assertEqual(reward['ducats'], 0)
        self.assertEqual(reward['market']['sell'], 42)
        self.assertEqual(engine.relic_prices.calls, [(['forma_blueprint'], True)])


if __name__ == '__main__':
    unittest.main()
