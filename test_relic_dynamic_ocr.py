"""Focused tests for layout-aware OCR without a game or Tesseract runtime."""
import unittest
from unittest.mock import patch

from relic_scanner import (
    DEFAULT_ROI, match_positioned_rewards, reward_caption_fallback_roi,
    recognize_rewards_adaptive, best_catalog_match, RewardMatch,
)


NAMES = [
    'Кестрель Прайм: Рукоять',
    'Чертёж: Воруна Прайм: Система',
    'Чертёж: Ярели Прайм: Нейрооптика',
    'Чертёж: Клыки Прайм',
]
CATALOG = [
    {'slug': f'fake_part_{i}', 'i18n': {'ru': {'name': title}}}
    for i, title in enumerate(NAMES)
]


def captions(centers, baseline):
    words = []
    rows = [
        [('Кестрель', 'Прайм:'), ('Рукоять',)],
        [('Чертёж:', 'Воруна', 'Прайм:'), ('Система',)],
        [('Чертёж:', 'Ярели', 'Прайм:'), ('Нейрооптика',)],
        [('Чертёж:', 'Клыки', 'Прайм:')],
    ]
    for center, lines in zip(centers, rows):
        for line_index, tokens in enumerate(lines):
            start = center - (len(tokens) - 1) * 24
            for i, token in enumerate(tokens):
                words.append((start + i * 48, baseline + line_index * 21, 15, token))
    return words


class FakeScreenshot:
    def __init__(self, size):
        self.size = size


class LayoutTests(unittest.TestCase):
    def test_two_observed_viewports_with_different_vertical_offsets(self):
        layouts = [
            ((1485, 990), (425, 665, 905, 1145), 428),
            ((1533, 879), (370, 611, 852, 1093), 306),
        ]
        for image_size, centers, baseline in layouts:
            with self.subTest(viewport=image_size):
                words = captions(centers, baseline)
                rows = match_positioned_rewards(words, CATALOG, image_size)
                self.assertEqual([r.slug for r in rows],
                                 [f'fake_part_{i}' for i in range(4)])

    def test_real_1240_wide_reward_row_not_split_between_cards(self):
        # Tokens and centers measured from the supplied 1240 x 959 game screenshot.
        # The old 62–66% grid crossed these labels; all four belong to
        # four separate ~241px columns, with small baseline differences.
        screenshot = (1240, 959)
        words = [
            (203,389,19,'Парис'), (270,388,19,'Прайм:'),
            (348,380,19,'Рукоять'),
            (452,388,19,'Чертёж:'), (528,390,19,'Трумна'),
            (604,381,19,'Прайм.'),
            (704,386,19,'Чертёж:'), (772,384,19,'Лекс'),
            (831,386,19,'Прайм'),
            (972,386,19,'Чертёж:'), (1048,386,19,'Форма'),
        ]
        rows = [
            'Парис Прайм: Рукоять',
            'Чертёж: Трумна Прайм',
            'Чертёж: Лекс Прайм',
            'Чертёж: Форма',
        ]
        catalog = [
            {'slug':f'test_{i}', 'i18n':{'ru':{'name':label}}}
            for i,label in enumerate(rows)
        ]
        found = match_positioned_rewards(words, catalog, screenshot)
        self.assertEqual([reward.slug for reward in found],
                         [f'test_{i}' for i in range(4)])
        # Non-tradable Forma may have no WFM entry. Keep its OCR caption
        # without inventing a market identity or price.
        found = match_positioned_rewards(words, catalog[:-1], screenshot)
        self.assertEqual([r.slug for r in found[:3]], ['test_0','test_1','test_2'])
        self.assertFalse(found[3].slug)
        self.assertIn('Форма', found[3].raw)

    def test_bottom_relative_fallback_contains_captions_not_players(self):
        for (w, h), first_x, expected_label_y, player_y in [
            ((1485, 990), 304, 434, 505),
            ((1533, 879), 249, 321, 386),
        ]:
            with self.subTest(viewport=(w, h)):
                left, top, right, bottom = reward_caption_fallback_roi((w, h))
                self.assertAlmostEqual(left * w, first_x, delta=20)
                self.assertTrue(top * h <= expected_label_y <= bottom * h)
                self.assertGreater(player_y, bottom * h)
                self.assertGreater(right, left)

    def test_reordered_words_match_only_unique_market_item(self):
        reordered = 'Рукоять Кестрель Прайм'
        result = best_catalog_match([reordered], CATALOG)
        self.assertEqual(result.slug, 'fake_part_0')
        self.assertGreater(result.score, .99)

        ambiguous = [
            {'slug': 'first', 'i18n': {'ru': {'name': 'Альфа Бета Гамма'}}},
            {'slug': 'second', 'i18n': {'ru': {'name': 'Гамма Альфа Бета'}}},
        ]
        result = best_catalog_match(['Бета Гамма Альфа'], ambiguous)
        self.assertEqual(result.slug, '')
        self.assertIn('Несколько', result.problem)

    def test_manual_roi_is_not_forced_into_auto_mode(self):
        # User-specified scan region must still flow through legacy scanner.
        manual = (.10, .22, .90, .38)
        sentinel = [RewardMatch(raw='manual', name='Manual')]
        with patch('relic_scanner.recognize_rewards_quick', return_value=sentinel) as legacy:
            got = recognize_rewards_adaptive(
                FakeScreenshot((1533, 879)), CATALOG, manual,
                word_reader=lambda *_: self.fail('Auto OCR used for manual ROI'))
            self.assertIs(got, sentinel)
            self.assertEqual(legacy.call_args.args[2], manual)

    def test_background_polling_skips_expensive_legacy_ocr(self):
        # Most frames are gameplay, not reward screens: no repeat OCR storm.
        with patch('relic_scanner.recognize_rewards_quick',
                   side_effect=AssertionError('Should not start second OCR')):
            rows = recognize_rewards_adaptive(
                FakeScreenshot((1533, 879)), CATALOG, DEFAULT_ROI,
                word_reader=lambda _: [], allow_fallback=False)
            self.assertEqual(sum(bool(r.slug) for r in rows), 0)

    def test_word_recognition_does_not_need_an_ocr_engine(self):
        image = FakeScreenshot((1533, 879))
        words = captions((370, 611, 852, 1093), 306)
        with patch(
                'relic_scanner.recognize_rewards_quick',
                side_effect=AssertionError('Legacy OCR not required')):
            rows = recognize_rewards_adaptive(image, CATALOG, DEFAULT_ROI,
                                              word_reader=lambda _: words)
            self.assertEqual(sum(bool(r.slug) for r in rows), 4)


if __name__ == '__main__':
    unittest.main()
