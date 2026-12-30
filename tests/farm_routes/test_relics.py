"""Offline routes against existing WFCD and planner formats. All quantities are fixtures."""
import json
import tempfile
import threading
import unittest
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import relic_contents
from features.collection_crafting.adapter import collection_items
from features.collection_crafting.projection import _catalog
from features.farm_routes.relics import relic_sources
from relic_planner_v2.bridge import relic_snapshot
from world_events import normalize


def fissure(tier='Lith', **kwargs):
    return {'node': 'Hellas (Марс)', 'tier': tier, 'mission': 'Захват', 'expiry': 200, **kwargs}


def snapshot(name='Lith C3', quantity=1, chance=2):
    return {
        'inventory': [{'id': name, 'state': 'Intact', 'quantity': quantity}],
        'tables': [{'id': name, 'state': 'Intact', 'rewards': [{'id': 'part', 'chance': chance}]}],
    }


class RelicSourcesTests(unittest.TestCase):
    def test_planner_cache_and_collection_parts_without_network_or_mutation(self):
        def equipment(name, part):
            return {'ref': '/Lotus/' + name, 'category': 'Secondary', 'name': name,
                    'recipe': {'ingredients': [{'name': part, 'id': '/Lotus/' + part, 'quantity': 1}]}}

        with patch('urllib.request.urlopen', side_effect=AssertionError('network')), \
                patch.object(relic_contents, 'urlopen', side_effect=AssertionError('network')), \
                patch('features.collection_crafting.projection.cached_ingredient_art', return_value={}), \
                patch('mod_localization.load_mod_russian', return_value={}), \
                tempfile.TemporaryDirectory() as folder, patch.object(relic_contents, 'CACHE_DIR', Path(folder)):
            catalog = _catalog([equipment('Lex Prime', 'Barrel'), equipment('Ash Prime Systems', 'Blueprint')],
                               {}, cache_only=True)
            items = collection_items(catalog.values())
            drops = {'tier': 'Lith', 'relicName': 'C3', 'rewards': {
                state: [{'itemName': 'Lex Prime Barrel', 'chance': first},
                        {'itemName': 'Ash Prime Systems Blueprint', 'chance': second}]
                for state, first, second in [('Intact', 25.33, 2), ('Radiant', 16.67, 10)]}}
            (Path(folder) / 'Lith_C3.json').write_text(json.dumps(drops), encoding='utf-8')
            engine = SimpleNamespace(lock=threading.RLock(), snapshot=None, items=[
                {'category': 'relics', 'game_name': 'Lith C3 Relic (Intact)', 'quantity': 3}],
                catalog=[{'id': 'lex', 'slug': 'lex_prime_barrel',
                          'i18n': {'en': {'name': 'Lex Prime Barrel'}, 'ru': {'name': 'Лекс Прайм: Ствол'}}}])
            relics = relic_snapshot(engine)
            _, events = normalize({'fissures': [
                {'node': 'Hellas (Mars)', 'tier': 'Lith', 'missionType': 'Capture', 'isHard': True, 'expiry': 200}]})
            before = deepcopy((items, relics, events))
            routes = relic_sources(items, relics, events, now=100)
        self.assertEqual((items, relics, events), before)
        self.assertEqual(set(routes), {'/Lotus/Barrel', '/Lotus/Blueprint'})
        self.assertEqual([r['chance'] for r in routes['/Lotus/Barrel']], [25.33, 16.67])
        intact, radiant = routes['/Lotus/Blueprint']
        self.assertEqual((intact['chance'], radiant['chance']), (2, 10))
        self.assertTrue(intact['available'])
        self.assertIn('Лит C3 · Нетронутая · в запасе 3', intact['detail'])
        self.assertFalse(radiant['available'])
        self.assertIn('Сияющая · в запасе 0', radiant['detail'])
        self.assertEqual(intact['location'], 'Hellas (Марс)')
        self.assertIn('Захват', intact['mode'])
        self.assertIn('Стальной путь', intact['conditions'])
        self.assertTrue(all(not row['mission'] for rows in routes.values() for row in rows))
        self.assertEqual(routes, relic_sources(items, relics, [asdict(events[0])], now=100))
        json.dumps(routes, allow_nan=False)

    def test_matching_era_or_omnia_but_never_omnia_for_requiem(self):
        events = [fissure('Мезо'), fissure('Лит'), fissure('Omnia'), fissure('Реквием')]
        for name, modes in [('Lith C3', ['Лит', 'Омния']), ('Meso A2', ['Мезо', 'Омния']),
                            ('Neo A2', ['Омния']), ('Axi A2', ['Омния']), ('Requiem I', ['Реквием'])]:
            with self.subTest(name=name):
                rows = relic_sources([{'id': 'part'}], snapshot(name), events, now=100)['part']
                self.assertEqual([row['mode'] for row in rows], [f'Разрыв {m} · Захват' for m in modes])
                self.assertTrue(all(row['expires'] == 200 and row['available'] for row in rows))

    def test_fractional_server_deadline_is_preserved_until_exact_expiry(self):
        events = [fissure(expiry=100.75)]
        active, = relic_sources([{'id': 'part'}], snapshot(), events, now=100.5)['part']
        self.assertEqual(active['expires'], 100.75)
        self.assertTrue(active['available'])
        unknown, = relic_sources([{'id': 'part'}], snapshot(), events, now=100.75)['part']
        self.assertIsNone(unknown['expires'])
        self.assertIsNone(unknown['available'])

    def test_missing_expired_and_unusable_fissures_never_look_active(self):
        invalid = [fissure(expiry=t) for t in (None, 99, 100, '200', True, float('nan'), float('inf'))]
        invalid += [fissure('Neo'), fissure(node=''), fissure(kind='cycle'), fissure(expired=True)]
        for events in (None, [], invalid):
            row, = relic_sources([{'id': 'part'}], snapshot(), events, now=100)['part']
            self.assertIsNone(row['expires'])
            self.assertIsNone(row['available'])
            self.assertIn('Разрыв Лит', row['location'])
            self.assertTrue(row['conditions'])

    def test_unknown_grade_quantity_and_chance_are_not_zero(self):
        for invalid in (None, True, -1, 101, float('nan'), '2'):
            data = snapshot(quantity=None, chance=invalid)
            for inventory in (None, data['inventory'], [{'id': 'Lith C3', 'quantity': 4, 'state': None}]):
                data['inventory'] = inventory
                row, = relic_sources([{'id': 'part'}], data, [fissure()], now=100)['part']
                self.assertIsNone(row['chance'])
                self.assertIsNone(row['available'])
                self.assertIn('запас неизвестен', row['detail'])
        row, = relic_sources([{'id': 'part'}], snapshot(chance=0), [fissure()], now=100)['part']
        self.assertEqual(row['chance'], 0)
        self.assertFalse(row['available'])

    def test_only_exact_unambiguous_names_and_aliases(self):
        data = snapshot()
        data['tables'][0]['rewards'] = [{'id': 'slug', 'aliases': ['Лекс Прайм: Ствол'], 'chance': 4}]
        part = {'id': '/Lotus/Part', 'name_ru': 'Лекс Прайм · ствол'}
        other = {'id': '/Lotus/Other', 'name': 'Лекс Прайм · ствол чертёж'}
        self.assertEqual(set(relic_sources([part, other], data, [])), {part['id']})
        self.assertEqual(relic_sources([other], data, []), {})
        other['aliases'] = [part['name_ru']]
        self.assertEqual(relic_sources([part, other], data, []), {})
        self.assertEqual(relic_sources([part], {}, []), {})
