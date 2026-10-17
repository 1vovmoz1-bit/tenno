"""Automatic, read-only relic reward trigger.

Observes new lines in Warframe's EE.log with ordinary read-only file access.
Does not inject, read game memory, modify files, send input, or access credentials.
Visual fallback works exclusively on desktop screenshots while Warframe is focused.
"""
from __future__ import annotations

from dataclasses import dataclass
import ctypes
import os
from pathlib import Path
import re
import time

DEFAULT_LOG_PATH = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'Warframe' / 'EE.log'
REWARDS_MESSAGE = re.compile(r'\b(?:Got rewards|Pause countdown done)\b', re.IGNORECASE)
GAME_EXECUTABLES = {'warframe.x64.exe', 'warframe.exe'}


def is_reward_line(line: str) -> bool:
    return bool(REWARDS_MESSAGE.search(line))


class RewardLogTail:
    """Reads only newly appended, complete lines; never replays historical events."""
    def __init__(self, path: Path = DEFAULT_LOG_PATH, *, now=time.monotonic):
        self.path = Path(path)
        self.now = now
        self.position: int | None = None
        self.identity = None
        self.partial = b''
        self.last_signal = float('-inf')

    def check(self) -> bool:
        try:
            stat = self.path.stat()
        except OSError:
            self.position = None
            self.identity = None
            self.partial = b''
            return False
        identity = (stat.st_dev, stat.st_ino)
        if self.position is None or identity != self.identity or stat.st_size < self.position:
            self.position = stat.st_size  # Skip events predating launch/restart.
            self.identity = identity
            self.partial = b''
            return False
        if stat.st_size == self.position:
            return False
        try:
            with self.path.open('rb') as stream:
                stream.seek(self.position)
                chunk = stream.read(min(1_000_000, stat.st_size-self.position))
                self.position = stream.tell()
        except OSError:
            return False
        *rows, self.partial = (self.partial + chunk).split(b'\n')
        self.partial = self.partial[-4096:]
        triggered = any(is_reward_line(row.decode('utf-8', errors='replace')) for row in rows)
        now = self.now()
        if triggered and now-self.last_signal >= 8:
            self.last_signal = now
            return True
        return False


def is_warframe_foreground() -> bool:
    """Only examines the foreground window's executable name, never game memory."""
    if os.name != 'nt':
        return False
    try:
        import psutil
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        user32.GetForegroundWindow.argtypes = []
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        user32.GetWindowThreadProcessId.restype = wintypes.DWORD
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return False
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return psutil.Process(pid.value).name().casefold() in GAME_EXECUTABLES
    except Exception:  # E.g. protected process, missing psutil, invalid HWND.
        return False


def should_display(matches, *, source: str = 'log') -> bool:
    """Avoid displaying accidental OCR matches on normal gameplay screens.

    The log signal provides direct context; visual-only polling requires much
    stronger proof because inventory screens can contain Prime-part names.
    """
    count = sum(bool(m.slug) for m in matches)
    if source == 'log':
        return count >= 1
    # Two distinct catalog-verified rewards are sufficient for a four-choice
    # reward screen; requiring three hid valid screens with one OCR miss.
    return count >= 2 and len({m.slug for m in matches if m.slug}) >= 2


@dataclass(frozen=True)
class RewardSignature:
    slugs: tuple[str, ...]

    @classmethod
    def from_matches(cls, matches):
        return cls(tuple(m.slug or '' for m in matches))

import queue
import threading


class RelicAutoMonitor:
    """Background observer. UI receives events; worker never touches Tk widgets.

    No keyboard/mouse control. Capture is only of the primary monitor while the
    user is focused on Warframe. Screenshots are kept in RAM until OCR completes.
    """
    def __init__(self, events: queue.Queue, *, catalog_getter, roi_getter,
                 foreground=is_warframe_foreground, log_path=DEFAULT_LOG_PATH,
                 screen_fallback_getter=lambda: True,
                 capture=None, recognize=None, now=time.monotonic):
        self.events = events
        self.catalog_getter = catalog_getter
        self.roi_getter = roi_getter
        self.foreground = foreground
        self.screen_fallback_getter = screen_fallback_getter
        self.capture = capture
        self.recognize = recognize
        self.now = now
        self.tail = RewardLogTail(log_path, now=now)
        self._stop = threading.Event()
        self._thread = None
        self._last_signature = None
        self._last_success = float('-inf')
        self._next_visual = 0.0
        self._status = None

    def _report_status(self, status: str):
        """Only emit transitions, not an event for every 350ms poll."""
        if self._status != status:
            self._status = status
            self.events.put(('relic_auto_status', status))

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True, name='TennoRelicAuto')
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.2)
        self._thread = None

    def _scan(self, origin: str, triggered_at=None, *, allow_empty=False) -> bool:
        scan_start = self.now()
        from relic_scanner import recognize_rewards_adaptive, locate_tesseract
        try:
            locate_tesseract()
            catalog = self.catalog_getter()
            if not catalog:
                return False
            grab = self.capture
            if grab is None:
                from PIL import ImageGrab
                grab = lambda: ImageGrab.grab(all_screens=False)
            frame = grab()
            matches = (self.recognize(frame, catalog, self.roi_getter(), origin)
                       if self.recognize else
                       recognize_rewards_adaptive(frame, catalog, self.roi_getter(),
                                                  allow_fallback=(origin == 'log')))
            # Drop screenshots ASAP; never send raw screen data to events/Internet.
            del frame
            confirmed = should_display(matches, source=origin)
            if not confirmed and not (origin == 'log' and allow_empty):
                return False
            signature = RewardSignature.from_matches(matches)
            now = self.now()
            # Don't show the same 4 items repeatedly while the reward screen stays up.
            if origin != 'log' and signature == self._last_signature and now-self._last_success < 24:
                return False
            if origin == 'log' and signature == self._last_signature and now-self._last_success < 8:
                return False
            self._last_signature = signature
            self._last_success = now
            self.events.put(('relic_auto_detected', (catalog, matches, origin, round((self.now()-scan_start)*1000),
                                                     round((self.now()-triggered_at)*1000) if triggered_at is not None else None)))
            return True
        except Exception as exc:
            # Non-sensitive errors only. No screenshots or log contents attached.
            self.events.put(('relic_auto_error', f'Авто-распознавание: {type(exc).__name__}: {exc}'))
            return False

    def _run(self):
        # Attach at EOF immediately to ignore old events from earlier sessions.
        self.tail.check()
        while not self._stop.wait(.35):
            log_trigger = self.tail.check()
            if not self.foreground():
                self._report_status('waiting_game')
                continue
            self._report_status('watching')
            if log_trigger:
                self._report_status('log_signal')
                signal_seen = self.now()
                # Let Warframe finish drawing the selection interface.
                if self._stop.wait(.55):
                    break
                if self._scan('log', triggered_at=signal_seen):
                    self._next_visual = self.now()+16
                    continue
                # Retry the log trigger if the UI was still transitioning.
                for attempt in range(2):
                    if self._stop.wait(.75):
                        return
                    # When EE.log confirms a reward screen but OCR still finds
                    # nothing, show the overlay with unknown slots so failure
                    # is visible instead of silently swallowing the trigger.
                    if self._scan('log', triggered_at=signal_seen,
                                  allow_empty=(attempt == 1)):
                        self._next_visual = self.now()+16
                        break
                    if attempt == 1:
                        # Even a failed OCR runtime must not silently discard
                        # an EE.log-confirmed reward selection screen.
                        self.events.put(('relic_auto_unreadable', None))
                        self._next_visual = self.now()+16
            elif self.screen_fallback_getter() and self.now() >= self._next_visual:
                self._next_visual = self.now() + 5.0
                if self.now() - self._last_success < 14:
                    continue  # Overlay may obscure the capture area.
                if self._scan('screen'):
                    self._next_visual = self.now()+16
