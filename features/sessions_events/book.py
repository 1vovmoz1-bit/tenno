"""One local session per engine. No log reader, scheduler or market client here."""
from __future__ import annotations

import json
import math
from datetime import datetime
from pathlib import Path
from threading import RLock
import time
from uuid import uuid4

from snapshot_cache import _atomic_json
from trade_analytics import personal_report
from trade_center import DuplicateGameTrade
from . import loot
from .calendar import CalendarWatcher, calendar_rows, current_settings, update_settings

# Only financial fields are needed for FIFO. No player names, orders or chat.
_FIELDS = ('event', 'when', 'event_id', 'trade_token', 'session_id', 'session_active',
           'direction', 'price', 'quantity', 'name', 'offered', 'received')
_COMMANDS = {
    **loot.COMMANDS,
    'snapshot': (), 'start': (), 'pause': ('id',), 'resume': ('id',),
    'finish': ('id',), 'loot': ('id', 'value'), 'settings': ('settings',),
}


def _enabled(settings):
    return any(settings.get(k) for k in ('daily', 'weekly', 'baro', 'standing'))


def _financial(row):
    return {key: row[key] for key in _FIELDS if key in row}


def _summary(session, rows, costs, now):
    active = session['active_seconds']
    report = personal_report(rows, costs, period='all', today=datetime.fromtimestamp(now),
                             session_id=session['id'])
    incomplete = {row.get('direction') for row in rows
                  if row.get('session_id') == session['id'] and row.get('session_active') is True
                  and (type(row.get('price')) is not int or row['price'] < 0)}
    revenue = None if 'sell' in incomplete else report['revenue']
    expenses = None if 'buy' in incomplete else report['expenses']
    # Do not present profit on just the priced subset as total realized profit.
    profit = None if revenue is None or report['unknown_sales'] else report['realized_profit']
    hourly = round(revenue * 3600 / active, 2) if active > 0 and revenue is not None else None
    return dict(session, revenue=revenue, expenses=expenses, realized_profit=profit,
                per_hour=hourly, trades=report['trades'] + report['incomplete_trades'] + report['other'])


class SessionBook:
    def __init__(self, path, journal, costs, *, wall=time.time, clock=time.monotonic):
        self.path = Path(path)
        self.checkpoint = self.path.with_suffix('.clock.json')
        self.journal, self.costs = journal, costs
        self.wall, self.clock = wall, clock
        self.lock = RLock()
        self.watcher = CalendarWatcher()
        self.anchor = self.last_tick = clock()
        self.problem = False
        self.data = dict(version=1, current=None, ledger=[], history=[], settings={}, sent={})
        try:
            self._restore()
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            # A damaged optional file must not break trading or be overwritten.
            self.problem = True

    def _restore(self):
        try:
            data = json.loads(self.path.read_text(encoding='utf-8'))
        except FileNotFoundError:
            return
        if (data['version'] != 1 or not isinstance(data['settings'], dict)
                or not isinstance(data['sent'], dict) or not isinstance(data['ledger'], list)
                or not isinstance(data['history'], list)):
            raise ValueError()
        active = data['current']
        if active is not None:
            seconds = active['active_seconds']
            if not math.isfinite(seconds) or seconds < 0 or active['status'] not in ('running', 'paused'):
                raise ValueError()
            if active['status'] == 'running':
                try:
                    point = json.loads(self.checkpoint.read_text(encoding='utf-8'))
                    if point['id'] == active['id'] and math.isfinite(point['seconds']):
                        seconds = max(seconds, point['seconds'])
                except (OSError, ValueError, KeyError, TypeError):
                    pass  # The last full commit is still valid.
                active.update(status='paused', active_seconds=seconds)
            # If shutdown interrupted the second write, the primary journal wins.
            seen = {row.get('event_id') for row in data['ledger']}
            for row in self.journal.entries:
                if (row.get('event') == 'game_trade' and row.get('session_id') == active['id']
                        and row.get('event_id') and row['event_id'] not in seen):
                    data['ledger'].append(_financial(row))
                    seen.add(row['event_id'])
        loot.restore(data, self.journal.entries)
        self.data = data

    @property
    def baro_enabled(self):
        return not self.problem and self.data['settings'].get('baro') is True

    def _current(self, clock):
        session = self.data['current']
        if session and session['status'] == 'running':
            return dict(session, active_seconds=session['active_seconds'] + max(0, clock - self.anchor))
        return session

    def _commit(self, data, clock):
        _atomic_json(self.path, data)
        self.data, self.anchor, self.last_tick = data, clock, clock

    @staticmethod
    def _primary(trade):
        return trade.event_id or f'{trade.token}:{trade.seen_at!r}'

    def has_trade(self, trade):
        with self.lock:
            primary = self._primary(trade)
            if self.journal.contains_trade(primary) is True:
                return True
            return any(row.get('event_id') == primary for rows in
                       (self.journal.entries, self.data['ledger']) for row in rows)

    def record_trade(self, trade, **details):
        """True if saved, False if only the journal saved, None for replay."""
        with self.lock:
            if self.has_trade(trade):
                return None
            primary = self._primary(trade)
            clock = self.clock()
            current = None if self.problem else self._current(clock)
            if current:
                details.update(session_id=current['id'], session_active=current['status'] == 'running')
            try:
                row = self.journal.add('game_trade', event_id=primary, **details)
            except DuplicateGameTrade:
                return None
            data = dict(self.data, current=current)
            allocated = not self.problem and loot.match_sale(data, row)
            if current or allocated:
                # The shared journal rotates after 500 entries, including whispers.
                if current:
                    data['ledger'] = [*self.data['ledger'], _financial(row)]
                try:
                    self._commit(data, clock)
                except (ValueError, OSError):
                    self.data = dict(data, current=self.data['current'])
                    return False
            return True

    def running_id(self):
        with self.lock:
            current = self.data['current']
            return current['id'] if not self.problem and current and current['status'] == 'running' else None

    def capture(self, event_id, slots, *, session_id=...):
        with self.lock:
            if self.problem:
                return False
            clock = self.clock()
            data = dict(self.data, current=self._current(clock))
            if session_id is not ... and (session_id is None or session_id != self.running_id()):
                return False
            if not loot.capture(data, event_id, slots, self.wall(), self.journal.entries):
                return False
            self._commit(data, clock)
            return True

    def handle(self, args, world=None, *, enrich=None):
        with self.lock:
            action = args.get('action')
            optional = loot.OPTIONAL if action == 'confirm' else loot.ATTRIBUTE_OPTIONAL if action == 'attribute' else set()
            keys = set(args) - optional
            if not isinstance(action, str) or action not in _COMMANDS or keys != {'action', *_COMMANDS[action]}:
                raise ValueError('Некорректная команда сессии')
            if self.problem:
                raise ValueError('Не удалось прочитать файл сессий. Исходные данные сохранены.')
            now, clock = self.wall(), self.clock()
            current = self._current(clock)
            data = dict(self.data, current=current)
            if action == 'journal_page':
                return loot.page(data, args)
            if action == 'start':
                if current:
                    raise ValueError('Сначала заверши текущую сессию')
                data['current'] = dict(id=uuid4().hex, status='running', started_at=now,
                                       ended_at=None, active_seconds=0, loot=None)
                data['ledger'] = [_financial(row) for row in self.journal.entries
                                  if row.get('event') == 'game_trade']
            elif action == 'settings':
                data['settings'] = update_settings(data['settings'], args['settings'], now=now)
            elif action in loot.COMMANDS:
                if action != 'journal':
                    loot.change(data, args, now, enrich, self.journal.entries)
            elif action != 'snapshot':
                if not current or args['id'] != current['id']:
                    raise ValueError('Сессия уже изменилась. Обнови экран.')
                if action == 'finish':
                    summary = _summary(dict(current, status='finished', ended_at=now),
                                       data['ledger'], self.costs.values, now)
                    data.update(history=[summary, *data['history'][:99]], current=None, ledger=[])
                    if 'drops' in data:
                        loot.prune(data)
                elif action == 'loot':
                    value = args['value']
                    if value is not None and (type(value) is not int or not 0 <= value <= 999999999):
                        raise ValueError('Оценка добычи должна быть целым числом от 0 до 999 999 999')
                    data['current'] = dict(current, loot=value)
                elif action == 'pause' and current['status'] == 'running':
                    data['current'] = dict(current, status='paused')
                elif action == 'resume' and current['status'] == 'paused':
                    data['current'] = dict(current, status='running')
                else:
                    raise ValueError('Состояние сессии уже изменилось')
            if action not in ('snapshot', 'journal'):
                self._commit(data, clock)
                if action == 'settings' and not _enabled(data['settings']):
                    self.watcher = CalendarWatcher()
            current = data['current']
            settings = current_settings(data['settings'], now=now)
            summary = _summary(current, data['ledger'], self.costs.values, now) if current else None
            result = dict(now=now, current=summary, history=data['history'], settings=settings,
                          calendar=calendar_rows(world, settings, now=now))
            return loot.decorate(result, data, action in loot.COMMANDS)

    def tick(self, world):
        """Use the existing game loop. Write only a tiny time checkpoint between trades."""
        with self.lock:
            if self.problem:
                return []
            clock = self.clock()
            current = self._current(clock)
            if current and current['status'] == 'running' and clock - self.last_tick >= 15:
                _atomic_json(self.checkpoint, dict(id=current['id'], seconds=current['active_seconds']))
                self.last_tick = clock
            settings = self.data['settings']
            if not _enabled(settings):
                return []
            sent = dict(self.data['sent'])
            alerts = self.watcher.update(world, settings, sent, now=self.wall())
            if sent != self.data['sent']:
                self._commit(dict(self.data, current=current, sent=sent), clock)
            return alerts

    def close(self):
        with self.lock:
            clock = self.clock()
            current = self._current(clock)
            if current and current['status'] == 'running':
                self._commit(dict(self.data, current=dict(current, status='paused')), clock)
