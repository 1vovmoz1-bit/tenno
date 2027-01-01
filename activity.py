"""Read-only Warframe Market in-game whisper watcher and local PC availability advisor.

No Warframe process injection, credential access, marketplace writes, or log uploads.
"""
from __future__ import annotations

import ctypes
import os
import re
import sys
import time
from dataclasses import dataclass, field, replace
from hashlib import sha256
from pathlib import Path

from trade_center import TradeDetector

EE_LOG = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'Warframe' / 'EE.log'
# Only a received WFM-tagged whisper is a trade event. A new F* tab alone
# proves nothing: friends, manual tabs and outgoing DMs must stay silent.
TAB_PATTERN = re.compile(r'ChatRedux::AddTab:\s*Adding tab with channel name:\s*F([^\s]+)\s+to index\b', re.I)
VALID_USER = re.compile(r'^[A-Za-z0-9_.#-]{2,40}$')
OUTGOING_PATTERN = re.compile(r'\bIRC\s+out:\s*PRIVMSG\s+([^\s:]+)\s*:', re.I)
EXCLUDE = {'region', 'recruiting', 'trade', 'clan', 'alliance', 'squad', 'general',
           'friends', 'private', 'global', 'council', 'relay'}
GAME_NAMES = {'warframe.x64.exe', 'warframe.exe'}


def normalize_chat_exclusions(names) -> list[str]:
    """Validate player names without recording messages or exposing contacts.

    The game log does not provide a trustworthy friends roster. Exclusions are
    strictly opt-in and stored locally. Keep the first spelling of each name.
    """
    if not isinstance(names, (list, tuple, set)):
        return []
    accepted: dict[str, str] = {}
    for value in names:
        if not isinstance(value, str):
            continue
        name = value.strip()
        if VALID_USER.fullmatch(name) and name.casefold() not in EXCLUDE:
            accepted.setdefault(name.casefold(), name)
        if len(accepted) >= 1000:
            break
    return sorted(accepted.values(), key=str.casefold)


def parse_outgoing_whisper(line: str) -> str | None:
    """Return only the recipient of an outgoing whisper; discard its text."""
    match = OUTGOING_PATTERN.search(line)
    if not match:
        return None
    name = match.group(1)
    if not VALID_USER.fullmatch(name) or name.lower() in EXCLUDE:
        return None
    return name


def parse_chat_tab(line: str) -> str | None:
    """Return username of a newly created DM tab (not proof of receiving a DM)."""
    match = TAB_PATTERN.search(line)
    if not match:
        return None
    name = match.group(1).strip()
    if not VALID_USER.fullmatch(name) or name.lower() in EXCLUDE:
        return None
    return name


@dataclass(frozen=True)
class MarketWhisper:
    """A newly received warframe.market trade whisper; no raw chat is persisted."""
    sender: str
    item: str | None = None
    price: int | None = None  # per unit, never an unlabelled multi-item total
    quantity: int | None = None
    intent: str | None = None
    rank: int | None = None
    charges: int | None = None
    subtype: str | None = None
    event_id: str = field(default="", compare=False)


# The exact signature also used by FrameForge. A recipient alone cannot be
# treated as an incoming message: outgoing IRC lines contain trade text too.
WFM_MARKER = '(warframe.market)'
FROM_PATTERN = re.compile(r'@From\s+\[?([A-Za-z0-9_.#-]{2,40})\]?[\ue000-\uf8ff]*\s*(?:\[[^\]\n]{1,24}\]\s*)?:', re.I)
IRC_FROM = re.compile(r'\bIRC\s+in:\s*\[?([A-Za-z0-9_.#-]{2,40})\]?\s*:', re.I)
OUTBOUND = re.compile(r'\bIRC\s+out:|@To\s|ChatRedux::AddTab:', re.I)
TRADE_DETAILS = re.compile(
    r'\b(?:want\s+to|хочу)\s+(buy|sell|купить|продать)\s*:?\s*(.+?)\s+'
    r'(?:for|за)\s+(\d{1,7})\s+(?:platinum|платин[ыуа]?)\b'
    r'(\s+(?:each|per unit|за\s+(?:шт(?:уку)?|единицу|каждую))\b)?', re.I)
COUNT = re.compile(r'^(?:(\d{1,4})\s*[xх×]|[xх×]\s*(\d{1,4})|(\d{1,4})\s*шт\.?)\s+'
                   r'|\s+(?:[xх×]\s*(\d{1,4})|(\d{1,4})\s*шт\.?)$', re.I)
VARIANT = re.compile(r'\s*\((?:(rank|ранг|r|charges|заряды)\s*:?\s*(\d{1,2})'
                     r'|(?:subtype|вариант)\s*:\s*([^()]{1,48}))\)$', re.I)


def _offer(sender, details):
    intent, name, price, each = details.groups()
    name = ' '.join(name.split()).strip('"\'')
    count = COUNT.search(name)
    if not count and each:
        count = re.match(r'^(\d{1,4})\s+', name)
    quantity = None
    if count:
        quantity = int(next(value for value in count.groups() if value))
        name = (name[:count.start()] + name[count.end():]).strip()
    fields = {}
    name = name.strip('"\'[]')
    while variant := VARIANT.search(name):
        label, number, subtype = variant.groups()
        key = ('subtype' if subtype else 'charges' if label.casefold() in ('charges', 'заряды') else 'rank')
        if key in fields:
            return MarketWhisper(sender)
        fields[key] = subtype.strip() if subtype else int(number)
        name = name[:variant.start()].strip('"\'[] ')
    # No quantity in the template is not proof of a single copy.
    unit = int(price) if each or quantity in (None, 1) else None
    return MarketWhisper(sender, name if 0 < len(name) <= 140 else None, unit, quantity,
                         'buy' if intent.casefold() in ('buy', 'купить') else 'sell', **fields)


def parse_wfm_whisper(line: str) -> MarketWhisper | None:
    """Accept ONLY incoming, signed WFM trade whispers in a single log line.

    The marker is the FrameForge discriminator. The sender must be explicit:
    omitting the sender would make own outbound offers indistinguishable. Item
    and price are optional because localized/changed WFM templates can differ.
    """
    lowered = line.casefold()
    if WFM_MARKER not in lowered or OUTBOUND.search(line):
        return None
    match = FROM_PATTERN.search(line) or IRC_FROM.search(line)
    if match is None or len(re.findall(r'@From\s|\bIRC\s+in:', line, re.I)) != 1:
        return None
    sender = match.group(1)
    if not VALID_USER.fullmatch(sender) or sender.casefold() in EXCLUDE:
        return None
    # Parse only the actual message body, never fields from another log entry.
    body = line[match.end():]
    if WFM_MARKER not in body.casefold():
        return None
    details = TRADE_DETAILS.search(body[:body.casefold().index(WFM_MARKER)])
    if not details:
        return MarketWhisper(sender)
    return _offer(sender, details)


class ChatLogTail:
    """Observe received signed trade whispers and confirmed trades from EE.log.

    Reads only appended bytes and reports high-level health counters. Does not
    save message text. On a missing/malformed source it reports a diagnosis
    instead of silently claiming that no buyers have written.
    """

    ALERT_COOLDOWN_SECONDS = 12.0

    def __init__(self, path: Path = EE_LOG, now=time.monotonic):
        self.path = Path(path)
        self.now = now
        self.inode = None
        self.position = None
        self.partial = b''
        self.last_alert: dict[tuple, float] = {}
        self.trade_detector = TradeDetector(clock=now)
        self.last_status = 'Проверка EE.log ещё не выполнялась'
        self.lines_seen = 0
        self.signed_lines = 0
        self.market_lines = 0
        self.notifications_seen = 0
        self._pending_from = ''
        self._last_check = 0.0

    def status(self) -> dict:
        """Privacy-safe diagnostics for an in-app status label."""
        return {'path': str(self.path), 'state': self.last_status,
                'lines': self.lines_seen, 'signed': self.signed_lines,
                'market': self.market_lines, 'detected': self.notifications_seen,
                'exists': self.path.is_file()}

    def _reset(self):
        self.partial = b''
        self._pending_from = ''
        self.last_alert.clear()
        self.trade_detector.reset()

    @staticmethod
    def _log_entry_start(text: str) -> bool:
        """New log entries must not inherit a previous sender."""
        return bool(re.match(r'^\s*(?:\d+(?:\.\d+)?\s+|\[\d{2}:\d{2}:\d{2}|\bIRC\s+(?:out|in):|@(?:From|To)\b)',text,re.I))

    def _find_whisper(self, line: str) -> MarketWhisper | None:
        if OUTBOUND.search(line):
            self._pending_from = ''
            return None
        if FROM_PATTERN.search(line) or IRC_FROM.search(line):
            self.signed_lines += 1
            self._pending_from = line.strip()[:1400]
        elif self._pending_from and not self._log_entry_start(line):
            self._pending_from = (self._pending_from + ' ' + line.strip())[:1400]
        else:
            self._pending_from = ''
        if WFM_MARKER in line.casefold():
            self.market_lines += 1
        if not self._pending_from or WFM_MARKER not in self._pending_from.casefold():
            return None
        result = parse_wfm_whisper(self._pending_from)
        self._pending_from = ''
        return result

    def poll(self, *, enabled: bool = True, ignored_users=()):
        """Return incoming WFM messages and completed in-game trades."""
        self._last_check = self.now()
        try:
            st = self.path.stat()
        except (OSError, ValueError):
            self.inode = self.position = None
            self.last_status = 'EE.log не найден — проверь запуск Warframe и путь журнала'
            self._reset()
            return [], []
        identity = (st.st_dev, st.st_ino)
        if self.position is None or self.inode != identity or st.st_size < self.position:
            self.position = st.st_size  # No replay of old messages.
            self.inode = identity
            self._reset()
            self.last_status = 'EE.log найден, ожидаю новые записи'
            return [], []
        chunk = b''
        if st.st_size > self.position:
            try:
                with self.path.open('rb') as fh:
                    fh.seek(self.position)
                    chunk = fh.read(1_000_000)
                    self.position = fh.tell()
            except OSError:
                self.last_status = 'EE.log недоступен для чтения'
                return [], []
        data = self.partial + chunk
        *rows, self.partial = data.split(b'\n')
        self.partial = self.partial[-10000:]
        if not enabled:
            self._reset()
            return [], []
        return self.feed_rows(rows, identity, self.position - len(data))

    def feed_rows(self, rows, identity, offset):
        current = self.now()
        alerts = []
        trades = []
        for row in rows:
            offset += len(row) + 1
            line = row.decode('utf-8', errors='replace').strip('\r')
            self.lines_seen += 1
            completed = self.trade_detector.feed(line, source_position=(identity, offset))
            if completed is not None:
                # The offer token repeats for identical purchases. Anchor the
                # primary event to the success line, even across split reads.
                key = f'{identity}:{offset}:{completed.token}:'.encode() + row
                trades.append(replace(completed, event_id=sha256(key).hexdigest()))
            whisper = self._find_whisper(line)
            if whisper is None:
                continue
            key = (whisper.sender.casefold(),
                   whisper.item.casefold() if whisper.item else None, whisper.price,
                   whisper.intent, whisper.quantity, whisper.rank, whisper.charges, whisper.subtype)
            if current - self.last_alert.get(key, float('-inf')) < self.ALERT_COOLDOWN_SECONDS:
                continue
            self.last_alert[key] = current
            self.notifications_seen += 1
            # The same log offset is a replay, a later identical purchase is not.
            event_id = sha256(f'{identity}:{offset}:'.encode() + row).hexdigest()
            alerts.append(replace(whisper, event_id=event_id))
        if len(self.last_alert) > 600:
            self.last_alert = {key: stamp for key, stamp in self.last_alert.items()
                               if current - stamp <= self.ALERT_COOLDOWN_SECONDS}
        if alerts:
            self.last_status = f'Найдено торговых обращений: {self.notifications_seen}'
        elif rows:
            self.last_status = ('EE.log читается, но сообщений WFM пока нет'
                                if self.market_lines == 0 else
                                'Метка WFM есть; проверь формат входящих строк @From')
        return alerts, trades

    def check(self, *, enabled: bool = True, ignored_users=()) -> list[MarketWhisper]:
        whispers, _ = self.poll(enabled=enabled, ignored_users=ignored_users)
        return whispers


def windows_idle_seconds() -> float | None:
    """User inactivity (Windows-only), without inspecting keystrokes."""
    if sys.platform != 'win32':
        return None
    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [('cbSize', ctypes.c_uint), ('dwTime', ctypes.c_uint)]
    info = LASTINPUTINFO()
    info.cbSize = ctypes.sizeof(info)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
        return None
    # dwTime rolls over at 2^32; GetTickCount64's lower 32 bits align.
    tick = ctypes.windll.kernel32.GetTickCount64()
    return ((tick & 0xFFFFFFFF) - info.dwTime & 0xFFFFFFFF) / 1000.0


def warframe_running() -> bool | None:
    """True only for the running game client, not its launcher."""
    if sys.platform != 'win32':
        return None
    try:
        import psutil
        return any((p.info['name'] or '').lower() in GAME_NAMES
                   for p in psutil.process_iter(['name']))
    except (ImportError, OSError):
        return None


def desired_market_status(running: bool | None, idle_s: float | None, max_idle_min: int = 10) -> str:
    """Advisory only. This is NOT a Warframe Market account status update."""
    if running is None or idle_s is None:
        return 'unknown'
    if running and idle_s < max_idle_min * 60:
        return 'ingame'
    return 'invisible'


def native_toast(title: str, message: str) -> bool:
    """Try genuine Windows toast, with no dependence on WFM credentials."""
    if sys.platform != 'win32':
        return False
    try:
        from winotify import Notification
        Notification(app_id='TENNO TRADE', title=title, msg=message, duration='short').show()
        return True
    except Exception:
        return False
