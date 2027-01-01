"""One private EE.log cursor. Persist evidence and offsets, never raw lines or names."""
import hashlib
import json
import os
import re
import threading
import time
import uuid
from dataclasses import dataclass, replace
from enum import Enum
from pathlib import Path

from activity import ChatLogTail
from trade_center import is_trade_success, DIALOG


class Kind(str, Enum):
    LOGIN = 'login'
    LOGOUT = 'logout'
    START = 'start'
    END = 'end'
    TRADE_OPEN = 'trade_open'
    TRADE_CLOSE = 'trade_close'
    TRADE = 'trade'
    TRADE_UNKNOWN = 'trade_unknown'
    WHISPER = 'whisper'
    SELECT = 'select'
    REWARDS = 'rewards'
    CLOSE = 'close'
    RIVEN = 'riven'
    REROLL = 'reroll'
    RESET = 'reset'
    BLUR = 'blur'


@dataclass(frozen=True)
class Event:
    kind: Kind
    session: str
    key: str
    detail: object = None


HEADER = re.compile(r'^(\d+(?:\.\d+)?)\s+(?:Script|Game|Sys|Net|Engine|Input) \[Info\]:\s*(.*)$')
MARKERS = {
    'Main Shutdown Initiated.': Kind.LOGOUT,
    'Trade.lua: DBG: HudVis 1': Kind.TRADE_OPEN,
    'Trade.lua: DBG: HudVis 0': Kind.TRADE_CLOSE,
    'ThemedProjectionManager.lua: LoadingCompleteEnd': Kind.SELECT,
    'ProjectionRewardChoice.lua: Got rewards': Kind.REWARDS,
    'Got rewards': Kind.REWARDS,
    'ProjectionRewardChoice.lua: Relic reward screen shut down': Kind.CLOSE,
    'OmegaRerollSelection.lua: Diorama setup': Kind.REROLL,
    'WM_ACTIVATEAPP 0': Kind.BLUR,
}
OPTIONS = {'missions': True, 'advice': True, 'riven': False, 'reroll': False}


class GameLog(ChatLogTail):
    def __init__(self, checkpoint, **kwargs):
        super().__init__(**kwargs)
        self.file = Path(checkpoint)
        self.lock = threading.RLock()
        self.options = OPTIONS.copy()
        self.history = []
        self.relics = []
        self.seen = []
        self.active = self.node = None
        self.session = uuid.uuid4().hex
        self.anchor = ''
        self.first = True
        self.dropping = False
        self.last_stat = None
        self._needs_save = False
        self._success_seen = False
        self.screen = None
        self.reward_tick = None
        self.hud = 0
        self.hud_at = None
        self.hud_level = None
        try:
            state = json.loads(self.file.read_text('utf8'))
            if not isinstance(state, dict):
                return
            for k in OPTIONS:
                if type(state.get(k)) is bool:
                    self.options[k] = state[k]
            self.relics = [r for r in state.get('relics', [])[-100:] if isinstance(r, dict)]
            self.history = [r for r in state['history'][-80:] if isinstance(r, dict)]
            self.seen = [s for s in state['seen'][-128:] if isinstance(s, str)]
            self.session = uuid.UUID(hex=state['session']).hex
            self.anchor = str(state['anchor'])
            self.inode = tuple(state['inode'])
            self.position = max(0, int(state['position']))
            if isinstance(state.get('active'), dict):
                self.active = state['active']
        except (OSError, KeyError, TypeError, ValueError, AttributeError, OverflowError):
            self.position = None

    def save(self):
        tmp = self.file.with_suffix('.tmp')
        self.file.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(dict(self.options, history=self.history, active=self.active, relics=self.relics,
            seen=self.seen, session=self.session, anchor=self.anchor, inode=self.inode,
            position=self.position)), 'utf8')
        os.replace(tmp, self.file)
        self._needs_save = False

    def relic_notes(self, args):
        # Independent manual declarations, never reservations or inventory deductions.
        from relic_contents import available_states, relic_name_ru, STATE_RU
        with self.lock:
            if args:
                tier, code, grade, action, key = (args.get(k) for k in ('tier','code','grade','action','key'))
                if (not all(isinstance(s,str) and 0 < len(s) <= 40 for s in (tier,code,grade,action,key))
                        or grade not in available_states(tier,code) or action not in ('selected','spent')
                        or not re.fullmatch(r'[0-9a-f-]{36}', key)):
                    raise ValueError('Проверь эру, код и улучшение реликвии')
                if not any(r.get('key') == key for r in self.relics):
                    old = self.relics
                    row = dict(key=key, action=action, observed=int(time.time()),
                               name=relic_name_ru(tier, code), grade=STATE_RU[grade])
                    self.relics = old[-99:]+[row]
                    try:
                        self.save()
                    except OSError:
                        self.relics = old
                        raise
            return self.relics[::-1]

    def settings(self, args):
        with self.lock:
            if args:
                if set(args) - OPTIONS.keys() or any(type(v) is not bool for v in args.values()):
                    raise ValueError('Некорректная настройка игровых событий')
                self.options.update(args)
                if not self.options['missions']:
                    self.active = self.node = None
                self.save()
            return dict(self.options, history=self.history[-20:][::-1], active=self.active)

    @staticmethod
    def signature(f, pos):
        f.seek(max(0, pos-128))
        return hashlib.sha256(f.read(min(128, pos))).hexdigest()

    def read_events(self, *, commit=True):
        with self.lock:
            try:
                st = self.path.stat()
            except OSError as exc:
                if isinstance(exc, FileNotFoundError):
                    self.first = False
                had_stream = self.last_stat is not None
                self.last_status = 'EE.log недоступен'
                self.last_stat = None
                self._reset()
                self._success_seen = False
                return [Event(Kind.RESET, self.session, self.session)] if had_stream else []
            stat = st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns
            events = []
            with self.path.open('rb') as f:
                st = os.fstat(f.fileno())
                identity = st.st_dev, st.st_ino
                pos = self.position
                # Windows can rewrite the same-sized log without changing its
                # exposed mtime. Check only the bounded 128-byte cursor anchor
                # before taking the unchanged-file fast path, never the full log.
                anchor = self.signature(f, pos) if pos is not None else None
                stat = st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns
                if self.last_stat == stat and anchor == self.anchor:
                    return []
                rotated = (pos is None or self.inode != identity or st.st_size < pos
                           or anchor != self.anchor)
                if rotated:
                    self._reset()
                    self._success_seen = False
                    self.active = self.node = self.screen = None
                    self.session = uuid.uuid4().hex
                    self.hud = 0
                    self.hud_at = self.hud_level = None
                    self.seen.clear()
                    self.dropping = False
                    events.append(Event(Kind.RESET, self.session, self.session))
                    pos = st.st_size if self.first else 0
                # A rotated/replaced file may contain a copied old log. Read
                # only mission boundaries from that initial chunk, never trades,
                # chat or screen actions. The RESET makes stock read-only until
                # a newer verified snapshot is accepted.
                recovering = (self.first and not rotated and pos < st.st_size) or (
                    rotated and not self.first and st.st_size > pos)
                if st.st_size-pos > 1_000_000:
                    recovering = False
                    pos = st.st_size
                    self.active = self.node = self.screen = None
                    self._reset()
                    self._success_seen = False
                    events.append(Event(Kind.RESET, self.session, self.session))
                self.first = False
                self.inode = identity
                f.seek(pos)
                data = f.read(max(0, st.st_size-pos))
                end = data.rfind(b'\n')+1
                if len(data)-end > 40000:
                    self.dropping = True
                    end = len(data)
                    data = b''
                    self._reset()
                    self._success_seen = False
                    events.append(Event(Kind.RESET, self.session, self.session))
                self.position = pos + end
                self.anchor = self.signature(f, self.position)
            for raw in data[:end].split(b'\n')[:-1]:
                start = pos
                pos += len(raw)+1
                if self.dropping or len(raw)>40000:
                    self.dropping = False
                    self._reset()
                    self._success_seen = False
                    events.append(Event(Kind.RESET, self.session, self.session))
                    continue
                line = raw.decode('utf8','replace').rstrip('\r')
                match = HEADER.fullmatch(line)
                if match:
                    event = self.classify(match[2], float(match[1]), raw)
                    if event:
                        events.append(event)
                if recovering:
                    continue
                if DIALOG.casefold() in line.casefold():
                    self._success_seen = False
                alerts, trades = self.feed_rows([raw], self.session, start)
                success = is_trade_success(line)
                if success and not trades and not self._success_seen:
                    # A success without a proven current offer means the
                    # inventory may be stale, but no amount or item is known.
                    events.append(Event(Kind.TRADE_UNKNOWN, self.session,
                                        hashlib.sha256(raw + str(start).encode()).hexdigest()))
                for kind, entries in ((Kind.WHISPER, alerts), (Kind.TRADE, trades)):
                    for entry in entries:
                        if kind == Kind.TRADE and match:
                            key = 'trade:' + hashlib.sha256(raw + entry.token.encode()).hexdigest()
                            if key in self.seen:
                                continue
                            self.seen = self.seen[-127:]+[key]
                            # Timestamps identify the physical success even if
                            # the line is duplicated at another offset.
                            entry = replace(entry, event_id=hashlib.sha256(
                                (self.session + key).encode()).hexdigest())
                        events.append(Event(kind, self.session, entry.event_id, entry))
                if success:
                    self._success_seen = True
            if recovering:
                # Restore mission boundaries only. Discard outdated screen triggers and chat.
                self.screen = self.hud_at = self.hud_level = None
                self.trade_detector.reset()
                # Rotation may contain a new login. Keep truthful mission
                # state, but no old financial/screen effects.
                events = [Event(Kind.RESET, self.session, self.session)] + (
                    [event for event in events if event.kind in (Kind.LOGIN, Kind.LOGOUT, Kind.START, Kind.END)]
                    if rotated else [])
            self.last_status = 'EE.log подключён'
            if events or not self.last_stat or self.position != self.last_stat[2]:
                self._needs_save = True
            self.last_stat = stat
            if commit:
                self.ack()
            return events

    def ack(self):
        # The live consumer acknowledges only after processing a batch.
        with self.lock:
            if self._needs_save:
                try:
                    self.save()
                except OSError:
                    self.last_status = 'EE.log читается, не удалось сохранить позицию'

    def classify(self, msg, tick, raw):
        kind = MARKERS.get(msg)
        detail = None
        if m := re.fullmatch(r'ThemedDetailedPurchaseDialog\.lua: DBG: HudVis (\d{1,3})', msg):
            level = int(m[1])
            self.hud_at = tick if level > self.hud else None
            self.hud = level
            if self.hud_level is None or level >= self.hud_level:
                return
            self.hud_level = None
            if self.screen == Kind.RIVEN:
                kind = Kind.CLOSE
        if 'NpcManager::ClearAgents() ReadyToCreateAgents = false' in msg or 'ytes of recycled effects' in msg:
            kind = Kind.CLOSE
        if msg.startswith('Set squad mission: '):
            node = re.search(r'\bSolNode\d+_EliteAlert\b', msg)
            self.node = (node[0], tick) if node else None
            return
        if re.match(r'Logged in\s+\S+', msg):
            kind = Kind.LOGIN
        elif msg.startswith('ThemedDetailedPurchaseDialog.lua: PopulateInfo->/Lotus/StoreItems/Upgrades/Mods/Randomized/'):
            if self.hud_at is None or not 0 <= tick-self.hud_at <= 2:
                return
            self.hud_level, self.hud_at = self.hud, None
            kind = Kind.RIVEN
        elif m := re.match(r'OnStateStarted, mission type=(MT_\w{1,60})\b', msg):
            kind, detail = Kind.START, m[1]
        elif msg == 'EndOfMatch.lua: Mission Succeeded':
            kind, detail = Kind.END, 'Успех'
        elif msg.startswith(('EOM missionLocationUnlocked=', 'TopMenu.lua: Abort:')) or msg.endswith('ReturnedToShip'):
            kind, detail = Kind.END, 'Прервана' if msg.startswith('TopMenu') else 'Исход неизвестен'
        if not kind:
            return
        key = hashlib.sha256(raw).hexdigest()
        if key in self.seen:
            return
        self.seen = self.seen[-127:]+[key]
        if kind in (Kind.LOGIN, Kind.LOGOUT):
            self._reset()
            self.hud = 0
            self.hud_at = self.hud_level = None
            if kind == Kind.LOGIN:
                self.session = uuid.uuid4().hex
            self.active = self.screen = self.node = None
        if kind in (Kind.TRADE_OPEN, Kind.TRADE_CLOSE, Kind.START, Kind.END, Kind.LOGIN, Kind.LOGOUT):
            self.trade_detector.reset()
            if kind != Kind.TRADE_CLOSE:
                self._success_seen = False
        if kind == Kind.START:
            if self.active and self.active.get('mode') == detail:
                return
            if self.options['missions']:
                node = self.node[0] if self.node and 0 <= tick-self.node[1] < 180 else None
                self.active = dict(mode=detail, start=tick, arbitration=node, session=self.session)
            self.node = None
        if kind == Kind.END:
            self.node = None
            if (self.active and type(self.active.get('start')) in (int, float)
                    and tick >= self.active['start']):
                detail = dict(self.active, duration=round(tick-self.active['start']), outcome=detail,
                              observed=int(time.time()))
                self.history = self.history[-79:]+[detail]
            self.active = None
        if kind in (Kind.SELECT, Kind.REWARDS, Kind.RIVEN, Kind.REROLL):
            if kind == Kind.REWARDS:
                if self.screen == kind and self.reward_tick is not None and 0 <= tick-self.reward_tick < 8:
                    return
                self.reward_tick = tick
            self.screen = kind
        elif kind in (Kind.CLOSE, Kind.BLUR, Kind.END, Kind.START, Kind.TRADE_OPEN):
            self.screen = None
        return Event(kind, self.session, self.session+key, detail)
