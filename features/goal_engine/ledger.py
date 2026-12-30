"""Goal cash flow survives journal rotation. Never count listings or session totals."""
import json
from threading import RLock

from snapshot_cache import _atomic_json
from trade_analytics import personal_report


class GoalLedger:
    def __init__(self, path):
        self.path = path
        self.lock = RLock()
        self.state = None

    def capture(self, sessions, *, open_goal=False, paused=None):
        with self.lock:
            if self.state is None:
                if self.path.exists():
                    state = json.loads(self.path.read_text(encoding='utf-8'))
                    if (not isinstance(state, dict) or type(state.get('paused')) is not bool
                            or not isinstance(state.get('seen'), list)
                            or not all(isinstance(key, str) for key in state['seen'])
                            or any(type(state.get(k)) is not int or state[k] < 0
                                   for k in ('revenue', 'expenses', 'unknown'))):
                        raise ValueError('Повреждён журнал цели. Исходный файл сохранён.')
                    self.state = state
                elif not open_goal:
                    return
            old = self.state or dict(seen=[], revenue=0, expenses=0, unknown=0, paused=False)
            with sessions.lock:
                rows = [*sessions.data['ledger'], *sessions.journal.entries]
            seen = set(old['seen'])
            batch = []
            for row in rows:
                key = row.get('event_id')
                if (row.get('event') != 'game_trade' or not isinstance(key, str)
                        or not key or key in seen or row.get('status') not in (None, 'confirmed')):
                    continue
                seen.add(key)
                if not old['paused']:
                    batch.append(row)
            new = dict(old)
            if batch:
                report = personal_report(batch, period='all')
                for k in ('revenue', 'expenses'):
                    new[k] += report[k]
                new['unknown'] += report['incomplete_trades']
            if paused is not None:
                if type(paused) is not bool:
                    raise ValueError('Некорректное состояние цели')
                new['paused'] = paused
            if len(seen) != len(old['seen']):
                new['seen'] = sorted(seen)
            if new != self.state:
                _atomic_json(self.path, new)
                self.state = new
            return {k: v for k, v in new.items() if k != 'seen'}
