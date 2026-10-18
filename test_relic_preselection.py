"""Pre-selection relic UI must not open the reward overlay."""
import queue
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from PIL import Image

from relic_auto import (RelicAutoMonitor, RewardLogTail, relic_selection_menu_visible)


class RelicPreselectionTests(unittest.TestCase):
    def monitor(self, scene_guard):
        return RelicAutoMonitor(
            queue.Queue(),
            catalog_getter=lambda: [{'slug': 'dummy'}],
            roi_getter=lambda: (.205, .40, .855, .48),
            capture=lambda: object(),
            recognize=lambda *_: [SimpleNamespace(slug='a'), SimpleNamespace(slug='b')],
            foreground=lambda: True,
            scene_guard=scene_guard,
            screen_guard=lambda _: True,
            now=lambda: 100.0,
        )

    def test_preselection_menu_blocks_log_and_visual_matches(self):
        watcher = self.monitor(lambda _: True)
        with patch('relic_scanner.locate_tesseract', return_value='mock'):
            self.assertFalse(watcher._scan('log', allow_empty=True))
            self.assertTrue(watcher._selection_menu_visible)
            self.assertFalse(watcher._scan('screen'))
            self.assertTrue(watcher._selection_menu_visible)
        self.assertTrue(watcher.events.empty())

    def test_genuine_reward_screen_still_auto_displays(self):
        watcher = self.monitor(lambda _: False)
        with patch('relic_scanner.locate_tesseract', return_value='mock'):
            self.assertTrue(watcher._scan('log'))
            self.assertEqual(watcher.events.get_nowait()[0], 'relic_auto_detected')
            watcher._last_signature = None
            watcher._last_success = float('-inf')
            self.assertTrue(watcher._scan('screen'))
            self.assertEqual(watcher.events.get_nowait()[0], 'relic_auto_detected')

    def test_selection_prevents_unreadable_fallback_event(self):
        watcher = self.monitor(lambda _: True)
        calls = iter([False, True])
        watcher.tail.check = lambda: next(calls, False)
        class Stop:
            n = 0
            def wait(self, _secs):
                self.n += 1
                return self.n >= 3
        watcher._stop = Stop()
        with patch('relic_scanner.locate_tesseract', return_value='mock'):
            watcher._run()
        emitted=[]
        while not watcher.events.empty():
            emitted.append(watcher.events.get_nowait()[0])
        self.assertNotIn('relic_auto_unreadable', emitted)
        self.assertNotIn('relic_auto_detected', emitted)

    def test_pause_does_not_suppress_got_rewards(self):
        tick = [100.0]
        with tempfile.TemporaryDirectory() as temp:
            log = Path(temp) / 'EE.log'
            log.write_bytes(b'header\n')
            tail = RewardLogTail(log, now=lambda: tick[0])
            self.assertFalse(tail.check())  # attach to EOF
            with log.open('ab') as f:
                f.write(b'Pause countdown done\n')
            self.assertTrue(tail.check())
            tick[0] = 101.0
            with log.open('ab') as f:
                f.write(b'Got rewards\n')
            self.assertTrue(tail.check(), 'Got rewards must override early pause debounce')
            tick[0] = 102.0
            with log.open('ab') as f:
                f.write(b'Got rewards\n')
            self.assertFalse(tail.check(), 'duplicate Got rewards remains debounced')

    def test_ocr_header_identifies_preselection_only(self):
        frame = Image.new('RGB', (1828, 948))
        with patch('relic_scanner.locate_tesseract', return_value='mock'):
            for phrase in ('Реликвия Лит А13 [Сияющая] - Возможные Наградь',
                           'Выбор В Процессе...', 'Possible Rewards'):
                with self.subTest(phrase=phrase):
                    with patch('pytesseract.image_to_string', return_value=phrase):
                        self.assertTrue(relic_selection_menu_visible(frame))
            with patch('pytesseract.image_to_string', return_value='Разрыв Бездны / Награды'):
                self.assertFalse(relic_selection_menu_visible(frame))


if __name__ == '__main__':
    unittest.main()
