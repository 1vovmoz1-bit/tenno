import json
from threading import RLock
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from electron_bridge import Engine
from features.farm_routes.transport import _release


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.engine = Engine.__new__(Engine)
        self.engine.lock = RLock()
        self.engine._farm_world = {'cycles': [], 'fissures': []}

    def test_exact_snapshot_across_bounded_frames_and_abandoned_cursor(self):
        data = {'items': [{'name': '🎮Наград' * 180000}], 'warnings': []}
        with patch('features.farm_routes.transport.farm_snapshot', return_value=data) as project:
            first = self.engine.farm_snapshot({})
            self.assertIsNotNone(first['cursor'])
            previous = first['cursor']
            _release(self.engine, previous)
            with self.assertRaises(ValueError):
                self.engine.farm_snapshot({'cursor': previous})
            page = self.engine.farm_snapshot({})
            chunks = []
            while True:
                self.assertLess(len(json.dumps(page, ensure_ascii=True)), 8_000_000)
                chunks.append(page['text'])
                if not page['cursor']:
                    break
                page = self.engine.farm_snapshot({'cursor': page['cursor']})
            self.assertEqual(json.loads(''.join(chunks)), data)
            self.assertIsNone(self.engine._farm_pages)
            self.assertEqual(project.call_count, 2)
            project.assert_called_with(self.engine, world=self.engine._farm_world)

    def test_caller_cannot_inject_supplied_world_or_dates(self):
        with patch('features.farm_routes.transport.farm_snapshot') as project:
            with self.assertRaises(ValueError):
                self.engine.farm_snapshot({'world': {'fissures': []}})
            project.assert_not_called()
