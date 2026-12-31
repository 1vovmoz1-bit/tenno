"""Contract checks with offline fixtures, not a local user's inventory."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import RLock
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from features.farm_routes import farm_snapshot, project_routes
from inventory_prices import InventoryPriceCache, PRICE_TTL
from item_database import compact
from world_events import normalize


def item(name='Lex Prime Barrel', category='Components', **overrides):
    return {'id': '/Lotus/Part', 'name_en': name, 'category': category, **overrides}


def project(entry, **kwargs):
    data = project_routes({'items': [entry]}, now=5000, **kwargs)
    return data['items'][0]


class Routes(unittest.TestCase):
    def test_compact_database_loses_chance_but_keeps_mode_rotation_and_identity(self):
        rows = compact('Components', [{
            'uniqueName': '/Lotus/StoreItems/Part', 'name': 'Barrel',
            'drops': [{'location': 'Venus/Test (Survival), Rotation B', 'chance': 50},
                      {'location': 'Lith C3 Relic (Radiant)'}]}])
        before = deepcopy(rows)
        result = project(item(name_ru='Ствол Лекса Прайм', aliases=['Ствол ЛП'],
                              image='../escape.png', quantity=0), rows=rows)
        self.assertEqual(rows, before)
        self.assertEqual((result['owned'], result['image']), (0, ''))
        self.assertIn('Ствол ЛП', result['aliases'])
        route, hint = result['sources']
        self.assertEqual((hint['kind'], hint['location'], hint['chance']), ('relic', 'Реликвия Лит C3', None))
        self.assertTrue(hint['hint'])
        self.assertEqual((route['location'], route['mode'], route['rotation'], route['chance']),
                         ('Венера · Test', 'Выживание', 'B', None))
        self.assertTrue(route['mission'])

    def test_raw_percent_units_unrelated_drops_invalid_probability_and_ambiguous_hints(self):
        drops = [{'type': 'Lex Prime Barrel', 'location': 'Venus/Test (Defense)', 'chance': .5},
                 {'type': 'Lex Prime Barrel Blueprint', 'location': 'Other', 'chance': 90},
                 {'location': 'Other', 'chance': True}, {'location': 'Third', 'chance': 101}]
        row = dict(ref='/Lotus/Part', drops=drops, acquisition='Награда за другую деталь')
        self.assertEqual([s['chance'] for s in project(item(), rows=[row])['sources']], [.5, None, None])
        self.assertEqual(project(item(id='/Lotus/Other'), rows=[row])['sources'], [])

    def test_guide_uses_cetus_not_earth_and_never_uses_trophy_odds(self):
        events, _ = normalize({'earthCycle': {'isDay': True, 'expiry': 6500},
                               'cetusCycle': {'isDay': False, 'expiry': 6100}})
        row = {'ref': '/Lotus/Part', 'drops': [{'location': 'Vendor', 'chance': 100}]}
        result = project(item('Norg', 'Fish', quantity=True), world={'cycles': events}, rows=[row])
        source, = result['sources']
        self.assertIsNone(result['owned'])
        self.assertIsNone(source['chance'])
        self.assertEqual(source['cycle'], {'state': 'Ночь', 'expires': 6100})
        self.assertIn('Наживка', source['detail'])
        self.assertNotIn('Norg Bait', source['detail'])
        self.assertTrue(source['url'].endswith('/Fishing'))

    def test_amniophysi_has_positive_trade_evidence_but_no_relic_or_invented_price(self):
        row = dict(ref='/Lotus/Part', tradable=True, drops=[{'location':'Lith C3 Relic (Radiant)'}])
        relics = {'tables': [{'id':'Lith C3', 'state':'Radiant',
                              'rewards':[{'id':'/Lotus/Part','name_en':'Amniophysi','chance':5}]}]}
        result = project(item('Amniophysi','Fish'), rows=[row], relics=relics)
        self.assertIs(result['tradable'], True)
        self.assertIsNone(result['price'])
        source, = result['sources']
        self.assertEqual((source['kind'], source['phase'], source['chance']), ('farm','',None))
        self.assertIn('Пещеры',source['detail'])
        self.assertIn('Фэсс и Вом',source['conditions'])
        self.assertNotIn('tradable', project(item('Amniophysi','Fish')))

    def test_price_from_verified_seller_only_not_bids_batches_or_sets(self):
        with TemporaryDirectory() as folder:
            cache = InventoryPriceCache(Path(folder) / 'unused', now=lambda: 5000)
            catalog = [{'slug': 'lex_prime_barrel', 'id': 'part',
                        'i18n': {'en': {'name': 'Lex Prime Barrel'}}}]
            row = {'timestamp': 4999, 'buy': 2, 'sell': 5}
            cache.entries['verified:lex_prime_barrel|r:-|c:-'] = row
            def price(**changes):
                row.update(changes)
                return project(item(), catalog=catalog, cache=cache)['price']
            self.assertEqual(price()['unit'], 5)
            self.assertTrue(price(timestamp=5000 - PRICE_TTL)['stale'])
            self.assertIsNone(price(timestamp=4999, sell_per_trade=2))
            self.assertIsNone(price(sell_per_trade=1, scope='offline'))
            self.assertIsNone(price(scope='online', sell=float('nan')))
            self.assertIsNone(price(sell=5, timestamp=5050))
            catalog[0]['i18n']['en']['name'] += ' Set'
            self.assertIsNone(price(timestamp=4999))

    def test_relic_blueprint_does_not_inherit_component_quantity_or_price(self):
        label = 'Wukong Prime Chassis Blueprint'
        relics = {'tables': [{'id': 'Lith C3', 'state': 'Intact',
                              'rewards': [{'id': 'bp', 'name_en': label, 'chance': 2}]}],
                  'prices': {'bp': {'platinum': 3, 'checked': 4900, 'stale': False}}, 'price_ttl': 300}
        catalog = [{'id': 'abc', 'slug': 'bp', 'i18n': {'en': {'name': label}}}]
        result = project_routes({'items': [item('Wukong Prime Chassis', quantity=3)]},
                                relics=relics, catalog=catalog, now=5000)
        part, bp = result['items'][0], result['items'][-1]
        self.assertIsNone(part['price'])
        self.assertEqual((part['owned'], part['sources']), (3, []))
        self.assertEqual((bp['owned'], bp['category'], bp['price']['unit']), (None, 'Recipes', 3))
        self.assertEqual(bp['sources'][0]['chance'], 2)

    def test_offline_entry_point_without_snapshot_or_market_requests(self):
        engine = SimpleNamespace(lock=RLock(), items=[], catalog=[], snapshot=None, metadata={}, price_cache=None)
        with patch('item_database._read_category', side_effect=FileNotFoundError), \
                patch('item_database.urlopen', side_effect=AssertionError('network')), \
                patch('features.farm_routes._cached_category', return_value=None):
            data = farm_snapshot(engine)
        self.assertTrue(data['warnings'])
        azurite, = [v for v in data['items'] if v['name_en'] == 'Azurite']
        self.assertEqual((azurite['owned'], azurite['name_ru']), (None, 'Азурит'))
        self.assertIn('Синие жилы', azurite['sources'][0]['detail'])
