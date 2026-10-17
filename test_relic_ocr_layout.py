"""Regression checks for the Warframe relic reward screen OCR crop."""
import unittest
from types import SimpleNamespace
from relic_scanner import DEFAULT_ROI, crop_reward_slots, recognize_rewards_quick
from relic_auto import should_display


class FakeScreenshot:
    size = (1485, 990)
    def __init__(self):
        self.boxes = []

    def crop(self, box):
        self.boxes.append(box)
        return box


class RelicOcrLayoutTests(unittest.TestCase):
    def test_four_crops_align_with_reward_cards(self):
        frame = FakeScreenshot()
        crop_reward_slots(frame)
        self.assertEqual(len(frame.boxes), 4)
        # Observed screenshot: four columns at roughly x=304..1269,
        # reward names y=415..465, player names below y=480.
        for index, (left, top, right, bottom) in enumerate(frame.boxes):
            self.assertAlmostEqual(left, 304 + 241 * index, delta=4)
            self.assertAlmostEqual(right, 304 + 241 * (index + 1), delta=4)
            self.assertGreaterEqual(top, 390)
            self.assertLessEqual(bottom, 480)

    def test_broken_ocr_is_reported_instead_of_discarded(self):
        def unavailable(_box):
            raise RuntimeError('OCR runtime unavailable')
        with self.assertRaisesRegex(RuntimeError, 'OCR недоступен'):
            recognize_rewards_quick(FakeScreenshot(), [], ocr_func=unavailable)

    def test_visual_trigger_requires_two_distinct_catalog_matches(self):
        reward = lambda slug: SimpleNamespace(slug=slug)
        self.assertFalse(should_display([reward('one'), reward('one')], source='screen'))
        self.assertTrue(should_display([reward('one'), reward('two')], source='screen'))
        self.assertTrue(should_display([reward('one')], source='log'))


if __name__ == '__main__':
    unittest.main()
