"""Regression tests for automatic relic reward triggers and overlay fallback."""
import queue
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from relic_auto import is_reward_line, should_display, RelicAutoMonitor
from relic_scanner import RewardMatch


class TriggerTests(unittest.TestCase):
    def test_wfinfo_reward_log_signals(self):
        self.assertTrue(is_reward_line('4800.793 Script [Info]: Got rewards'))
        self.assertTrue(is_reward_line('854.796 Script [Info]: Pause countdown done'))
        self.assertFalse(is_reward_line('4800.793 Script [Info]: Relic timer closed'))
        self.assertFalse(is_reward_line('Script [Info]: rewards cache reloaded'))

    def test_unconfirmed_screen_remains_blocked(self):
        matches = [RewardMatch(raw='', slug=''), RewardMatch(raw='', slug='')]
        self.assertFalse(should_display(matches, source='screen'))

    def test_log_confirmed_empty_ocr_creates_overlay_event(self):
        events = queue.Queue()
        monitor = RelicAutoMonitor(
            events, catalog_getter=lambda: [{'slug':'sample'}],
            roi_getter=lambda: (.2,.4,.85,.48),
            capture=lambda: object(),
            recognize=lambda *_: [RewardMatch(raw='', problem='Пустой OCR')] * 4,
            foreground=lambda: True, now=lambda:100.)
        with patch('relic_scanner.locate_tesseract', return_value='mock'):
            self.assertFalse(monitor._scan('log'))
            self.assertTrue(events.empty())
            self.assertTrue(monitor._scan('log', allow_empty=True))
        name, info = events.get_nowait()
        self.assertEqual(name, 'relic_auto_detected')
        self.assertEqual(info[2], 'log')
        self.assertEqual(len(info[1]), 4)

    def test_late_log_signal_never_opens_empty_overlay_on_next_menu(self):
        events=queue.Queue()
        monitor=RelicAutoMonitor(
            events, catalog_getter=lambda: [{'slug':'sample'}],
            roi_getter=lambda: (.2,.4,.85,.48), foreground=lambda: True)
        calls=[False, True]
        monitor.tail.check=lambda: calls.pop(0) if calls else False
        monitor._scan=lambda *args, **kwargs: False
        monitor._visual_reward_frame=lambda:None
        class FakeStop:
            count=0
            def wait(self, _seconds):
                self.count += 1
                return self.count >= 5
        monitor._stop=FakeStop()
        monitor._run()
        received=[]
        while not events.empty():
            received.append(events.get_nowait()[0])
        self.assertNotIn('relic_auto_unreadable',received)
        self.assertFalse(monitor._reward_active)

    def test_status_events_emit_only_on_change(self):
        events=queue.Queue()
        monitor=RelicAutoMonitor(
            events, catalog_getter=lambda: [], roi_getter=lambda: None)
        monitor._report_status('waiting_game')
        monitor._report_status('waiting_game')
        monitor._report_status('watching')
        self.assertEqual(events.qsize(),2)


if __name__ == '__main__':
    unittest.main()
