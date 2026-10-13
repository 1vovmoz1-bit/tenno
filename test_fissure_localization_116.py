"""Offline regression: readable nodes and missions, no changes to expiry."""
import io
import json
import unittest
from unittest import mock

from world_events import _node, _mission_name, _validated_node_catalog, normalize, _official_to_wfcd


class FissureLocalizationTests(unittest.TestCase):
    def test_real_nodes_visible_in_user_screenshot(self):
        pairs = {
            'SolNode717': 'Persto (Деймос)',
            'SolNode742': 'Nabuk (Крепость Кувы)',
            'SolNode232': 'Tuvul Commons (Зариман)',
            'SolNode230': 'Everview Arc (Зариман)',
            'SolNode748': 'Garus (Крепость Кувы)',
            'SolNode81': 'Palus (Плутон)',
            'SolNode36': 'Martialis (Марс)',
            'SolNode57': 'Sao (Нептун)',
            'SolNode744': 'Taveuni (Крепость Кувы)',
        }
        # The nodes currently displayed MUST work without another HTTP call.
        with mock.patch('world_events._catalog_nodes', side_effect=AssertionError('unexpected HTTP')):
            for node, expected in pairs.items():
                with self.subTest(node=node):
                    self.assertEqual(_node(node), expected)

    def test_mission_types_are_not_raw_identifiers(self):
        self.assertEqual(_mission_name('MT_VOID_CASCADE'), 'Каскад Бездны')
        self.assertEqual(_mission_name('MT_CORRUPTION'), 'Поток Бездны')
        self.assertEqual(_mission_name('MT_DEFENSE'), 'Оборона')
        self.assertEqual(_mission_name('Survival'), 'Выживание')

    def test_official_raw_source_is_localized_through_normalize(self):
        sample = {
            'fissures': [
                {'id': 'id1', 'tier': 'Omnia', 'node': 'SolNode232',
                 'missionType': 'MT_VOID_CASCADE', 'expiry': 1860000000},
                {'id': 'id2', 'tier': 'Requiem', 'node': 'SolNode742',
                 'missionType': 'MT_CORRUPTION', 'expiry': 1860000100},
            ]
        }
        cycles, fissures = normalize(sample)
        self.assertEqual(cycles, [])
        self.assertEqual(fissures[0].node, 'Tuvul Commons (Зариман)')
        self.assertEqual(fissures[0].mission, 'Каскад Бездны')
        self.assertEqual(fissures[1].node, 'Nabuk (Крепость Кувы)')
        self.assertEqual(fissures[1].mission, 'Поток Бездны')
        self.assertEqual(fissures[0].expiry, 1860000000)

    def test_unknown_id_uses_cached_valid_catalog_or_clear_message(self):
        with mock.patch('world_events._catalog_nodes', return_value={
            'SolNode12345': 'Пример (Земля)'}):
            self.assertEqual(_node('SolNode12345'), 'Пример (Земля)')
            self.assertEqual(_node('SolNode99999'), 'Локация не определена')

    def test_catalog_disallows_non_node_fields_and_unsafe_data(self):
        catalog = _validated_node_catalog({
            'SolNode765': {'value': 'Test (Марс)'},
            'SolNode777': {'value': 'bad\nvalue'},
            'arbitrary': {'value': 'x'},
            'SolNode778': {'value': 'SolNode778'},
            'SolNode779': {'value': 55},
        })
        self.assertEqual(catalog, {'SolNode765': 'Test (Марс)'})

if __name__ == '__main__':
    unittest.main()
