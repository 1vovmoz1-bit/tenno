"""Inventory observations, NOT rewards. One transaction per accepted inventory revision.

Counts only the four required inventory sections; no watcher/file import, HTTP, session
or trade writes. A local anchor proves continuity without storing account or instance IDs.
"""
from __future__ import annotations

from collections import deque
from contextlib import closing
import hashlib
import json
import secrets
import sqlite3
import threading

from item_metadata import _normalized_ref
from item_names import localized_names

LIMIT, PAGE, MAX_STOCK = 128, 10, 20000
TAGS = ('unknown', 'farm', 'trade', 'craft', 'recorded', 'other')
SECTIONS = ('MiscItems', 'Recipes', 'RawUpgrades', 'Upgrades')


def suit_proofs(root):
    """Ephemeral, one-way proofs from non-transferable warframe instances; never use names or MR.
    If no common suit remains we cannot distinguish selling the last suit from changing account.
    Do not merge or discard history until explicitly confirmed. Never persist these intermediate values.
    """
    suits = root.get('Suits')
    if not isinstance(suits, list) or len(suits) > 4000:
        return ()
    result = set()
    for suit in suits:
        if not isinstance(suit, dict):
            continue
        oid = suit.get('ItemId')
        oid = oid.get('$oid') if isinstance(oid, dict) else oid
        if isinstance(oid, str) and len(oid) == 24 and len(set(oid)) > 1:
            try:
                raw = bytes.fromhex(oid)
            except ValueError:
                continue
            if len(raw) == 12:
                result.add(hashlib.sha256(raw).digest())
    return tuple(sorted(result)[:16])


def projection(items):
    counts, names, uncertain = {}, {}, set()
    for item in items:
        if item.source not in SECTIONS:
            continue
        section = 'Mods' if item.source in ('RawUpgrades', 'Upgrades') else item.source
        ref = _normalized_ref(item.game_ref) if isinstance(item.game_ref, str) else ''
        if not ref.startswith('/lotus/') or len(ref) > 512:
            raise ValueError
        family = (section, ref)
        if (item.unverified_quantity or item.variant_unhandled or
                (section == 'Mods' and type(item.rank) is not int)):
            uncertain.add(family)
        rank = -1 if item.rank is None else item.rank
        charges = -1 if item.charges is None else item.charges
        key = (*family, rank, charges)
        if any(type(n) is not int or not 0 <= n <= 10**9 for n in (item.quantity, item.equipped_quantity)):
            raise ValueError
        counts[key] = counts.get(key, 0) + item.quantity + item.equipped_quantity
        if counts[key] > 10**9 or len(counts) > MAX_STOCK:
            raise ValueError
        names[key] = item
    # Carry a marker across the baseline; resolving an ambiguous copy is not an increase.
    for family in uncertain:
        counts[(*family, -2, -2)] = -1
    if len(counts) > MAX_STOCK:
        raise ValueError
    return counts, names, uncertain


class StockChanges:
    def __init__(self, path):
        self.path = path
        self.lock = threading.RLock()
        self.status = 'saved'
        self.pending = None

    def _open(self):
        return sqlite3.connect(self.path, timeout=1.5)

    @staticmethod
    def _schema(db):
        db.execute('CREATE TABLE IF NOT EXISTS meta (id INTEGER PRIMARY KEY, salt BLOB NOT NULL, anchors TEXT NOT NULL, stamp INTEGER NOT NULL, revision TEXT NOT NULL, n INTEGER NOT NULL, qty INTEGER NOT NULL, baseline INTEGER NOT NULL)')
        db.execute('CREATE TABLE IF NOT EXISTS balances (stamp INTEGER PRIMARY KEY, credits INTEGER, endo INTEGER, platinum INTEGER)')
        db.execute('CREATE TABLE IF NOT EXISTS stock (section TEXT, ref TEXT, rank INTEGER, charges INTEGER, qty INTEGER, PRIMARY KEY(section,ref,rank,charges)) WITHOUT ROWID')
        db.execute('CREATE TABLE IF NOT EXISTS history (id INTEGER PRIMARY KEY AUTOINCREMENT, stamp INTEGER, ref TEXT, name TEXT, rank INTEGER, charges INTEGER, qty INTEGER, tag TEXT)')

    def accept(self, snapshot, *, reset_ticket=None):
        """Call inside the existing acceptance lock, AFTER successful snapshot validation/storage.
        Journal failures never turn a successful inventory import into a failed one.
        """
        with self.lock:
            pending = self.pending
            self.pending = None
            try:
                if not snapshot.verified_for_trading:
                    self.status = 'preview'
                    return
                proofs = getattr(snapshot, 'loot_suit_proofs', ())
                if not proofs:
                    self.status = 'unscoped'
                    return
                if not snapshot.game_sync or not snapshot.fingerprint:
                    self.status = 'undated'
                    return
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with closing(self._open()) as db, db:
                    self._schema(db)
                    db.execute('BEGIN IMMEDIATE')
                    meta = db.execute('SELECT salt,anchors,stamp,revision,n,qty FROM meta WHERE id=1').fetchone()
                    if not meta and (db.execute('SELECT 1 FROM history LIMIT 1').fetchone()
                                     or db.execute('SELECT 1 FROM stock LIMIT 1').fetchone()):
                        raise ValueError('Missing history metadata')
                    salt = meta[0] if meta else secrets.token_bytes(16)
                    marks = sorted(hashlib.blake2s(p, key=salt, digest_size=16).hexdigest() for p in proofs)
                    same = bool(meta and set(marks).intersection(json.loads(meta[1])))
                    if meta and not same:
                        # A missing overlap is ambiguous, not evidence that old history should be erased.
                        # Bind explicit reset to BOTH the accepted candidate and the retained history.
                        binding = (snapshot.fingerprint, meta[3])
                        if not (reset_ticket and pending == (*binding, reset_ticket)):
                            self.pending = (*binding, secrets.token_urlsafe(18))
                            self.status = 'scope_changed'
                            return
                    if same and (meta[3] == snapshot.fingerprint or meta[2] >= snapshot.game_sync):
                        self.status = None if meta[3] == snapshot.fingerprint else 'older'
                        return
                    new, names, unknown = projection(snapshot.items)
                    if same:
                        old = {tuple(row[:4]): row[4] for row in db.execute('SELECT section,ref,rank,charges,qty FROM stock')}
                        unknown.update(k[:2] for k, v in old.items() if v < 0)
                    else:
                        old = {}
                        db.execute('DELETE FROM stock')
                        db.execute('DELETE FROM history')
                        db.execute('DELETE FROM balances')
                    balances = getattr(snapshot, 'balances', {})
                    if balances:
                        db.execute('INSERT INTO balances VALUES(?,?,?,?)',
                                   (snapshot.game_sync, *(balances.get(k) for k in ('credits','endo','platinum'))))
                    n, qty = (meta[4], meta[5]) if same else (0, 0)
                    additions, writes = deque(maxlen=LIMIT), []
                    for key, value in new.items():
                        if old.get(key) == value:
                            continue
                        writes.append((*key, value))
                        delta = value - old.get(key, 0)
                        if same and delta > 0 and key[:2] not in unknown:
                            additions.append((key, delta))
                            n += 1
                            qty += delta
                    db.executemany('DELETE FROM stock WHERE section=? AND ref=? AND rank=? AND charges=?', old.keys() - new.keys())
                    db.executemany('REPLACE INTO stock VALUES(?,?,?,?,?)', writes)
                    # Keep at most LIMIT items even for a single very large delta; aggregate all of them.
                    db.executemany('INSERT INTO history(stamp,ref,name,rank,charges,qty,tag) VALUES(?,?,?,?,?,?,?)',
                                   ((snapshot.game_sync, k[1], localized_names(names[k])['name'][:160],
                                     k[2], k[3], delta, 'unknown') for k, delta in additions))
                    if additions:
                        db.execute('DELETE FROM history WHERE id NOT IN (SELECT id FROM history ORDER BY id DESC LIMIT ?)', (LIMIT,))
                    db.execute('REPLACE INTO meta VALUES(1,?,?,?,?,?,?,?)',
                               (salt, json.dumps(marks), snapshot.game_sync, snapshot.fingerprint, n, qty, int(not same)))
                self.status = None
            except Exception:
                # The inventory is already accepted. Even a damaged or unavailable optional
                # history store must not make its sync appear unsuccessful.
                self.status = 'error'
                self.pending = None

    def balances(self, args):
        offset = args.get('offset')
        if set(args) != {'action','offset'} or type(offset) is not int or not 0 <= offset < 2**31 or offset % PAGE:
            raise ValueError('Некорректная страница валют.')
        with self.lock:
            if self.status not in (None, 'older') or not self.path.is_file():
                return dict(rows=[], count=0, offset=0)
            with closing(self._open()) as db:
                count = db.execute('SELECT COUNT(*) FROM balances').fetchone()[0]
                offset = min(offset, max(0, (count - 1) // PAGE * PAGE))
                rows = db.execute('SELECT stamp,credits,endo,platinum FROM balances ORDER BY stamp DESC LIMIT ? OFFSET ?',
                                  (PAGE, offset)).fetchall()
                return dict(rows=rows, offset=offset, count=count)

    def reset(self, args, snapshot, metadata=None):
        with self.lock:
            if (set(args) != {'action', 'ticket', 'confirmed'} or args.get('confirmed') is not True
                    or self.status != 'scope_changed' or not self.pending or snapshot is None
                    or self.pending[0] != snapshot.fingerprint or self.pending[2] != args.get('ticket')):
                raise ValueError('Новый отсчёт не подтверждён или снимок изменился. Обнови журнал.')
            self.accept(snapshot, reset_ticket=args['ticket'])
            if self.status is not None:
                raise ValueError('Не удалось начать новый отсчёт. Прежняя история сохранена.')
            return self.page({'action': 'stock_page', 'offset': 0}, metadata)

    def page(self, args, metadata=None):
        command = args.get('action')
        keys = {'action', 'offset'} if command == 'stock_page' else {'action', 'offset', 'id', 'before', 'tag'}
        offset = args.get('offset')
        if (set(args) != keys or type(offset) is not int or not 0 <= offset < LIMIT or offset % PAGE or
                command not in ('stock_page', 'stock_tag')):
            raise ValueError('Некорректная страница изменений.')
        if command == 'stock_tag' and (type(args['id']) is not int or not 1 <= args['id'] < 2**63 or
                                       args['before'] not in TAGS or args['tag'] not in TAGS):
            raise ValueError('Некорректная отметка источника.')
        with self.lock:
            empty = dict(status=(self.status if self.status not in (None, 'saved') else 'waiting'),
                         rows=[], offset=0, count=0, n=0, qty=0, stamp=None, reset_ticket=None)
            if self.status == 'scope_changed' and self.pending:
                empty['reset_ticket'] = self.pending[2]
            if self.status in ('preview', 'unscoped', 'undated', 'scope_changed', 'error') or not self.path.is_file():
                if command == 'stock_tag':
                    raise ValueError('Не удалось подтвердить текущий инвентарь.')
                return empty
            if command == 'stock_tag' and self.status == 'saved':
                raise ValueError('Сначала подтверди текущий инвентарь обычной синхронизацией.')
            try:
                with closing(self._open()) as db, db:
                    if command == 'stock_tag':
                        change = db.execute('UPDATE history SET tag=? WHERE id=? AND tag=?',
                                            (args['tag'], args['id'], args['before']))
                        if not change.rowcount:
                            raise ValueError('Запись уже изменилась. Обнови журнал.')
                    meta = db.execute('SELECT stamp,n,qty,baseline FROM meta WHERE id=1').fetchone()
                    if not meta:
                        return empty
                    count = db.execute('SELECT COUNT(*) FROM history').fetchone()[0]
                    offset = min(offset, max(0, (count - 1) // PAGE * PAGE))
                    rows = [dict(id=i, stamp=t, name=localized_names((metadata or {}).get(ref), {'name': s})['name'][:160],
                                 rank=r, charges=c, quantity=q, tag=a)
                            for i,t,ref,s,r,c,q,a in db.execute('SELECT * FROM history ORDER BY id DESC LIMIT ? OFFSET ?', (PAGE, offset))]
                    return dict(status=self.status or ('baseline' if meta[3] else 'ready'),
                                stamp=meta[0], n=meta[1], qty=meta[2], rows=rows, offset=offset, count=count,
                                reset_ticket=None)
            except (sqlite3.Error, OSError):
                if command == 'stock_tag':
                    raise ValueError('Не удалось сохранить отметку.')
                return dict(empty, status='error')
