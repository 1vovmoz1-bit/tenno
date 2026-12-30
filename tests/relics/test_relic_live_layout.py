"""Reward screen geometry and pending overlay regression (FHD/QHD)."""
import queue
import unittest
from unittest.mock import patch
from PIL import Image, ImageDraw
from relic_scanner import (reward_divider_bounds, reward_caption_band,
    reward_slot_bounds, reward_countdown_pixels, recognize_reward_slots,
    RewardMatch)
from relic_auto import RelicAutoMonitor


def reward_frame(width, height):
    image=Image.new('RGB',(width,height),(12,18,27))
    draw=ImageDraw.Draw(image)
    left=round(width*.165)
    right=round(width*.815)
    bar_y=round(height*.48)
    slot=(right-left)/4
    for i in range(4):
        x0=round(left+i*slot)
        x1=round(left+(i+1)*slot)-7
        draw.rectangle((x0,bar_y-2,x1,bar_y+2),fill=(155,91,50))
        # Gold titles are above the dividers, player names deliberately below.
        draw.rectangle((x0+15,bar_y-46,x0+80,bar_y-34),fill=(191,153,96))
        draw.rectangle((x0+15,bar_y+33,x0+75,bar_y+43),fill=(191,153,96))
    draw.rectangle((round(width*.494),round(height*.04),
                    round(width*.506),round(height*.09)),fill=(235,229,214))
    return image,bar_y


class GeometryTests(unittest.TestCase):
    def test_four_dividers_anchor_crops_above_players_on_two_resolutions(self):
        for dims in ((1920,1080),(2560,1440),(1483,745)):
            with self.subTest(dims=dims):
                frame,divider=reward_frame(*dims)
                layout=reward_divider_bounds(frame)
                self.assertIsNotNone(layout)
                self.assertLess(abs(layout[2]-divider),5)
                self.assertTrue(reward_countdown_pixels(frame))
                top,bottom=reward_caption_band(frame)
                self.assertLess(bottom,divider)
                self.assertGreater(bottom,divider-30)
                self.assertLess(top,divider-50)
                slots=reward_slot_bounds(frame.size,top,bottom,layout)
                self.assertEqual(len(slots),4)
                self.assertTrue(all(a[2]<b[0] for a,b in zip(slots,slots[1:])))
                self.assertTrue(all(b[3]<divider for b in slots))

    def test_no_reward_bar_or_countdown_means_no_visual_trigger(self):
        frame,_=reward_frame(1920,1080)
        blank=Image.new('RGB',frame.size,(15,20,26))
        self.assertIsNone(reward_divider_bounds(blank))
        self.assertFalse(reward_countdown_pixels(blank))
        for y in range(round(frame.height*.03),round(frame.height*.14)):
            for x in range(round(frame.width*.46),round(frame.width*.54)):
                frame.putpixel((x,y),(15,20,26))
        self.assertIsNotNone(reward_divider_bounds(frame))
        self.assertFalse(reward_countdown_pixels(frame))

    def test_four_crops_are_independent_and_never_include_names(self):
        frame,_=reward_frame(1483,745)
        crops=[]
        def reader(crop):
            crops.append(crop.size)
            return 'Никана Прайм: Чертёж'
        catalog=[{'slug':'nikana_prime_blueprint','i18n':{
            'ru':{'name':'Никана Прайм: Чертёж'},
            'en':{'name':'Nikana Prime Blueprint'}},'ducats':100}]
        result=recognize_reward_slots(frame,catalog,slot_reader=reader)
        self.assertEqual(len(crops),4)
        self.assertTrue(all(m.slug=='nikana_prime_blueprint' for m in result))


class VisualLifecycleTests(unittest.TestCase):
    def make_monitor(self, capture, now):
        return RelicAutoMonitor(queue.Queue(),catalog_getter=lambda:[{'slug':'a'}],
            roi_getter=lambda:(.205,.40,.855,.48), capture=capture,
            now=lambda:now[0], foreground=lambda:True,
            recognize=lambda *_:[RewardMatch(raw='verified',slug='a',name='Verified')],
            scene_guard=lambda _:False, screen_guard=lambda _:True)

    def test_pending_before_ocr_results_and_close_after_screen_goes_away(self):
        frame,_=reward_frame(1483,745)
        clock=[100.]
        current=[frame]
        monitor=self.make_monitor(lambda:current[0],clock)
        with patch('relic_scanner.locate_tesseract',return_value='synthetic'):
            self.assertTrue(monitor._scan('screen',frame=frame,visual_confirmed=True))
        first=monitor.events.get_nowait()
        second=monitor.events.get_nowait()
        self.assertEqual(first[0],'relic_auto_started')
        self.assertEqual(second[0],'relic_auto_detected')
        self.assertTrue(monitor._reward_active)
        current[0]=Image.new('RGB',frame.size,(12,18,27))
        for _ in range(2):
            clock[0]+=1
            monitor._watch_reward_exit()
        self.assertEqual(monitor.events.get_nowait()[0],'relic_auto_closed')

    def test_late_results_close_pending_overlay_not_show_old_rewards(self):
        frame,_=reward_frame(1483,745)
        blank=Image.new('RGB',frame.size,(12,18,27))
        monitor=self.make_monitor(lambda:blank,[100.])
        with patch('relic_scanner.locate_tesseract',return_value='synthetic'):
            self.assertFalse(monitor._scan('screen',frame=frame,visual_confirmed=True))
        self.assertEqual(monitor.events.get_nowait()[0],'relic_auto_started')
        self.assertEqual(monitor.events.get_nowait(),('relic_auto_closed','selection_finished_during_ocr'))
        self.assertFalse(monitor._reward_active)


if __name__=='__main__':
    unittest.main()
