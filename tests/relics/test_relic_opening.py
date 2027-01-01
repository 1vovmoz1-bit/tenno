"""Client pixel geometry and opening-scoped desktop events, without a game session."""
from contextlib import nullcontext
import queue
from types import SimpleNamespace
import threading
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw, ImageFont

from relic_auto import RelicAutoMonitor, capture_warframe_client
from relic_scanner import (DEFAULT_ROI, RewardMatch, recognize_reward_slots, reward_divider_bounds)


def label_font(pixels):
    for name in ('DejaVuSans.ttf', 'arial.ttf'):
        try:
            return ImageFont.truetype(name, pixels)
        except OSError:
            pass
    return ImageFont.load_default()


def reward_frame(size=(1920, 1080), count=4, labels=None, scale=1, origin=(-1860, 84)):
    w, h = size
    frame = Image.new('RGB', size, (15, 19, 26))
    frame.info['warframe_client'] = dict(x=origin[0], y=origin[1], width=w, height=h)
    draw = ImageDraw.Draw(frame)
    width, gap = round(h * .27 * scale), round(h * .009)
    left = (w - count*width - (count-1)*gap)//2
    baseline = round(h*.455)
    draw.text((w//2, round(.075*h)), '12', fill='white', anchor='mm',
              font=label_font(round(.055*h)))
    centers = []
    for i in range(count):
        x = left + i*(width+gap)
        centers.append(x + width/2)
        draw.rectangle((x, baseline-2, x+width-1, baseline+2), fill=(154, 87, 50))
        font = label_font(round(.019*h*scale))
        label = 'Item name' if labels is None else labels[i]
        draw.multiline_text((centers[-1], baseline-round(.042*h)), label,
                            font=font, fill=(205, 166, 112), align='center', anchor='mm')
        draw.text((centers[-1], baseline+round(.025*h)), 'Player123', fill='white',
                  font=font, anchor='mm')
    return frame, centers


def monitor(capture, reader=None, scene=lambda _:False):
    return RelicAutoMonitor(
        queue.Queue(), structured_events=True, foreground=lambda:True, capture=capture,
        catalog_getter=lambda:[{'slug':'glaive_prime_blade',
                        'i18n':{'en':{'name':'Glaive Prime Blade'}, 'ru':{'name':'Глефа Прайм: Лезвие'}}}],
        roi_getter=lambda:DEFAULT_ROI, recognize=reader,
        screen_guard=lambda _:True, scene_guard=scene)


class RewardOpeningTests(unittest.TestCase):
    def test_partial_and_absent_slots_on_two_sizes_and_hud_scales(self):
        for size in ((1920,1080), (2560,1440)):
            for count in range(1,5):
                with self.subTest(size=size, count=count):
                    frame, centers = reward_frame(size, count, scale=.8 if count%2 else 1.15)
                    layout = reward_divider_bounds(frame)
                    self.assertIsNotNone(layout)
                    found = recognize_reward_slots(frame, [], divider=layout, slot_reader=lambda _: '')
                    self.assertEqual(len(found), count)
                    self.assertTrue(all(not row.name and not row.slug for row in found))
                    for center, (x0, x1) in zip(centers, layout[3], strict=True):
                        self.assertAlmostEqual(center, (x0+x1)/2, delta=3)

    def test_empty_second_and_repeated_items_stay_at_their_physical_positions(self):
        frame, centers = reward_frame()
        matches = [RewardMatch('', 'Item', 'same'), RewardMatch('', problem='Не распознано'),
                   RewardMatch('', 'Item', 'same'), RewardMatch('', 'Чертёж Формы', problem='Нет рынка')]
        scanner = monitor(lambda:frame, reader=lambda *_:matches)
        self.addCleanup(scanner.stop)
        valid = scanner.scan_manual()
        self.assertEqual(valid['phase'], 'partial')
        self.assertEqual(valid['geometry']['client']['x'], -1860)
        self.assertEqual(valid['matches'][2].slug, 'same')
        self.assertEqual([s['slot'] for s in valid['geometry']['slots']], list(range(4)))
        for s, center in zip(valid['geometry']['slots'], centers):
            self.assertAlmostEqual(s['x'], center, delta=3)
        scanner._close_reward('game_unfocused')
        second = scanner.scan_manual()
        self.assertNotEqual(second['opening_id'], valid['opening_id'])
        scanner._close_reward('stale', valid['opening_id'])
        self.assertTrue(scanner._reward_active)

    def test_unrelated_screen_and_preselection_cannot_pass_even_after_a_log(self):
        frame, _ = reward_frame(count=1)
        plain = frame.copy()
        ImageDraw.Draw(plain).rectangle((0, 300, 1919, 600), fill='black')
        # A Prime caption and top-center timer alone must never pass.
        ImageDraw.Draw(plain).text((700, 420), 'Prime', fill='gold')
        for sample, guard, reason in ((plain, False, 'reward_geometry_missing'),
                                      (frame, True, 'relic_selection_menu')):
            scanner = monitor(lambda:sample, reader=lambda *_:self.fail('Unrelated screen'), scene=lambda _:guard)
            self.assertFalse(scanner._scan('log'))
            name, payload = scanner.events.get_nowait()
            self.assertEqual((name, payload['reason']), ('relic_auto_rejected', reason))
            self.assertTrue(scanner.events.empty())

    def test_ocr_finishing_after_exit_or_disable_cannot_reopen(self):
        for disabled in (False, True):
            with self.subTest(disabled=disabled):
                visible, _ = reward_frame(count=1)
                current = [visible]
                entered, released = threading.Event(), threading.Event()
                def read(*_):
                    entered.set()
                    released.wait(3)
                    return [RewardMatch('', 'Item', 'one')]
                scanner = monitor(lambda:current[0], reader=read)
                worker = threading.Thread(target=lambda:scanner._scan('log'))
                worker.start()
                self.assertTrue(entered.wait(2))
                self.assertEqual(scanner.events.get_nowait()[0], 'relic_auto_started')
                if disabled:
                    scanner.stop()
                else:
                    current[0] = Image.new('RGB', visible.size)
                name, closed = scanner.events.get(timeout=2)
                self.assertEqual(name, 'relic_auto_closed')
                self.assertEqual(closed['reason'], 'monitor_stopped' if disabled else 'reward_screen_disappeared')
                released.set()
                worker.join(2)
                self.assertTrue(scanner.events.empty())
                scanner.stop()

    def test_event_hint_expiration_or_close_during_scene_guard_never_starts_overlay(self):
        for close in (False, True):
            with self.subTest(closed=close):
                frame, _ = reward_frame(count=1)
                clock = [100.0]
                scanner = monitor(lambda:frame, reader=lambda *_:self.fail('stale opening read'))
                scanner.event_driven = True
                scanner.now = lambda:clock[0]
                scanner.game_signal(True)
                frame.info.update(game_epoch=scanner._signal_epoch,game_signal_at=clock[0])
                def delayed_guard(_):
                    if close:
                        scanner.game_signal(False)
                    else:
                        clock[0] += 3
                    return False
                scanner.scene_guard = delayed_guard
                self.addCleanup(scanner.stop)
                self.assertFalse(scanner._scan('log', frame=frame, visual_confirmed=True))
                self.assertTrue(scanner.events.empty())
                self.assertFalse(scanner._reward_active)

    def test_manual_shortcut_still_works_with_event_driver_and_no_hint(self):
        frame, _ = reward_frame(count=1)
        scanner = monitor(lambda:frame, reader=lambda *_:[RewardMatch('', 'Item', 'one')])
        self.addCleanup(scanner.stop)
        scanner.event_driven = True
        self.assertEqual(scanner.scan_manual()['phase'],'complete')
        self.assertEqual(scanner.events.get_nowait()[0],'relic_auto_started')
        self.assertEqual(scanner.events.get_nowait()[0],'relic_auto_detected')

    def test_capture_uses_same_physical_bbox_on_offset_monitor_and_rechecks_focus(self):
        bounds = dict(x=-2400, y=183, width=1920, height=1080)
        frame = Image.new('RGB', (1920, 1080))
        with patch('relic_auto.ctypes.windll', SimpleNamespace(user32=object()), create=True), \
             patch('relic_auto._physical_coordinates', return_value=nullcontext()), \
             patch('relic_auto.warframe_client_bounds', side_effect=[bounds, bounds, bounds, None]), \
             patch('PIL.ImageGrab.grab', return_value=frame) as grab:
            self.assertEqual(capture_warframe_client().info['warframe_client'], bounds)
            grab.assert_called_once_with(bbox=(-2400, 183, -480, 1263), all_screens=True)
            with self.assertRaisesRegex(RuntimeError, 'фокус'):
                capture_warframe_client()

    def test_real_bilingual_slot_ocr_with_installed_languages(self):
        from relic_scanner import verify_ocr_runtime
        try:
            verify_ocr_runtime()
        except RuntimeError as exc:
            self.skipTest(str(exc))
        # Isolate real slot OCR from Win32 capture and include an empty second
        # title and a duplicate third reward beside a non-tradable fourth.
        labels = ['Глефа Прайм:\nЛезвие', '', 'Glaive Prime\nBlade', 'Forma Blueprint']
        frame, _ = reward_frame(labels=labels)
        scanner = monitor(lambda:frame)
        self.addCleanup(scanner.stop)
        data = scanner.scan_manual()
        self.assertEqual(data['phase'], 'partial')
        self.assertEqual([m.slug for m in data['matches']], ['glaive_prime_blade', '', 'glaive_prime_blade', ''])
        self.assertEqual((data['matches'][1].name, data['matches'][3].problem), ('', 'Нет рынка'))

    def test_real_bilingual_titles_preserve_prime_and_russian_words(self):
        from relic_scanner import verify_ocr_runtime
        try:
            verify_ocr_runtime()
        except RuntimeError as exc:
            self.skipTest(str(exc))
        items = [
            ('soma_prime_barrel', 'Soma Prime\nBarrel', 'Сома Прайм:\nСтвол'),
            ('rhino_prime_blueprint', 'Rhino Prime\nBlueprint', 'Рино Прайм:\nЧертёж'),
        ]
        catalog = [{'slug': slug, 'i18n': {'en': {'name': en.replace('\n', ' ')},
                    'ru': {'name': ru.replace('\n', ' ')}}} for slug, en, ru in items]
        frame, _ = reward_frame(labels=[items[0][1], items[1][2], items[1][1], items[0][2]])
        result = recognize_reward_slots(frame, catalog)
        self.assertEqual([m.slug for m in result], [items[i][0] for i in (0, 1, 1, 0)])

    def test_short_requiem_title_requires_exact_de_and_catalog_evidence(self):
        frame, _ = reward_frame(count=1)
        catalog = [{'slug':'jahu', 'gameRef':'/Lotus/Upgrades/Mods/Immortal/ImmortalTwoMod',
                    'i18n':{'en':{'name':'Jahu'}}}]
        for title, expected in (('Jahu','jahu'), ('Jah',''), ('','')):
            found = recognize_reward_slots(frame, catalog, slot_reader=lambda _, label=title:label)
            self.assertEqual(found[0].slug, expected)

    def test_initialized_models_report_exact_missing_language(self):
        import subprocess
        from relic_scanner import _check_models
        def launch(args, **kwargs):
            return subprocess.CompletedProcess(args, int('rus' in args), b'', b'')
        with patch('subprocess.run', side_effect=launch):
            with self.assertRaisesRegex(RuntimeError, r'rus\.traineddata'):
                _check_models('/mock/ocr', '/mock/models')


if __name__ == '__main__':
    unittest.main()
