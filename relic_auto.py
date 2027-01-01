"""Automatic, read-only relic reward trigger.

Observes new lines in Warframe's EE.log with ordinary read-only file access.
Does not inject, read game memory, modify files, send input, or access credentials.
Visual fallback uses the foreground Warframe client area.
"""
from __future__ import annotations

from dataclasses import dataclass
import ctypes
from contextlib import contextmanager
import queue
import threading
import uuid
import os
from pathlib import Path
import re
import time

DEFAULT_LOG_PATH = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'Warframe' / 'EE.log'
REWARDS_MESSAGE = re.compile(r'\b(?:Got rewards|Pause countdown done)\b', re.IGNORECASE)
GOT_REWARDS_MESSAGE = re.compile(r'\bGot rewards\b', re.IGNORECASE)
GAME_EXECUTABLES = {'warframe.x64.exe', 'warframe.exe'}
# Pillow may allocate a desktop-sized native surface even for a tiny bbox.
# A late OCR result check and the independent exit observer must not run those
# native captures concurrently. This lock does NOT cover OCR/image processing.
_SCREEN_CAPTURE_LOCK = threading.Lock()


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


def _warframe_hwnd(user32):
    import psutil
    from ctypes import wintypes
    user32.GetForegroundWindow.argtypes = []
    user32.GetForegroundWindow.restype = wintypes.HWND
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    pid = wintypes.DWORD()
    if not user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid)):
        return None
    return hwnd if psutil.Process(pid.value).name().casefold() in GAME_EXECUTABLES else None


@contextmanager
def _physical_coordinates(user32):
    # DPI awareness is thread-local. Never change the Electron process or the
    # caller's coordinate system after measuring / capturing the game window.
    change = user32.SetThreadDpiAwarenessContext
    change.argtypes = [ctypes.c_void_p]
    change.restype = ctypes.c_void_p
    previous = change(-4) or change(-3)  # PER_MONITOR_AWARE_V2 / V1
    if not previous:
        raise OSError('Не удалось получить физические координаты окна')
    try:
        yield
    finally:
        change(previous)


def _client_rect(user32, hwnd):
    from ctypes import wintypes
    user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
    rect, origin = wintypes.RECT(), wintypes.POINT()
    if not user32.GetClientRect(hwnd, ctypes.byref(rect)) or not user32.ClientToScreen(hwnd, ctypes.byref(origin)):
        return None
    if rect.right <= 0 or rect.bottom <= 0:
        return None
    return dict(x=origin.x, y=origin.y, width=rect.right, height=rect.bottom)


def warframe_client_bounds():
    """Physical desktop pixels, including negative secondary monitor origins."""
    if os.name != 'nt':
        return None
    try:
        user32 = ctypes.windll.user32
        hwnd = _warframe_hwnd(user32)
        if hwnd:
            with _physical_coordinates(user32):
                return _client_rect(user32, hwnd)
    except Exception:  # Window closed, inaccessible process or unsupported OS.
        return None
    return None


def is_warframe_foreground() -> bool:
    return warframe_client_bounds() is not None


def capture_warframe_client(region_for_size=None, *, expected_client=None):
    """Capture a full client frame or a guard-only client-relative region.

    Pillow may allocate a full desktop surface internally on Windows; the
    returned image, however, contains only this bbox. The same DPI and bounds
    checks apply to both captures, including negative desktop origins.
    """
    from PIL import ImageGrab
    with _SCREEN_CAPTURE_LOCK:
        bounds = warframe_client_bounds()
        if not bounds:
            raise RuntimeError('Для сканирования открой окно Warframe')
        if expected_client is not None and bounds != expected_client:
            raise RuntimeError('Окно Warframe переместилось или потеряло фокус')
        x, y = bounds['x'], bounds['y']
        w, h = bounds['width'], bounds['height']
        region = region_for_size((w, h)) if region_for_size is not None else (0, 0, w, h)
        if region is None:
            return None
        left, top, right, bottom = region
        if not (0 <= left < right <= w and 0 <= top < bottom <= h):
            raise ValueError('Некорректная область захвата')
        with _physical_coordinates(ctypes.windll.user32):
            frame = ImageGrab.grab(bbox=(x+left, y+top, x+right, y+bottom), all_screens=True)
        if frame.size != (right-left, bottom-top) or bounds != warframe_client_bounds():
            raise RuntimeError('Окно Warframe переместилось или потеряло фокус')
        frame.info['warframe_client'] = bounds
        if region_for_size is not None:
            frame.info['warframe_roi'] = region
        else:
            frame.info.pop('warframe_roi', None)
        return frame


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
    from relic_scanner import locate_tesseract, ocr_process_slot

    w, h = image.size
    if w < 400 or h < 400:
        return False
    # Warframe's selection countdown in the observed reward screens is about
    # 830 px above the lower edge. Reject out-of-viewport regions instead of
    # interpreting inventory counts or item levels as timers.
    # Supported 1080p / 1440p reward HUD uses a top-center timer.
    # Retain the old bottom-relative region on historical narrow test captures.
    if getattr(image, 'info', {}).get('reward_layout') or (w >= 1800 and h >= 1000):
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
    with ocr_process_slot():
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
    size = getattr(image, 'size', None)
    if not size:
        return False
    from PIL import Image, ImageEnhance, ImageOps
    import pytesseract
    from relic_scanner import locate_tesseract, ocr_process_slot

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
    gray.thumbnail((780, 300))
    header = ImageOps.grayscale(image.crop((0, 0, round(w*.42), round(h*.14))))
    header.thumbnail((600, 125))
    combined = Image.new('L', (max(gray.width, header.width), gray.height+header.height+12))
    combined.paste(gray)
    combined.paste(header, (0, gray.height+12))
    pytesseract.pytesseract.tesseract_cmd = locate_tesseract()
    try:
        with ocr_process_slot():
            detected = pytesseract.image_to_string(
                combined, lang='rus+eng', config='--psm 11', timeout=1.8)
    except (pytesseract.TesseractError, RuntimeError) as exc:
        raise RuntimeError('OCR не смог проверить экран выбора наград') from exc
    caption = ' '.join(detected.casefold().replace('ё', 'е').split())
    return bool(re.search(
        r'возможн\w*.{0,24}наград|выбор.{0,16}процесс|'
        r'possible.{0,20}rewards|selection.{0,20}progress|'
        r'choosing.{0,20}progress|\b(?:арсенал|arsenal|модификация|mod station|моды|mods)\b', caption))


@dataclass(frozen=True)
class RewardSignature:
    slugs: tuple[str, ...]

    @classmethod
    def from_matches(cls, matches):
        return cls(tuple(m.slug or '' for m in matches))


class RelicAutoMonitor:
    """Background observer. UI receives events; worker never touches Tk widgets.

    Capture and overlay anchors share physical Warframe client coordinates.
    """
    def __init__(self, events: queue.Queue, *, catalog_getter, roi_getter,
                 foreground=is_warframe_foreground, log_path=DEFAULT_LOG_PATH,
                 screen_fallback_getter=lambda: True,
                 capture=None, capture_region=None, recognize=None, screen_guard=reward_timer_visible,
                 scene_guard=relic_selection_menu_visible, now=time.monotonic,
                 structured_events=False, event_driven=False):
        self.events = events
        self.catalog_getter = catalog_getter
        self.roi_getter = roi_getter
        self.foreground = foreground
        self.screen_fallback_getter = screen_fallback_getter
        self.capture = capture or capture_warframe_client
        # Older callers/tests can inject full frames without a new signature.
        # The production capture supports a bbox with the same focus checks.
        self.capture_region = capture_region
        self._regions_disabled = False
        self.structured_events = structured_events
        self._state_lock = threading.RLock()
        self._scan_lock = threading.Lock()
        self._opening = None
        self._caption_shape = ()
        self._last_result = None
        self.recognize = recognize
        self.screen_guard = screen_guard
        self.scene_guard = scene_guard
        self._selection_menu_visible = False
        self._visual_refusal = 'reward_geometry_missing'
        self.now = now
        self.event_driven = event_driven
        self._signal_epoch = 0
        self._signal_at = None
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
        # A Tesseract subprocess may still be finishing. Invalidate its opening
        # synchronously; its completion can no longer publish to the queue.
        self._stop.set()
        with self._state_lock:
            self._signal_epoch += 1
            self._signal_at = None
            self._close_reward('monitor_stopped')

    def _mark_reward(self):
        self._reward_active = True
        self._reward_since = self.now()
        self._next_exit_poll = self.now() + .9
        self._reward_timer_seen = False
        self._timer_misses = 0
        self._caption_seen = False
        self._caption_misses = 0

    def _close_reward(self, reason, opening_id=None):
        with self._state_lock:
            if not self._reward_active or (opening_id and (self._opening or {}).get('opening_id') != opening_id):
                return
            self._reward_active = False
            self._next_visual = self.now()
            payload = reason
            if self.structured_events:
                payload = {**self._opening, 'phase':'closed', 'reason':reason,
                           'visible_ms':round((self.now()-self._reward_since)*1000)}
            self.events.put(('relic_auto_closed', payload))
            self._opening = None
            self._caption_shape = ()
            self._last_result = None

    @staticmethod
    def _geometry(frame, layout):
        from relic_scanner import reward_frame_coordinates
        w, h, _, _ = reward_frame_coordinates(frame)
        client = frame.info.get('warframe_client', dict(x=0, y=0, width=w, height=h))
        return {'client':client, 'slots':[
            {'slot':i, 'x':round((left+right)/2), 'y':layout[2]+round(h*.022)}
            for i, (left, right) in enumerate(layout[3])]}

    @staticmethod
    def _caption_ink(frame, layout):
        # A compact, in-memory mask of title strokes helps distinguish a new
        # opening with identical physical coordinates during a slow OCR pass.
        # Avoid hashing artwork, nicknames, selection highlights and timers.
        from relic_scanner import reward_frame_coordinates
        _, h, dx, dy = reward_frame_coordinates(frame)
        rgb = (frame if frame.mode == 'RGB' else frame.convert('RGB')).load()
        marks = []
        baseline = layout[2]
        for left, right in layout[3]:
            bits = 0
            for row in range(16):
                y = baseline - round(h * (.011 + row*.004))
                for col in range(44):
                    x = left + round((right-left) * (.02 + col*.022))
                    r, g, b = rgb[x-dx,y-dy]
                    bits = (bits << 1) | (r > 95 and g > 75 and r > g*1.05 and g > b*1.12)
            marks.append(bits)
        return tuple(marks)

    def _capture_guard(self, region):
        provider = self.capture_region
        if provider is None and self.capture is capture_warframe_client and not self._regions_disabled:
            provider = self.capture
        if provider is not None:
            try:
                return provider(region)
            except NotImplementedError:
                # A capture provider without region support retains the old
                # full-frame guards. A stale/failed capture is NEVER retried
                # by grabbing a potentially unrelated foreground window.
                self.capture_region = None
                self._regions_disabled = True
        return self.capture()

    def _still_visible(self, opening):
        from relic_scanner import reward_countdown_pixels, reward_divider_bounds, reward_observation_box
        if not self.foreground():
            return False
        frame = self._capture_guard(reward_observation_box)
        if frame is None or not reward_countdown_pixels(frame):
            return False
        layout = reward_divider_bounds(frame)
        if not layout:
            return False
        current = self._geometry(frame, layout)
        previous = opening['geometry']
        with self._state_lock:
            if self._opening is not opening:
                return False
            before = self._caption_shape
        after = self._caption_ink(frame, layout)
        if any(min(a.bit_count(), b.bit_count()) >= 8 and
               (a & b).bit_count() < .28 * (a | b).bit_count()
               for a, b in zip(before, after)):
            return False
        return (current['client'] == previous['client'] and
                len(current['slots']) == len(previous['slots']) and
                all(abs(a['x']-b['x']) <= 5 and abs(a['y']-b['y']) <= 5
                    for a,b in zip(current['slots'], previous['slots'])))

    def _observe_opening(self, opening):
        """Independent of OCR/network, including a one-shot manual scan."""
        missed = 0
        while not self._stop.wait(.28):
            with self._state_lock:
                if self._opening is not opening:
                    return
            try:
                if not self.foreground():
                    self._close_reward('game_unfocused', opening['opening_id'])
                    return
                visible = self._still_visible(opening)
            except Exception:
                visible = False
            missed = 0 if visible else missed + 1
            if missed >= 2:
                self._close_reward('reward_screen_disappeared', opening['opening_id'])
                return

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
            if self._caption_seen:
                from relic_scanner import reward_divider_bounds, reward_countdown_pixels, reward_observation_box
                frame = self._capture_guard(reward_observation_box)
                if frame is None or reward_divider_bounds(frame) is None or not reward_countdown_pixels(frame):
                    self._caption_misses += 1
                    if self._caption_misses >= 2:
                        self._close_reward('reward_captions_disappeared')
                else:
                    self._caption_misses = 0
                # Fast screenshot-only check avoids OCR every frame while the
                # four reward captions remain visible. Unknown scales still
                # use the slower scene/countdown guards below.
                return
            frame = self.capture()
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

    def scan_manual(self):
        """Manual hotkey uses the same capture, guards, slot OCR and exit observer."""
        result = self._scan('manual')
        if isinstance(result, dict):
            return result
        raise RuntimeError('Экран выбора наград Warframe не обнаружен')

    def _scan(self, origin: str, triggered_at=None, *, allow_empty=False,
              frame=None, visual_confirmed=False):
        if not self._scan_lock.acquire(blocking=False):
            # A manual hotkey may arrive during automatic OCR. Its existing
            # opening already owns the event stream and the eventual result.
            if origin == 'manual' and self.structured_events:
                with self._state_lock:
                    return self._last_result or dict(self._opening or {}, phase='pending', matches=[])
            return False
        try:
            if self.structured_events:
                with self._state_lock:
                    if self._reward_active:
                        return self._last_result or dict(self._opening or {}, phase='pending', matches=[])
            return self._recognize_opening(origin, triggered_at, allow_empty, frame, visual_confirmed)
        finally:
            self._scan_lock.release()

    def _recognize_opening(self, origin, triggered_at, allow_empty, frame, visual_confirmed):
        from relic_scanner import (recognize_rewards_adaptive, recognize_reward_slots,
                                   verify_ocr_runtime, reward_divider_bounds, reward_countdown_pixels,
                                   reward_observation_box)
        self._selection_menu_visible = False
        start = self.now()
        opening = {'opening_id':uuid.uuid4().hex, 'origin':origin, 'phase':'pending'}
        if origin == 'log':
            opening['signal'] = self.tail.last_signal_type
        def elapsed(t):
            return round((self.now()-t)*1000)
        def reject(reason):
            if self.structured_events and (origin != 'screen' or visual_confirmed):
                self.events.put(('relic_auto_rejected', {**opening, 'phase':'rejected', 'reason':reason,
                                                         'scan_ms':elapsed(start)}))
            return False
        try:
            catalog = self.catalog_getter()
            if not catalog:
                if origin == 'manual':
                    raise RuntimeError('Для OCR нужен каталог WFM')
                return reject('catalog_unavailable')
            if frame is None:
                frame = self.capture()
            opening['capture_ms'] = frame.info.get('capture_ms', elapsed(start)) if hasattr(frame,'info') else 0
            layout = None
            if self.structured_events:
                if not self.foreground():
                    return reject('game_unfocused')
                layout = frame.info.get('reward_layout')
                if layout is None and reward_countdown_pixels(frame):
                    layout = reward_divider_bounds(frame)
                if layout is None:
                    return reject('reward_geometry_missing')
                visual_confirmed = True
                opening['geometry'] = self._geometry(frame, layout)
                if 'signal_ms' in frame.info:
                    opening['signal_ms'] = frame.info['signal_ms']
                if self.recognize is None:
                    verify_ocr_runtime()
            if (origin == 'log' or self.structured_events) and self.scene_guard(frame):
                self._selection_menu_visible = True
                return reject('relic_selection_menu')
            if self.structured_events and origin == 'screen' and len(layout[3]) == 1 and not self.screen_guard(frame):
                return reject('countdown_unconfirmed')
            opening['guard_ms'] = elapsed(start)
            if visual_confirmed and self.capture is capture_warframe_client:
                # The scene guard can take a moment. Do not start an overlay
                # anchored to an older client position if focus/size has changed.
                expected = frame.info.get('warframe_client')
                if expected is not None and expected != warframe_client_bounds():
                    return reject('client_capture_failed')
            if visual_confirmed:
                with self._state_lock:
                    if self._stop.is_set():
                        return False
                    if self.event_driven and origin == 'log':
                        # A slow catalog read, capture or scene guard may outlive
                        # the original EE hint. Never start a new overlay then.
                        signal_at = frame.info.get('game_signal_at')
                        if (frame.info.get('game_epoch') != self._signal_epoch
                                or signal_at is None or not 0 <= self.now()-signal_at <= 2.8):
                            return False
                    self._mark_reward()
                    self._caption_seen = True
                    self._opening = opening
                    if self.structured_events:
                        self._caption_shape = self._caption_ink(frame, layout)
                    self.events.put(('relic_auto_started', opening if self.structured_events else origin))
                if self.structured_events:
                    threading.Thread(target=self._observe_opening, args=(opening,),
                                     name='TennoRewardExit', daemon=True).start()
            read_at = self.now()
            roi = self.roi_getter()
            if self.recognize:
                matches = self.recognize(frame, catalog, roi, origin)
            elif layout is not None:
                matches = recognize_reward_slots(frame, catalog, divider=layout, roi=roi)
            else:
                matches = recognize_rewards_adaptive(frame, catalog, roi)
            ocr_ms = elapsed(read_at)
            if not visual_confirmed:
                if not should_display(matches, source=origin) and not (origin == 'log' and allow_empty):
                    return False
                if origin == 'screen':
                    if self.scene_guard(frame):
                        self._selection_menu_visible = True
                        return False
                    if not self.screen_guard(frame):
                        return False
            elif self.structured_events:
                try:
                    visible = self._still_visible(opening)
                except Exception:
                    visible = False
                if not visible:
                    self._close_reward('selection_finished_during_ocr', opening['opening_id'])
                    return False
            else:
                latest = self._capture_guard(reward_observation_box)
                if latest is None or not reward_countdown_pixels(latest) or reward_divider_bounds(latest) is None:
                    self._close_reward('selection_finished_during_ocr')
                    return False
            detection_ms = elapsed(triggered_at if triggered_at is not None else start)
            with self._state_lock:
                if self._stop.is_set() or (visual_confirmed and self._opening is not opening):
                    return False
                if not visual_confirmed:
                    self._mark_reward()
                self._last_signature = RewardSignature.from_matches(matches)
                self._last_success = self.now()
                if self.structured_events:
                    count = sum(bool(m.slug or m.name) for m in matches)
                    result = {**opening, 'matches':matches, 'ocr_ms':ocr_ms,
                              'scan_ms':elapsed(start), 'detection_ms':detection_ms,
                              'detected_at_ms':round(time.time()*1000),
                              'phase':'complete' if count == len(matches) else 'partial' if count else 'unreadable'}
                    self._last_result = result
                    self.events.put(('relic_auto_detected', result))
                    return result
                self.events.put(('relic_auto_detected', (catalog, matches, origin, elapsed(start), detection_ms)))
                return True
        except Exception as exc:
            with self._state_lock:
                if self._stop.is_set():
                    return False
                message = str(exc) if isinstance(exc, RuntimeError) else 'Ошибка захвата или распознавания'
                self.events.put(('relic_auto_error', message[:180]))
                if self._opening is opening:
                    if self.structured_events:
                        failure = {**opening, 'phase':'unreadable', 'reason':'ocr_failed', 'scan_ms':elapsed(start)}
                        self.events.put(('relic_auto_unreadable', failure))
                    else:
                        self.events.put(('relic_auto_unreadable', origin))
                else:
                    reject('scan_failed')
            if origin == 'manual':
                raise RuntimeError(message) from exc
            return False

    def _visual_reward_frame(self):
        from relic_scanner import reward_divider_bounds, reward_countdown_pixels, reward_countdown_box
        try:
            before = self.now()
            frame = self._capture_guard(reward_countdown_box)
            capture_ms = (self.now()-before)*1000
            if frame is None or not reward_countdown_pixels(frame):
                self._visual_refusal = 'countdown_missing'
                return None
            if 'warframe_roi' in frame.info:
                # The narrow probe is only a trigger, never a reward opening.
                # Revalidate countdown & geometry on the ONE full frame used
                # by scene OCR and slot recognition. Do not retain both images.
                previous = frame.info['warframe_client']
                del frame
                if not self.foreground():
                    raise RuntimeError('Окно Warframe потеряло фокус')
                before = self.now()
                frame = self.capture(expected_client=previous) if self.capture is capture_warframe_client else self.capture()
                capture_ms += (self.now()-before)*1000
                if previous != frame.info.get('warframe_client'):
                    raise RuntimeError('Окно Warframe переместилось или потеряло фокус')
                if not reward_countdown_pixels(frame):
                    self._visual_refusal = 'countdown_missing'
                    return None
            frame.info['capture_ms'] = round(capture_ms)
            layout = reward_divider_bounds(frame)
            if layout:
                frame.info['reward_layout'] = layout
                return frame
            self._visual_refusal = 'reward_geometry_missing'
        except Exception:
            self._visual_refusal = 'client_capture_failed'
        return None

    def game_signal(self, opened):
        with self._state_lock:
            self._signal_epoch += 1
            self._signal_at = self.now() if opened else None
            self.tail.last_signal_type = 'got' if opened else None
            if not opened:
                self._close_reward('screen_closed')

    def _run(self):
        if not self.event_driven:
            self.tail.check()  # Attach at EOF.
        signal_seen = None
        while not self._stop.wait(.30):
            if self.event_driven:
                with self._state_lock:
                    if self._signal_at is not None:
                        signal_seen, self._signal_at = self._signal_at, None
                        epoch = self._signal_epoch
                    if signal_seen is None or epoch != self._signal_epoch or self.now()-signal_seen > 2.8:
                        signal_seen = None
                        continue
            elif self.tail.check():
                signal_seen = self.now()
            if not self.foreground():
                signal_seen = None
                self._close_reward('game_unfocused')
                self._report_status('waiting_game')
                continue
            self._report_status('log_signal' if signal_seen is not None else 'watching')
            if self._reward_active:
                signal_seen = None
                if not self.structured_events:
                    self._watch_reward_exit()
                continue
            if signal_seen is None and not self.screen_fallback_getter():
                continue
            if self.now() < self._next_visual and signal_seen is None:
                continue
            self._next_visual = self.now() + .30
            first_frame = self.now()
            frame = self._visual_reward_frame()
            if frame is not None:
                if self.event_driven:
                    if epoch != self._signal_epoch or not 0 <= self.now()-signal_seen <= 2.8:
                        signal_seen = None
                        continue
                    frame.info['game_epoch'] = epoch
                    frame.info['game_signal_at'] = signal_seen
                origin = 'log' if signal_seen is not None else 'screen'
                if signal_seen is not None:
                    frame.info['signal_ms'] = round((self.now()-signal_seen)*1000)
                try:
                    self._scan(origin, triggered_at=first_frame, frame=frame, visual_confirmed=True)
                finally:
                    # Do not keep a full screen alive while the monitor waits
                    # for the opening to close or for the next polling tick.
                    del frame
                signal_seen = None
            elif signal_seen is not None:
                if not self.structured_events:
                    self._scan('log', triggered_at=signal_seen)
                    signal_seen = None
                elif self.now()-signal_seen >= 2.5:
                    self.events.put(('relic_auto_rejected', {
                        'opening_id':uuid.uuid4().hex, 'origin':'log', 'signal':self.tail.last_signal_type,
                        'phase':'rejected', 'reason':self._visual_refusal,
                        'detection_ms':round((self.now()-signal_seen)*1000)}))
                    signal_seen = None
