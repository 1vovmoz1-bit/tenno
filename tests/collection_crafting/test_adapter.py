import json
import unittest
from copy import deepcopy

from core import snapshot_from_root
from features.collection_crafting.adapter import collection_items
from item_database import compact


UNKNOWN = {'status': 'unknown', 'source': None}


class CollectionItemsTest(unittest.TestCase):
    def test_localized_names_and_aliases_survive_projection_and_recipe_edges(self):
        names = {'name_ru': 'Чертёж Формы', 'name_en': 'Forma Blueprint',
                 'search_alias': 'Форма', 'search_aliases': ['Чертеж', 'BP'], 'aliases': ['Forma BP']}
        row = {'ref': '/Lotus/Recipe', 'category': 'Recipes', 'name': 'Forma Blueprint', **names,
               'recipe': {'ingredients': [{'id': '/Lotus/Part', 'quantity': 1, **names}]}}
        item, = collection_items([row])
        for record in (item, item['recipe']['ingredients'][0]):
            self.assertEqual({key: record[key] for key in names}, names)
            self.assertIsNot(record['search_aliases'], row['search_aliases'])
        localized_only, = collection_items([{'ref': '/Lotus/Part', 'category': 'Components', **names}])
        self.assertEqual(localized_only['name'], names['name_ru'])

    def test_exact_xp_history_independent_of_equipment_and_quantity(self):
        sold = '/Lotus/Powersuits/Wukong/Wukong'
        held = '/Lotus/Weapons/Braton'
        catalog_ref = '/Lotus/StoreItems/Weapons/Braton'
        rows = compact('Warframes', [{'uniqueName': sold, 'name': 'Wukong'}])
        rows += compact('Primary', [{'uniqueName': catalog_ref, 'name': 'Braton'}])
        snapshot = snapshot_from_root({
            'MiscItems': [],
            'XPInfo': [{'ItemType': sold, 'XP': 900000}],
            'LongGuns': [{'ItemType': held}, {'ItemType': held}],
        })
        before = deepcopy(snapshot)
        mastered, no_xp = collection_items(rows, snapshot)
        self.assertEqual(mastered['mastery'], {'status': 'mastered', 'source': 'XPInfo'})
        self.assertIsNone(mastered['owned'])
        self.assertEqual(no_xp['id'], catalog_ref)
        self.assertEqual(no_xp['mastery'], UNKNOWN)
        self.assertIs(no_xp['owned'], True)
        self.assertIsNone(no_xp['quantity'])
        self.assertEqual(snapshot, before)

    def test_zero_xp_and_rank_40_threshold_for_normalized_exact_id(self):
        ref = '/Lotus/Weapons/KuvaExample'
        row = compact('Primary', [{
            'uniqueName': '/Lotus/StoreItems/Weapons/KuvaExample',
            'name': 'Kuva Example', 'maxLevel': 40,
        }])[0]
        for xp, status in ((0, 'unmastered'), (799999, 'unmastered'), (800000, 'mastered')):
            with self.subTest(xp=xp):
                snapshot = snapshot_from_root({'MiscItems': [], 'XPInfo': [{'ItemType': ref, 'XP': xp}]})
                record, = collection_items([row], snapshot)
                self.assertEqual(record['mastery'], {'status': status, 'source': 'XPInfo'})

    def test_missing_xp_section_and_equal_names_do_not_supply_mastery(self):
        ref = '/Lotus/Weapons/A'
        other = '/Lotus/Weapons/B'
        rows = compact('Melee', [{'uniqueName': key, 'name': 'Blade'} for key in (ref, other)])
        for snapshot in (None, snapshot_from_root({'MiscItems': []}),
                         snapshot_from_root({'MiscItems': [], 'XPInfo': []})):
            self.assertEqual([it['mastery'] for it in collection_items(rows, snapshot)], [UNKNOWN, UNKNOWN])
        snapshot = snapshot_from_root({'MiscItems': [], 'XPInfo': [{'ItemType': ref, 'XP': 450000}]})
        first, second = collection_items(rows, snapshot)
        self.assertEqual(first['mastery']['status'], 'mastered')
        self.assertEqual(second['mastery'], UNKNOWN)

    def test_old_catalog_and_trade_stock_do_not_supply_exact_amounts(self):
        ref = '/Lotus/Types/Items/MiscItems/OrokinCell'
        row = {'ref': ref, 'name': 'Orokin Cell', 'category': 'Resources',
               'xp': 900000, 'mastered': True, 'owned': False, 'quantity': 31}
        snapshot = snapshot_from_root({
            'MiscItems': [{'ItemType': ref, 'ItemCount': 7}],
            'XPInfo': [{'ItemType': ref, 'XP': 900000}],
        })
        record, = collection_items([row], snapshot, quantities={ref.lower(): 5, row['name']: 9})
        self.assertEqual(record, {'id': ref, 'name': 'Orokin Cell', 'category': 'Resources',
                                  'kind': 'component', 'quantity': None, 'owned': None,
                                  'mastery': UNKNOWN, 'recipe': None})
        for value, count, owned in ((0, 0, False), (7, 7, True), (False, None, None),
                                    (-1, None, None), (2.5, None, None), (2**53, None, None)):
            with self.subTest(value=value):
                result, = collection_items([row], snapshot, quantities={ref: value})
                self.assertEqual(result['quantity'], count)
                self.assertIs(result['owned'], owned)

    def test_explicit_recipe_projects_only_supported_fields_without_mutation(self):
        item = {'ref': 'bp:a', 'name': 'Чертёж', 'category': 'Recipes', 'kind': 'blueprint',
                'recipe': {'ingredients': [{'id': 'part:b', 'quantity': 2, 'extra': 'private'}],
                           'seconds': 0, 'metadata': 'private'}}
        part = {'ref': 'part:b', 'name': 'Деталь', 'category': 'Components', 'kind': 'component'}
        rows = [item, part]
        before = deepcopy(rows)
        result = collection_items(iter(rows), quantities={'part:b': 11})
        self.assertEqual(result[0]['recipe'], {
            'ingredients': [{'id': 'part:b', 'quantity': 2}], 'output': 1,
            'seconds': 0, 'credits': None,
        })
        self.assertEqual([it['kind'] for it in result], ['blueprint', 'component'])
        self.assertEqual(json.loads(json.dumps(result, allow_nan=False)), result)
        result[0]['recipe']['ingredients'][0]['quantity'] = 999
        self.assertEqual(rows, before)

    def test_unknown_recipe_distinct_from_explicit_empty_ingredients(self):
        row = {'ref': 'a', 'name': 'A', 'category': 'Other'}
        for recipe in ({}, {'ingredients': None}, {'ingredients': [{'id': 'bad'}]},
                       {'ingredients': [{'id': 'b', 'quantity': 1}, {'id': 'c', 'quantity': False}]},
                       {'ingredients': [], 'output': 0}):
            with self.subTest(recipe=recipe):
                self.assertIsNone(collection_items([{**row, 'recipe': recipe}])[0]['recipe'])
        clean, = collection_items([{**row, 'recipe': {'ingredients': [], 'output': 3,
                                                       'credits': 0, 'seconds': -1}}])
        self.assertEqual(clean['recipe'], {'ingredients': [], 'output': 3, 'credits': 0, 'seconds': None})

    def test_kind_is_not_inferred_from_the_localized_name(self):
        rows = [{'ref': category, 'name': 'Одинаковое имя', 'category': category}
                for category in ('Warframes', 'Recipes', 'Gems', 'Components')]
        rows.append(dict(rows[0], kind='not-supported'))
        self.assertEqual([it['kind'] for it in collection_items(rows)],
                         ['item', 'blueprint', 'component', 'component'])

    def test_missing_catalog_identity_is_never_reconstructed_from_a_name(self):
        rows = [None, {}, {'name': 'Kuva', 'category': 'Resources'}, {'ref': '', 'name': 'Kuva', 'category': 'Resources'}]
        self.assertEqual(collection_items(rows), [])


if __name__ == '__main__':
    unittest.main()
