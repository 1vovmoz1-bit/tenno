"""Regression tests: mod inventory items must not trigger relic overlay."""
import queue
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from relic_auto import RelicAutoMonitor, should_display, reward_timer_visible


class ScreenGuardTests(unittest.TestCase):
    def _monitor(self, screen_guard):
        return RelicAutoMonitor(
            queue.Queue(),
            catalog_getter=lambda: [{'slug': 'example'}],
            roi_getter=lambda: (.2, .4, .85, .48),
            capture=lambda: object(),
            recognize=lambda *_: [SimpleNamespace(slug='arcane_a'),
                                  SimpleNamespace(slug='arcane_b')],
            screen_guard=screen_guard,
            foreground=lambda: True, now=lambda: 100.)

    def test_inventory_matches_are_not_sufficient(self):
        # The reported false alarm matched two arcane mods in the inventory.
        guard_calls = []
        monitor = self._monitor(lambda frame: guard_calls.append(frame) or False)
        with patch('relic_scanner.locate_tesseract', return_value='mock'):
            self.assertFalse(monitor._scan('screen'))
        self.assertEqual(len(guard_calls), 1)
        self.assertTrue(monitor.events.empty())
        self.assertEqual(monitor._last_success, float('-inf'))

    def test_verified_reward_timer_allows_screen_fallback(self):
        monitor = self._monitor(lambda _: True)
        with patch('relic_scanner.locate_tesseract', return_value='mock'):
            self.assertTrue(monitor._scan('screen'))
        name, data = monitor.events.get_nowait()
        self.assertEqual(name, 'relic_auto_detected')
        self.assertEqual(data[2], 'screen')

    def test_log_signal_does_not_require_timer_confirmation(self):
        monitor = self._monitor(lambda _: self.fail('Log events must bypass timer OCR'))
        with patch('relic_scanner.locate_tesseract', return_value='mock'):
            self.assertTrue(monitor._scan('log'))
        self.assertEqual(monitor.events.get_nowait()[0], 'relic_auto_detected')

    def test_duplicate_reward_names_still_use_log(self):
        matches = [SimpleNamespace(slug='same')] * 4
        self.assertFalse(should_display(matches, source='screen'))
        self.assertTrue(should_display(matches, source='log'))

    def test_reward_countdown_is_centered_and_large(self):
        from PIL import Image
        frame = Image.new('RGB', (1533, 879))
        # Tesseract coordinates are relative to the 2x-upscaled timer crop.
        good = {'text':['12'], 'conf':['89'], 'left':[260],
                'width':[54], 'height':[86]}
        with patch('relic_scanner.locate_tesseract', return_value='mock'), \
             patch('pytesseract.image_to_data', return_value=good):
            self.assertTrue(reward_timer_visible(frame))
        fake_level = {**good, 'height':[18]}
        with patch('relic_scanner.locate_tesseract', return_value='mock'), \
             patch('pytesseract.image_to_data', return_value=fake_level):
            self.assertFalse(reward_timer_visible(frame))

    def test_small_frame_cannot_generate_ghost_timer(self):
        from PIL import Image
        with patch('pytesseract.image_to_data', side_effect=AssertionError('No valid timer ROI')):
            self.assertFalse(reward_timer_visible(Image.new('RGB', (1587, 812))))

    def test_unresolved_screen_does_not_run_second_ocr(self):
        monitor = self._monitor(lambda _: self.fail('OCR guard should run only for catalog matches'))
        monitor.recognize = lambda *_: [SimpleNamespace(slug='')] * 4
        with patch('relic_scanner.locate_tesseract', return_value='mock'):
            self.assertFalse(monitor._scan('screen'))
        self.assertTrue(monitor.events.empty())


if __name__ == '__main__':
    unittest.main()
