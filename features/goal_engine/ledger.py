"""Goal-local cash flow. A snapshot never writes; only explicit actions and trade events do."""
import json
import math
import time
from threading import RLock

from snapshot_cache import _atomic_json
from trade_analytics import personal_report


def _blank():
    return dict(seen=[], revenue=0, expenses=0, unknown=0, paused=False, createdAt=None)


class GoalLedger:
    def __init__(self, path):
        self.path = path
        self.lock = RLock()
        self.state = None

    def _load(self):
        if self.state is None:
            try:
                state = json.loads(self.path.read_text(encoding='utf-8'))
            except FileNotFoundError:
                return None
            if (not isinstance(state, dict) or type(state.get('paused')) is not bool
                    or type(state.get('createdAt')) not in (int, float)
                    or not math.isfinite(state['createdAt']) or state['createdAt'] <= 0
                    or not isinstance(state.get('seen'), list)
                    or not all(isinstance(key, str) for key in state['seen'])
                    or any(type(state.get(k)) is not int or state[k] < 0
                           for k in ('revenue', 'expenses', 'unknown'))):
                raise ValueError('Повреждён журнал цели. Исходный файл сохранён.')
            self.state = state
        return self.state

    def capture(self, sessions, action='record'):
        if action not in ('snapshot', 'start', 'pause', 'resume', 'record'):
            raise ValueError('Неизвестное действие цели.')
        with self.lock:
            old = self._load()
            if old is None and action in ('resume', 'pause'):
                raise ValueError('Сначала начни цель.')
            new = dict(old or _blank())
            if old is not None or action == 'start':
                with sessions.lock:
                    rows = [*sessions.journal.entries, *sessions.data['ledger']]
                    if old is None:
                        # Entries already present, including trades from the same
                        # second, are a baseline, never earnings for a new goal.
                        new['createdAt'] = time.time()
                seen, batch = set(new['seen']), []
                startup_second = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(new['createdAt']))
                for row in rows:
                    key = row.get('event_id')
                    if (row.get('event') != 'game_trade' or not isinstance(key, str)
                            or not key or key in seen or row.get('status') not in (None, 'confirmed')):
                        continue
                    seen.add(key)
                    if old is not None and not old['paused'] and (row.get('when') or '') >= startup_second:
                        batch.append(row)
                if batch:
                    report = personal_report(batch, period='all')
                    for k in ('revenue', 'expenses'):
                        new[k] += report[k]
                    new['unknown'] += report['incomplete_trades']
                if len(seen) != len(new['seen']):
                    new['seen'] = sorted(seen)
                if action in ('pause', 'resume'):
                    new['paused'] = action == 'pause'
                if action != 'snapshot' and new != old:
                    _atomic_json(self.path, new)
                    self.state = new
            return {k: v for k, v in new.items() if k != 'seen'}
