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
GOT_REWARDS_MESSAGE = re.compile(r'\bGot rewards\b', re.IGNORECASE)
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
        self.last_signal_type = None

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
        decoded = [row.decode('utf-8', errors='replace') for row in rows]
        signal_type = ('got' if any(GOT_REWARDS_MESSAGE.search(row) for row in decoded)
                       else 'pause' if any(is_reward_line(row) for row in decoded)
                       else None)
        now = self.now()
        # An early 'Pause countdown done' must not suppress a later real
        # 'Got rewards' event within the ordinary eight-second debounce.
        distinct_final = signal_type == 'got' and self.last_signal_type == 'pause'
        if signal_type and (distinct_final or now-self.last_signal >= 8):
            self.last_signal = now
            self.last_signal_type = signal_type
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


def reward_timer_visible(image) -> bool:
    """Require the centered reward countdown before trusting screen-only OCR.

    Other Warframe menus also contain several catalog item names. The reward
    countdown is a separate piece of visual evidence. EE.log-confirmed scans
    deliberately bypass this guard so localization/UI scale cannot block them.
    """
    from PIL import ImageEnhance, ImageOps
    import pytesseract
    from relic_scanner import locate_tesseract

    w, h = image.size
    if w < 400 or h < 400:
        return False
    # Warframe's selection countdown in the observed reward screens is about
    # 830 px above the lower edge. Reject out-of-viewport regions instead of
    # interpreting inventory counts or item levels as timers.
    # Supported 1080p / 1440p reward HUD uses a top-center timer.
    # Retain the old bottom-relative region on historical narrow test captures.
    if w >= 1800 and h >= 1000:
        top, bottom = round(h * .018), round(h * .17)
    else:
        top, bottom = max(0, h - 900), min(h, h - 770)
    if bottom - top < 48:
        return False
    left, right = round(w * .41), round(w * .59)
    cropped = image.crop((left, top, right, bottom))
    clean = ImageOps.autocontrast(ImageOps.grayscale(cropped))
    clean = ImageEnhance.Contrast(clean).enhance(1.6)
    clean = clean.resize((clean.width * 2, clean.height * 2))
    pytesseract.pytesseract.tesseract_cmd = locate_tesseract()
    data = pytesseract.image_to_data(
        clean, lang='eng', config='--psm 11 -c tessedit_char_whitelist=0123456789',
        output_type=pytesseract.Output.DICT, timeout=1.8)
    for i, token in enumerate(data.get('text', [])):
        text = str(token).strip()
        if not text.isdecimal() or len(text) > 2 or int(text) > 25:
            continue
        try:
            confidence = float(data['conf'][i])
            height = float(data['height'][i]) / 2
            center = left + (float(data['left'][i]) + float(data['width'][i])/2)/2
        except (IndexError, KeyError, TypeError, ValueError):
            continue
        if confidence >= 30 and height >= 20 and abs(center - w/2) <= w*.065:
            return True
    return False


def relic_selection_menu_visible(image) -> bool:
    """Detect the relic-CHOOSING menu, which also lists sellable rewards.

    Only read the public on-screen UI. This is a negative guard: a failed OCR
    check must not block confirmed rewards or require another dependency.
    """
    from PIL import ImageEnhance, ImageOps
    import pytesseract
    from relic_scanner import locate_tesseract

    size = getattr(image, 'size', None)
    if not size:
        return False
    w, h = size
    if w < 400 or h < 400:
        return False
    # On the selecting screen the 'Possible rewards' header and 'Choosing
    # in progress' label are on the upper-right side. The actual final reward
    # cards do not have either of these labels.
    area = image.crop((round(w * .42), round(h * .13),
                       round(w * .98), round(h * .36)))
    gray = ImageEnhance.Contrast(
        ImageOps.autocontrast(ImageOps.grayscale(area))).enhance(1.6)
    pytesseract.pytesseract.tesseract_cmd = locate_tesseract()
    try:
        detected = pytesseract.image_to_string(
            gray, lang='rus+eng', config='--psm 11', timeout=2.5)
    except (pytesseract.TesseractError, RuntimeError):
        return False
    caption = ' '.join(detected.casefold().replace('ё', 'е').split())
    return bool(re.search(
        r'возможн\w*.{0,24}наград|выбор.{0,16}процесс|'
        r'possible.{0,20}rewards|selection.{0,20}progress|'
        r'choosing.{0,20}progress', caption))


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
                 capture=None, recognize=None, screen_guard=reward_timer_visible,
                 scene_guard=relic_selection_menu_visible, now=time.monotonic):
        self.events = events
        self.catalog_getter = catalog_getter
        self.roi_getter = roi_getter
        self.foreground = foreground
        self.screen_fallback_getter = screen_fallback_getter
        self.capture = capture
        self.recognize = recognize
        self.screen_guard = screen_guard
        self.scene_guard = scene_guard
        self._selection_menu_visible = False
        self.now = now
        self.tail = RewardLogTail(log_path, now=now)
        self._stop = threading.Event()
        self._thread = None
        self._last_signature = None
        self._last_success = float('-inf')
        self._next_visual = 0.0
        self._reward_active = False
        self._reward_since = 0.0
        self._next_exit_poll = 0.0
        self._reward_timer_seen = False
        self._timer_misses = 0
        self._caption_seen = False
        self._caption_misses = 0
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
        self._close_reward('monitor_stopped')
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.2)
        self._thread = None

    def _mark_reward(self):
        self._reward_active = True
        self._reward_since = self.now()
        self._next_exit_poll = self.now() + .9
        self._reward_timer_seen = False
        self._timer_misses = 0
        self._caption_seen = False
        self._caption_misses = 0

    def _close_reward(self, reason):
        if not self._reward_active:
            return
        self._reward_active = False
        self._next_visual = self.now() + 5
        self.events.put(('relic_auto_closed', reason))

    def _watch_reward_exit(self):
        """Close on a changed screen, not on the old 11-second overlay timer.

        Missing countdown evidence is only meaningful after it was seen once;
        that prevents premature closure when OCR cannot read a scaled timer.
        """
        if not self._reward_active or self.now() < self._next_exit_poll:
            return
        self._next_exit_poll = self.now() + .85
        if self.now() - self._reward_since > 12:
            self._close_reward('reward_timeout')
            return
        try:
            if not self.foreground():
                self._close_reward('game_unfocused')
                return
            grab = self.capture
            if grab is None:
                from PIL import ImageGrab
                grab = lambda: ImageGrab.grab(all_screens=False)
            frame = grab()
            if self._caption_seen:
                from relic_scanner import reward_divider_bounds, reward_countdown_pixels
                if reward_divider_bounds(frame) is None or not reward_countdown_pixels(frame):
                    self._caption_misses += 1
                    if self._caption_misses >= 2:
                        self._close_reward('reward_captions_disappeared')
                else:
                    self._caption_misses = 0
                # Fast screenshot-only check avoids OCR every frame while the
                # four reward captions remain visible. Unknown scales still
                # use the slower scene/countdown guards below.
                return
            if self.scene_guard(frame):
                self._close_reward('relic_selection_menu')
                return
            if self.screen_guard(frame):
                self._reward_timer_seen = True
                self._timer_misses = 0
            elif self._reward_timer_seen:
                self._timer_misses += 1
                if self._timer_misses >= 2:
                    self._close_reward('countdown_disappeared')
        except Exception:
            # A temporary capture failure must not throw away an active reward.
            pass

    def _scan(self, origin: str, triggered_at=None, *, allow_empty=False,
              frame=None, visual_confirmed=False) -> bool:
        self._selection_menu_visible = False
        scan_start = self.now()
        from relic_scanner import recognize_rewards_adaptive, locate_tesseract
        try:
            locate_tesseract()
            catalog = self.catalog_getter()
            if not catalog:
                return False
            if frame is None:
                grab = self.capture
                if grab is None:
                    from PIL import ImageGrab
                    grab = lambda: ImageGrab.grab(all_screens=False)
                frame = grab()
            # A log signal can arrive while the relic selection menu is up;
            # skip the UI entirely instead of emitting an unreadable overlay.
            if origin == 'log' and self.scene_guard(frame):
                self._selection_menu_visible = True
                return False
            if visual_confirmed:
                # A visible four-reward row is sufficient to display the
                # waiting overlay while OCR and WFM matching finish.
                self.events.put(('relic_auto_started', origin))
            matches = (self.recognize(frame, catalog, self.roi_getter(), origin)
                       if self.recognize else
                       recognize_rewards_adaptive(frame, catalog, self.roi_getter(),
                                                  allow_fallback=(origin == 'log')))
            confirmed = should_display(matches, source=origin)
            if not confirmed and not visual_confirmed and not (origin == 'log' and allow_empty):
                return False
            if origin == 'screen' and not visual_confirmed:
                if self.scene_guard(frame):
                    self._selection_menu_visible = True
                    return False
                if not self.screen_guard(frame):
                    # A countdown alone does not distinguish reward selection
                    # from the earlier relic-choosing phase.
                    return False
            if visual_confirmed:
                # The user may have picked a reward while OCR was running.
                # Discard the old OCR result rather than showing it over the
                # next menu; the pending banner closes immediately.
                try:
                    from relic_scanner import reward_divider_bounds, reward_countdown_pixels
                    from PIL import ImageGrab
                    latest = (self.capture() if self.capture is not None else
                              ImageGrab.grab(all_screens=False))
                    if (reward_divider_bounds(latest) is None or
                            not reward_countdown_pixels(latest)):
                        self.events.put(('relic_auto_closed', 'selection_finished_during_ocr'))
                        return False
                except Exception:
                    pass
            # Arm fast scene-exit checks only when the gold title band exists;
            # weak OCR palettes keep the conservative scene/countdown guards.
            caption_visible = visual_confirmed
            if self.recognize is None and not visual_confirmed:
                try:
                    from relic_scanner import reward_caption_band
                    caption_visible = reward_caption_band(frame) is not None
                except (ValueError, AttributeError):
                    pass
            # The screenshot is local and short-lived, never persisted or sent.
            del frame
            signature = RewardSignature.from_matches(matches)
            now = self.now()
            # Don't show the same 4 items repeatedly while the reward screen stays up.
            if origin != 'log' and not visual_confirmed and signature == self._last_signature and now-self._last_success < 24:
                return False
            if origin == 'log' and signature == self._last_signature and now-self._last_success < 8:
                return False
            self._last_signature = signature
            self._last_success = now
            self._mark_reward()
            self._caption_seen = caption_visible
            self.events.put(('relic_auto_detected', (catalog, matches, origin, round((self.now()-scan_start)*1000),
                                                     round((self.now()-triggered_at)*1000) if triggered_at is not None else None)))
            return True
        except Exception as exc:
            # Non-sensitive errors only. No screenshots or log contents attached.
            self.events.put(('relic_auto_error', f'Авто-распознавание: {type(exc).__name__}: {exc}'))
            if visual_confirmed:
                self._mark_reward()
                self._caption_seen = True
                self.events.put(('relic_auto_unreadable', 'screen'))
            return False

    def _run(self):
        # Attach at EOF immediately to ignore old events from earlier sessions.
        self.tail.check()
        while not self._stop.wait(.35):
            log_trigger = self.tail.check()
            if not self.foreground():
                self._close_reward('game_unfocused')
                self._report_status('waiting_game')
                continue
            self._report_status('watching')
            if self._reward_active:
                self._watch_reward_exit()
                continue
            if log_trigger:
                self._report_status('log_signal')
                signal_seen = self.now()
                # Let Warframe finish drawing the selection interface.
                if self._stop.wait(.55):
                    break
                if self._scan('log', triggered_at=signal_seen):
                    self._next_visual = self.now()+16
                    continue
                if self._selection_menu_visible:
                    continue  # Explicitly not the reward result screen.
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
                    if self._selection_menu_visible:
                        break  # Never show the unreadable overlay in this menu.
                    if attempt == 1:
                        # Even a failed OCR runtime must not silently discard
                        # an EE.log-confirmed reward selection screen.
                        self._mark_reward()
                        self.events.put(('relic_auto_unreadable', None))
                        self._next_visual = self.now()+16
            elif self.screen_fallback_getter() and self.now() >= self._next_visual:
                self._next_visual = self.now() + .9
                if self.now() - self._last_success < 14:
                    continue  # Overlay may obscure the capture area.
                # Checking four horizontal reward dividers plus countdown
                # pixels avoids expensive OCR on every gameplay frame and
                # makes the overlay appear before selecting a reward.
                try:
                    from PIL import ImageGrab
                    from relic_scanner import reward_divider_bounds, reward_countdown_pixels
                    frame = (self.capture() if self.capture is not None else
                             ImageGrab.grab(all_screens=False))
                    ready = (reward_divider_bounds(frame) is not None and
                             reward_countdown_pixels(frame))
                except Exception:
                    ready = False
                if ready and self._scan('screen', frame=frame, visual_confirmed=True):
                    self._next_visual = self.now()+16
