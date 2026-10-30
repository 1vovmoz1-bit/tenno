"""FHD/QHD four-slot OCR and reward overlay lifecycle regressions."""
import queue
import unittest
from types import SimpleNamespace
from PIL import Image
from relic_scanner import (
    RewardMatch, reward_caption_band, reward_slot_bounds,
    recognize_reward_slots,
)
from relic_auto import RelicAutoMonitor


class FourSlotOCRTests(unittest.TestCase):
    @staticmethod
    def screenshot(w, h):
        image = Image.new('RGB', (w, h), (16, 25, 33))
        title_y = round(h * .36)
        player_y = round(h * .45)
        xboxes = reward_slot_bounds((w, h), 0, h)
        for index, (left, _, right, _) in enumerate(xboxes):
            # Warframe-like warm title strokes in four independently aligned slots.
            for y in range(title_y, title_y + 16):
                for x in range(left + 35, left + 82):
                    image.putpixel((x, y), (192, 154, 91))
            # A similarly gold player label must never fall into an OCR crop.
            for y in range(player_y, player_y + 18):
                for x in range(left + 35, left + 85):
                    image.putpixel((x, y), (192, 154, 91))
            # Artwork highlight in only one reward must not shift the band.
            if index == 1:
                for y in range(round(h * .30), round(h * .32)):
                    for x in range(left + 35, left + 80):
                        image.putpixel((x, y), (192, 154, 91))
        return image, title_y, player_y

    def test_fhd_and_qhd_crop_only_gold_titles(self):
        for size in ((1920, 1080), (2560, 1440)):
            with self.subTest(size=size):
                frame, title_y, player_y = self.screenshot(*size)
                band = reward_caption_band(frame)
                self.assertIsNotNone(band)
                self.assertLessEqual(band[0], title_y)
                self.assertGreaterEqual(band[1], title_y + 12)
                self.assertLess(band[1], player_y)
                boxes = reward_slot_bounds(frame.size, *band)
                self.assertEqual(len(boxes), 4)
                self.assertTrue(all(a[2] < b[0] for a, b in zip(boxes, boxes[1:])))
                widths = []
                def reader(crop):
                    widths.append(crop.size)
                    return 'Чертёж Форма'
                found = recognize_reward_slots(frame, [], slot_reader=reader)
                self.assertEqual(len(found), 4)
                self.assertTrue(all(not m.raw and not m.slug for m in found))
                self.assertEqual(len(widths), 4)

    def test_low_contrast_uses_a_caption_only_fallback_in_fhd_qhd(self):
        for size in ((1920, 1080), (2560, 1440)):
            with self.subTest(size=size):
                blank = Image.new('RGB', size, (16, 25, 33))
                self.assertIsNone(reward_caption_band(blank))
                heights = []
                def reader(crop):
                    heights.append(crop.height)
                    return 'Чертёж Форма'
                items = recognize_reward_slots(blank, [], slot_reader=reader)
                self.assertEqual(len(items), 4)
                self.assertEqual(len(heights), 4)
                self.assertTrue(all(height < size[1] * .09 for height in heights))
                self.assertTrue(all(not item.raw and not item.slug for item in items))

    def test_no_player_nickname_even_if_ocr_returns_it(self):
        frame, *_ = self.screenshot(1920, 1080)
        found = recognize_reward_slots(frame, [], slot_reader=lambda _: 'Newicrem')
        self.assertTrue(all(not row.slug and not row.raw for row in found))
        self.assertEqual(len(found), 4)


class OverlayExitTests(unittest.TestCase):
    def monitor(self, clock, scene, timer, focused=lambda: True):
        return RelicAutoMonitor(
            queue.Queue(), now=lambda: clock[0], capture=lambda: object(),
            foreground=focused, catalog_getter=lambda: [{'slug': 'mod_a'}],
            roi_getter=lambda: (.205, .40, .855, .48),
            recognize=lambda *_: [SimpleNamespace(slug='mod_a'),
                                  SimpleNamespace(slug='mod_b')],
            scene_guard=lambda _: scene[0], screen_guard=lambda _: timer[0])

    def test_return_to_relic_choice_closes_immediately(self):
        clock, scene, timer = [100.], [False], [True]
        monitor = self.monitor(clock, scene, timer)
        from unittest.mock import patch
        with patch('relic_scanner.locate_tesseract', return_value='mock'):
            self.assertTrue(monitor._scan('log'))
        self.assertEqual(monitor.events.get_nowait()[0], 'relic_auto_detected')
        clock[0] += 1.
        scene[0] = True
        monitor._watch_reward_exit()
        self.assertEqual(monitor.events.get_nowait()[0], 'relic_auto_closed')
        self.assertFalse(monitor._reward_active)
        monitor._watch_reward_exit()
        self.assertTrue(monitor.events.empty())

    def test_timer_disappears_twice_after_being_visible(self):
        clock, scene, timer = [100.], [False], [True]
        monitor = self.monitor(clock, scene, timer)
        monitor._mark_reward()
        for visible in (True, False, False):
            clock[0] += 1
            timer[0] = visible
            monitor._watch_reward_exit()
        self.assertEqual(monitor.events.get_nowait()[0], 'relic_auto_closed')

    def test_fast_reward_title_disappearance_closes_without_ocr(self):
        clock, scene, timer = [100.], [False], [False]
        monitor = self.monitor(clock, scene, timer)
        monitor.capture = lambda: Image.new('RGB', (1920, 1080), (16, 25, 33))
        monitor.scene_guard = lambda _: self.fail('Slow scene OCR must be skipped')
        monitor.screen_guard = lambda _: self.fail('Slow timer OCR must be skipped')
        monitor._mark_reward()
        monitor._caption_seen = True
        for _ in range(2):
            clock[0] += 1.
            monitor._watch_reward_exit()
        self.assertEqual(monitor.events.get_nowait()[0], 'relic_auto_closed')
        self.assertFalse(monitor._reward_active)

    def test_initial_failed_timer_ocr_does_not_close_early(self):
        clock, scene, timer = [100.], [False], [False]
        monitor = self.monitor(clock, scene, timer)
        monitor._mark_reward()
        clock[0] += 1
        monitor._watch_reward_exit()
        self.assertTrue(monitor._reward_active)
        clock[0] += 12
        monitor._watch_reward_exit()
        self.assertEqual(monitor.events.get_nowait()[0], 'relic_auto_closed')


if __name__ == '__main__':
    unittest.main()
