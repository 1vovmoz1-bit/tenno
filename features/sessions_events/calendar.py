"""UTC game calendar, manual standing notes and alerts on the existing refresh."""
from datetime import date, datetime, timedelta, timezone
from math import ceil
import re
from time import localtime, strftime, time

from world_events import ChangeWatcher, Event, remaining


_EVENTS = ('daily', 'weekly', 'baro', 'standing')
_CLOCK = re.compile(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]')
_LAST_TIME = datetime.max.replace(tzinfo=timezone.utc, microsecond=0).timestamp()
_DEFAULTS = dict.fromkeys(_EVENTS, False) | {
    'quiet_enabled': False, 'quiet_start': '22:00', 'quiet_end': '08:00',
    'before_minutes': 5, 'standing_name': '', 'standing_limit': None,
    'standing_remaining': None, 'standing_day': None,
}


def _utc(now):
    return datetime.fromtimestamp(time() if now is None else now, timezone.utc)


def normalize_settings(raw):
    """Load only recognized fields. Never date a saved counter on the user's behalf."""
    data = _DEFAULTS.copy()
    if not isinstance(raw, dict):
        return data
    for key in (*_EVENTS, 'quiet_enabled'):
        data[key] = raw.get(key) is True
    for key in ('quiet_start', 'quiet_end'):
        clock = raw.get(key)
        if isinstance(clock, str) and _CLOCK.fullmatch(clock):
            data[key] = clock
    before = raw.get('before_minutes')
    if type(before) is int and 1 <= before <= 120:
        data['before_minutes'] = before
    name = raw.get('standing_name')
    if isinstance(name, str) and len(name) <= 48 and name.isprintable():
        data['standing_name'] = name.strip()
    for key in ('standing_limit', 'standing_remaining'):
        value = raw.get(key)
        if type(value) is int and 0 <= value <= 2_147_483_647:
            data[key] = value
    day = raw.get('standing_day')
    if isinstance(day, str) and len(day) == 10:
        try:
            data['standing_day'] = date.fromisoformat(day).isoformat()
        except ValueError:
            pass
    limit, left = data['standing_limit'], data['standing_remaining']
    if not data['standing_day'] or left is None or (limit is not None and left > limit):
        data['standing_remaining'] = data['standing_day'] = None
    return data


def current_settings(raw, *, now=None):
    data = normalize_settings(raw)
    if data['standing_day'] != _utc(now).date().isoformat():
        data['standing_remaining'] = data['standing_day'] = None
    return data


def update_settings(previous, changes, *, now=None):
    """Validate a partial edit. Only an explicit remaining amount starts a new day."""
    if (not isinstance(changes, dict) or 'standing_day' in changes
            or changes.keys() - _DEFAULTS.keys()):
        raise ValueError('Неизвестный параметр календаря.')
    now = time() if now is None else now
    data = current_settings(previous, now=now)
    changes = changes.copy()
    if isinstance(changes.get('standing_name'), str):
        changes['standing_name'] = changes['standing_name'].strip()
        if changes['standing_name'] != data['standing_name']:
            data['standing_limit'] = data['standing_remaining'] = data['standing_day'] = None
    if 'standing_remaining' in changes:
        data['standing_day'] = _utc(now).date().isoformat()
    data.update(changes)
    result = normalize_settings(data)
    if data['standing_remaining'] is not None and result['standing_remaining'] is None:
        raise ValueError('Проверь остаток репутации и дневной лимит.')
    for key, value in changes.items():
        if type(result[key]) is not type(value) or result[key] != value:
            raise ValueError('Проверь настройки календаря.')
    return result


def _standing_note(data):
    def amount(n):
        return f'{n:,}'.replace(',', ' ')

    limit, left = data['standing_limit'], data['standing_remaining']
    text = 'Остаток неизвестен' if left is None else f'Осталось {amount(left)}'
    if limit is not None:
        text += (' · Лимит ' if left is None else ' из ') + amount(limit)
    return ' · '.join(filter(None, [data['standing_name'], text]))


def _baro(world, now):
    # Input is Engine.world's serialized Event, whose expiry already accounts for
    # activation vs departure. Never extrapolate the following visit.
    cycles = world.get('cycles') if isinstance(world, dict) else None
    row = dict(key='baro', name='Баро Ки’Тир', state='Нет данных', expiry=None, subtitle='')
    for event in cycles if isinstance(cycles, list) else ():
        if not isinstance(event, dict) or event.get('key') != 'baro':
            continue
        expiry = event.get('expiry')
        if type(expiry) not in (int, float) or not now < expiry <= _LAST_TIME:
            continue
        if event.get('state') not in ('Баро прибыл', 'До прибытия Баро'):
            continue
        active = event['state'] == 'Баро прибыл'
        location = event.get('subtitle')
        row.update(state='До отлёта' if active else 'До прибытия', expiry=expiry,
                   subtitle=location[:96] if isinstance(location, str) else '')
        break
    return row


def _schedule(world, now):
    midnight = _utc(now).replace(hour=0, minute=0, second=0, microsecond=0)
    # Warframe Server Time (support article 38798846779277) and weekly reset
    # in DE's update 38.0.0. The host timezone affects only quiet hours.
    daily = int((midnight + timedelta(days=1)).timestamp())
    weekly = int((midnight + timedelta(days=7 - midnight.weekday())).timestamp())
    return [
        dict(key='daily', name='Ежедневный сброс', state='Каждый день',
             expiry=daily, subtitle='Вход, торговля и подарки'),
        dict(key='weekly', name='Недельный сброс', state='По понедельникам',
             expiry=weekly, subtitle='Еженедельные задания'),
        _baro(world, now),
        dict(key='standing', name='Репутация', state='Сброс лимита', expiry=daily),
    ]


def calendar_rows(world, settings, *, now=None):
    now = time() if now is None else now
    rows = _schedule(world, now)
    rows[-1]['subtitle'] = _standing_note(current_settings(settings, now=now))
    return rows


def _quiet(data, now):
    if not data['quiet_enabled']:
        return False
    clock = strftime('%H:%M', localtime(now))
    start, end = data['quiet_start'], data['quiet_end']
    if start < end:
        return start <= clock < end
    return clock >= start or clock < end


class CalendarWatcher:
    """Use one change history per feed so absent Baro data cannot reset its history."""

    def __init__(self):
        self._watchers = {}
        self._last = None

    def update(self, world, settings, sent, *, now=None):
        """Mutate the caller's small persistent receipt map, including quiet skips."""
        now = time() if now is None else now
        data = normalize_settings(settings)
        if self._last is not None and (now < self._last or now - self._last >= 86400):
            self._watchers.clear()
        self._last = now
        quiet = _quiet(data, now)
        alerts = []
        for row in _schedule(world, now):
            key, expiry = row['key'], row['expiry']
            if not data[key]:
                self._watchers.pop(key, None)
                continue
            if expiry is None:
                continue
            # UTC resets change their deadline. Baro changes phase only when a
            # subsequent public snapshot confirms the transition.
            state = row['state'] if key == 'baro' else str(expiry)
            identity = f'{state}:{int(expiry)}' if key == 'baro' else state
            event = Event(key, row['name'], state, expiry, identity)
            if key not in self._watchers:
                self._watchers[key] = ChangeWatcher()
            watcher = self._watchers[key]
            before = watcher.upcoming([event], data, data['before_minutes'], now=now)
            changed = watcher.update([event], [], data, before_minutes=0, now=now)
            if not before and not changed:
                continue
            if key == 'baro':
                active = state == 'До отлёта'
                action = 'Отлёт' if active else 'Прибытие'
                message = 'Баро прибыл' if active else 'Баро улетел'
            else:
                action = 'Сброс лимита' if key == 'standing' else 'Сброс'
                message = 'Лимит репутации обновлён' if key == 'standing' else 'Сброс выполнен'
            for phase, triggered, body in (
                    ('before', before, f'{action} через {remaining(ceil(expiry - now), 0)}'),
                    ('change', changed, message)):
                receipt = f'{key}:{phase}'
                if triggered and sent.get(receipt) != identity:
                    sent[receipt] = identity
                    if not quiet:
                        alerts.append((event.name, body))
        return alerts
