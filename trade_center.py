"""Structured, read-only EE.log trade parsing and conservative WFM order matching.

Never touches the game process and never sends an API order by itself. Matching
trade exchanges to WFM orders is separate from confirming a WFM mutation.
Original implementation; references the public EE.log format, not GPL source.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from threading import Lock
import sqlite3
from contextlib import closing
import json
import os
import re
import time

TRADE_SUCCESS = 'the trade was successful'
DIALOG = 'Dialog::CreateOkCancel'
# Success must be the actual message, not a quoted substring.
_LOG_PREFIX = re.compile(r'^\s*\d+(?:\.\d+)?\s+(?:Script|Game|Sys|Net|Engine|Input) \[Info\]:\s*')
def is_trade_success(line):
    text = _LOG_PREFIX.sub('', line.strip()).strip()
    return text.casefold() in (TRADE_SUCCESS, TRADE_SUCCESS + '.', TRADE_SUCCESS + '!')


MAX_DIALOG = 40000
VALID_NICK = re.compile(r'^[A-Za-z0-9_.#-]{2,40}$')
RANK_SUFFIX = re.compile(r'\s*\((?:R|Rank\s*)(\d{1,2})\)\s*$', re.I)


def canonical_item(name: str) -> str:
    """Only punctuation/whitespace normalization; never fuzzy-substring matches."""
    name = RANK_SUFFIX.sub('', str(name or ''))
    # Preserve Unicode letters/digits, including localized Cyrillic item names.
    return re.sub(r'[\W_]+', ' ', name.casefold(), flags=re.UNICODE).strip()


def name_with_rank(name: str) -> tuple[str, int | None]:
    clean = str(name or '').strip()
    match = RANK_SUFFIX.search(clean)
    rank = int(match.group(1)) if match else None
    # Warframe draws the filled/empty rank dots with private Unicode glyphs.
    filled = clean.count('\ue114')
    dots = filled + clean.count('\ue112')
    if dots:
        rank = filled
        clean = clean.split('\ue114')[0].split('\ue112')[0]
    return canonical_item(clean), rank


@dataclass(frozen=True)
class TradeExchange:
    token: str
    player: str
    offered: tuple[tuple[str, int], ...]
    received: tuple[tuple[str, int], ...]
    offered_platinum: int
    received_platinum: int
    seen_at: float
    event_id: str = ''

    @property
    def side(self) -> str:
        return ('sell' if self.received_platinum > 0 and self.offered_platinum == 0 else
                'buy' if self.offered_platinum > 0 and self.received_platinum == 0 else 'exchange')

    @property
    def items(self):
        return self.offered if self.side == 'sell' else self.received


PLATINUM = re.compile(r'\bplatinum\s*x\s*(\d{1,7})\b', re.I)
INLINE_QTY = re.compile(r'\s+[x×]\s*(\d{1,4})\s*$', re.I)


def _items(section: str) -> tuple[tuple[str, int], ...]:
    counts = {}
    for part in section.splitlines():
        text = part.strip(' \t\r\n,')
        # Skip UI markers, unrecognised metadata, and plat records.
        if not text or 'platinum' in text.casefold() or 'dialog::' in text.casefold():
            continue
        if 'title=' in text:
            text = text.split('title=', 1)[0].rstrip(' ,')
        m = INLINE_QTY.search(text)
        qty = int(m.group(1)) if m else 1
        label = text[:m.start()].strip() if m else text
        if not 1 <= qty <= 9999 or len(label) > 160 or not label or any(x in label for x in ('=', '\x00')):
            continue
        counts[label] = counts.get(label, 0) + qty
    return tuple(counts.items())


def parse_trade_dialog(text: str, *, when: float | None = None) -> TradeExchange | None:
    """Parse a confirmed-dialog snapshot; success is validated by the caller.

    Reject any incomplete/truncated dialog. All player-provided strings remain
    local; raw chat and EE.log bytes are never saved in the journal.
    """
    start = text.casefold().rfind(DIALOG.casefold())
    if start < 0:
        return None
    text = text[start:]
    body = re.search(r'you\s+are\s+offering:\s*(.*?)\s*and\s+will\s+receive\s+from\s+(.+?)\s+the\s+following:\s*(.*?)(?:,\s*title=|\)\s*$)', text, re.I | re.S)
    if not body:
        return None
    player = body.group(2).strip().rstrip(''.join(chr(x) for x in range(0xE000,0xE050))).strip()
    if not VALID_NICK.fullmatch(player):
        return None
    give, take = body.group(1), body.group(3)
    offered = _items(give)
    received = _items(take)
    offered_p = sum(int(v) for v in PLATINUM.findall(give))
    received_p = sum(int(v) for v in PLATINUM.findall(take))
    if not (offered or received or offered_p or received_p):
        return None
    if max(offered_p, received_p) > 900000:
        return None
    now = time.time() if when is None else when
    stable = json.dumps((player, offered, received, offered_p, received_p), ensure_ascii=False)
    token = sha256(stable.encode('utf-8')).hexdigest()[:22]
    return TradeExchange(token, player, offered, received, offered_p, received_p, now)


class TradeDetector:
    """A small rolling parser driven by new, complete EE.log lines."""
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.dialog = ''
        self.began_at = 0.0
        self.seen = {}

    def reset(self):
        self.dialog = ''
        self.began_at = 0.0
        self.seen.clear()

    def feed(self, line: str, *, source_position: tuple | None = None) -> TradeExchange | None:
        lowered = line.casefold()
        start = lowered.rfind(DIALOG.casefold())
        success = is_trade_success(line)
        if start < 0 and not self.dialog:
            return None
        now = self.clock()
        # A player can quote the exact success or dialog text in chat.
        if re.search(r'@(?:From|To)\s|\bIRC\s+(?:out|in):|ChatRedux::|\bChat\s*(?:\[|\]|:)', line, re.I):
            return None
        if re.search(r'\btrade (?:was |has been )?(?:cancell?ed|failed|declined|aborted)\b', line, re.I):
            self.dialog = ''
            return None
        if start >= 0:
            # Even a new unrelated Dialog::CreateOkCancel ends the old offer.
            self.dialog = line[start:] + '\n'
            self.began_at = now
        elif self.dialog and now-self.began_at < 180:
            # A new timestamped log entry is not a continuation of an offer.
            if not success and _LOG_PREFIX.match(line):
                return None
            self.dialog += line + '\n'
            if len(self.dialog) > MAX_DIALOG:
                self.dialog = ''
        else:
            self.dialog = ''
        if not success:
            return None
        # Success alone contains no item details. Never create an inferred sale.
        completed = self.dialog if self.dialog and now-self.began_at < 180 else ''
        self.dialog = ''
        if not completed:
            return None
        found = parse_trade_dialog(completed)
        if found is None:
            return None
        # A single poll can contain several genuine identical exchanges. Prefer
        # the physical success record; legacy callers lack its source position.
        key = source_position if source_position is not None else found.token
        if now - self.seen.get(key, float('-inf')) < 8:
            return None
        self.seen[key] = now
        if len(self.seen) > 300:
            self.seen = {key: seen for key, seen in self.seen.items() if now-seen < 15}
        return found


def trade_rank_matches(rank: int | None, listed_rank: int | None) -> bool:
    # Private WFM orders may omit zero. Missing is never evidence for R1+;
    # genuinely unranked items (no rank on either side) remain compatible.
    if listed_rank is None:
        return rank is None or rank == 0
    return type(listed_rank) is int and rank == listed_rank


def compatible_order(trade: TradeExchange, order: dict, item_names: list[str]) -> int | None:
    """Quantity only if exactly one type of item, matching variant and total plat.

    A multi-item barter, unknown price or ambiguous rank is NEVER auto-closable.
    """
    if trade.side not in ('sell', 'buy') or order.get('type') != trade.side:
        return None
    if (trade.side == 'sell' and trade.received) or (trade.side == 'buy' and trade.offered):
        return None  # Additional items on the platinum side make the price ambiguous.
    rows = trade.items
    if len(rows) != 1:
        return None
    entry_name, qty = rows[0]
    norm, rank = name_with_rank(entry_name)
    if not norm or norm not in {canonical_item(v) for v in item_names if v}:
        return None
    if not trade_rank_matches(rank, order.get('rank')):
        return None
    if any(order.get(key) is not None for key in ('charges', 'subtype', 'amberStars', 'cyanStars')):
        return None
    available, price = order.get('quantity'), order.get('platinum')
    bundle = 1 if order.get('perTrade') is None else order['perTrade']
    plat = trade.received_platinum if trade.side == 'sell' else trade.offered_platinum
    if (type(qty) is not int or type(available) is not int or type(price) is not int
            or type(bundle) is not int or qty < 1 or qty > available
            or not 1 <= bundle <= 6 or qty % bundle or price * (qty // bundle) != plat):
        return None
    return qty


JOURNAL_PATH = Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'TennoTrade' / 'trade_history.json'


class DuplicateGameTrade(ValueError):
    """The same primary event was already committed by another writer."""


class TradeJournal:
    """Unbounded SQLite history with a 500-event hot window for existing guards."""
    def __init__(self, path: Path = JOURNAL_PATH):
        self.path = Path(path)
        self.database = self.path.with_suffix('.sqlite3')
        self._write_lock = Lock()
        self.entries = []
        self.problem = False
        if not (self.path.exists() or self.database.exists()):
            return
        try:
            with closing(self._open()) as db, db:
                rows = [json.loads(r[0]) for r in db.execute(
                    'SELECT body FROM events ORDER BY id DESC LIMIT 500')][::-1]
                if not all(isinstance(row, dict) for row in rows):
                    raise ValueError('Некорректная запись истории.')
                self.entries = rows
        except (OSError, sqlite3.Error, ValueError, UnicodeError):
            # Leave unreadable sources intact and refuse further writes.
            self.problem = True

    def _open(self):
        if self.problem:
            raise OSError('История повреждена или недоступна. Исходные данные сохранены.')
        self.database.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.database, timeout=3)
        try:
            if not db.execute('PRAGMA user_version').fetchone()[0]:
                db.execute('BEGIN IMMEDIATE')
                if not db.execute('PRAGMA user_version').fetchone()[0]:
                    db.execute('CREATE TABLE events(id INTEGER PRIMARY KEY, kind TEXT, stamp TEXT, eid TEXT, body TEXT NOT NULL)')
                    db.execute('CREATE INDEX by_kind ON events(kind,stamp,id)')
                    db.execute('CREATE INDEX by_eid ON events(eid)')
                    if self.path.is_file():
                        old = json.loads(self.path.read_text(encoding='utf-8'))
                        if not isinstance(old, list) or not all(isinstance(x, dict) for x in old):
                            raise ValueError('Некорректный архив сделок.')
                        for row in old:
                            self._insert(db, row)
                    db.execute('PRAGMA user_version=1')
                db.commit()
            return db
        except Exception:
            db.close()
            raise

    @staticmethod
    def _insert(db, row):
        db.execute('INSERT INTO events(kind,stamp,eid,body) VALUES(?,?,?,?)',
                   (row.get('event'), row.get('when'), row.get('event_id'), json.dumps(row, ensure_ascii=False)))

    def contains_trade(self, event_id):
        if not event_id or not self.database.exists():
            return False
        try:
            with self._write_lock, closing(self._open()) as db:
                return bool(db.execute("SELECT 1 FROM events WHERE eid=? AND kind='game_trade' LIMIT 1",
                                       (event_id,)).fetchone())
        except (sqlite3.Error, ValueError) as exc:
            raise OSError('Не удалось проверить историю обменов.') from exc

    def report_page(self, after, before, offset, limit, *, details=True):
        with self._write_lock, closing(self._open()) as db:
            db.execute('BEGIN')
            where = " FROM events WHERE kind='game_trade' AND stamp BETWEEN ? AND ?"
            bounds = (after, before)
            total = db.execute('SELECT COUNT(*)'+where, bounds).fetchone()[0]
            offset = min(offset, max(0, (total - 1) // limit * limit))
            page = [json.loads(row[0]) for row in db.execute(
                'SELECT body'+where+' ORDER BY stamp DESC,id DESC LIMIT ? OFFSET ?', (*bounds, limit, offset))]
            # FIFO needs purchases before the selected period. Keep the replay local.
            rows = ([json.loads(row[0]) for row in db.execute(
                "SELECT body FROM events WHERE kind='game_trade' OR stamp BETWEEN ? AND ? ORDER BY id", bounds)]
                    if details else None)
            return rows, page, total, offset

    def add(self, kind: str, **details) -> dict:
        permitted = ('order_id', 'name', 'player', 'price', 'quantity', 'before', 'after',
                     'status', 'direction', 'trade_token', 'operation', 'note',
                     'offered', 'received', 'event_id', 'session_id', 'session_active')
        entry = {'event': kind, 'when': time.strftime('%Y-%m-%d %H:%M:%S')}
        entry.update({key: value for key, value in details.items() if key in permitted})
        # Inquiries and completed exchanges share this journal. Publish the
        # new list only after the atomic write, so a failed write isn't
        # mistaken for an already recorded primary event on the next attempt.
        with self._write_lock:
            self._save_locked([*self.entries, entry][-500:], appended=entry)
        return entry

    def guard_game_close(self, event_id: str, order_id: str):
        """Persist the attempt on its real game event before the single WFM POST.

        The evidence and guard rotate out together. No fabricated trade or profit;
        a crash, lost receipt or absent inquiry cannot make the game event reusable.
        """
        with self._write_lock:
            entries = list(self.entries)
            for i, row in enumerate(entries):
                if row.get('event') == 'game_trade' and row.get('event_id') == event_id:
                    if row.get('wfm_close_attempt'):
                        break
                    entries[i] = {**row, 'wfm_close_attempt': order_id}
                    try:
                        self._save_locked(entries)
                    except OSError as exc:
                        raise ValueError('Не удалось сохранить защиту от повтора. Запрос не отправлен.') from exc
                    return
            raise ValueError('Этот обмен уже обработан или недоступен. Проверь историю WFM.')

    def _save_locked(self, entries, *, appended=None):
        try:
            with closing(self._open()) as db, db:
                if appended is not None:
                    if appended['event'] == 'game_trade' and appended.get('event_id'):
                        # The preflight is advisory: another app instance may have
                        # seen the same EE.log line. Serialize check AND insert.
                        db.execute('BEGIN IMMEDIATE')
                        if db.execute("SELECT 1 FROM events WHERE kind='game_trade' AND eid=? LIMIT 1",
                                      (appended['event_id'],)).fetchone():
                            raise DuplicateGameTrade('Этот обмен уже записан.')
                    self._insert(db, appended)
                else:
                    # Atomic compare-and-set: a second process cannot reuse an old close ticket.
                    old, new = next((a,b) for a,b in zip(self.entries, entries) if a is not b)
                    result = db.execute('UPDATE events SET body=? WHERE eid=? AND body=?',
                                        (json.dumps(new, ensure_ascii=False), old['event_id'],
                                         json.dumps(old, ensure_ascii=False)))
                    if result.rowcount != 1:
                        raise OSError('Обмен уже изменён.')
        except sqlite3.Error as exc:
            raise OSError('Не удалось записать историю обменов.') from exc
        self.entries = entries
