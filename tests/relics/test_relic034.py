"""Auto-detection regression tests; synthetic data only (no game access)."""
from pathlib import Path
import queue
import tempfile
import time
import unittest
from PIL import Image
from unittest.mock import patch
from relic_auto import (RewardLogTail, RewardSignature, RelicAutoMonitor,
                        is_reward_line, should_display)
from relic_scanner import RewardMatch, recognize_rewards_quick

CAT = [{'slug':'braton_prime_barrel', 'i18n':{'ru':{'name':'Ствол Братон Прайм'}},'ducats':15}]

class AutoRelicTests(unittest.TestCase):
    def test_ee_log_signal(self):
        self.assertTrue(is_reward_line('221.7 Script [Info]: Got rewards'))
        self.assertTrue(is_reward_line('Got rewards: [part]'))
        self.assertFalse(is_reward_line('Get reward'))

    def test_tail_only_new_lines_debounce_and_restart(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'EE.log'
            path.write_text('Got rewards\n', encoding='utf-8')
            clock=[50]
            log=RewardLogTail(path, now=lambda:clock[0])
            self.assertFalse(log.check())  # don't notify on historic data
            with path.open('ab') as f: f.write(b'Other things\nGot rew')
            self.assertFalse(log.check())
            with path.open('ab') as f: f.write(b'ards\n')
            self.assertTrue(log.check())
            with path.open('ab') as f: f.write(b'Got rewards\n')
            self.assertFalse(log.check())  # same event within 8 sec
            clock[0]+=9
            with path.open('ab') as f: f.write(b'Got rewards\n')
            self.assertTrue(log.check())
            path.write_text('short',encoding='utf-8')
            self.assertFalse(log.check())

    def test_visual_guard_and_log_signal(self):
        seen=[RewardMatch(raw='x',slug='item')]+[RewardMatch(raw='')]*3
        self.assertTrue(should_display(seen, source='log'))
        self.assertFalse(should_display(seen, source='screen'))
        seen=[RewardMatch(raw='x',slug=slug) for slug in ('a','b','a','')]
        self.assertTrue(should_display(seen, source='screen'))
        self.assertEqual(RewardSignature.from_matches(seen).slugs,('a','b','a',''))

    def test_quick_scanner_no_tesseract_mocked(self):
        screen=Image.new('RGB',(1600,900),'black')
        rec=recognize_rewards_quick(screen,CAT,ocr_func=lambda im:['Ствол Братон Прайм'])
        self.assertEqual(len(rec),4)
        self.assertTrue(all(x.slug=='braton_prime_barrel' for x in rec))

    def test_monitor_observes_log_and_queues_only_matched_names(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'EE.log'
            path.write_text('previous log\n')
            events=queue.Queue()
            recognize=lambda frame,catalog,roi,origin: [RewardMatch(raw='Ствол',slug='braton_prime_barrel')]*4
            engine=RelicAutoMonitor(events,catalog_getter=lambda:CAT,roi_getter=lambda:(.1,.3,.9,.6),
                   foreground=lambda:True, log_path=path, screen_fallback_getter=lambda:False,
                   capture=lambda:Image.new('RGB',(1600,900)), recognize=recognize,
                   scene_guard=lambda _:False, screen_guard=lambda _:True)
            # Synthetic reader bypasses Tesseract and Warframe scene OCR.
            tesseract=patch('relic_scanner.locate_tesseract', return_value='synthetic')
            tesseract.start()
            engine.start()
            try:
                time.sleep(.55)
                with path.open('a') as f: f.write('5.4 Script [Info]: Got rewards\n')
                # Background monitor legitimately emits state transitions before
                # the actual reward detection; do not mistake status for a match.
                deadline=time.monotonic()+5
                while True:
                    event,data=events.get(timeout=max(.01,deadline-time.monotonic()))
                    if event=='relic_auto_detected':
                        break
                    self.assertLess(time.monotonic(),deadline,
                                    'Reward event not received before timeout')
                self.assertEqual(data[2],'log')
                self.assertEqual(len(data[1]),4)
                self.assertFalse(any(isinstance(x,Image.Image) for x in data))
            finally:
                engine.stop()
                tesseract.stop()

    def test_log_readonly_static_scan(self):
        source=(Path(__file__).resolve().parents[2] / 'relic_auto.py').read_text(encoding='utf-8')
        for banned in ('WriteProcessMemory','ReadProcessMemory','SendInput','SetWindowsHookEx','win32gui.PostMessage'):
            self.assertNotIn(banned,source)

if __name__=='__main__':unittest.main()
