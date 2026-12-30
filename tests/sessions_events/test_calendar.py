"""Calendar and alerts using only in-memory public fixtures and fixed clocks."""
from dataclasses import asdict
from datetime import datetime, timezone
import time
import unittest
from unittest.mock import patch

from features.sessions_events.calendar import (
    CalendarWatcher, calendar_rows, current_settings, normalize_settings, update_settings,
)
from world_events import normalize


MONDAY = datetime(2024, 1, 1, tzinfo=timezone.utc).timestamp()
DAY = 86400


def baro(active):
    cycles, _ = normalize({'voidTrader': {
        'active': active, 'activation': MONDAY, 'expiry': MONDAY + 2 * DAY,
        'location': 'Реле',
    }})
    return {'cycles': [asdict(event) for event in cycles]}


def rows(world=None, settings=None, now=MONDAY):
    return {row['key']: row for row in calendar_rows(world, settings, now=now)}


class Calendar(unittest.TestCase):
    def test_exact_utc_reset_on_monday_and_year_boundary(self):
        before, after = rows(now=MONDAY - 0.1), rows()
        self.assertEqual(list(before), ['daily', 'weekly', 'baro', 'standing'])
        for key in ('daily', 'weekly', 'standing'):
            self.assertEqual(before[key]['expiry'], MONDAY)
        self.assertEqual(after['weekly']['expiry'], MONDAY + 7 * DAY)
        self.assertEqual(after['daily']['expiry'], MONDAY + DAY)
        self.assertEqual(after['standing']['expiry'], MONDAY + DAY)
        self.assertIsNone(after['baro']['expiry'])

    def test_baro_from_real_world_event_format_only_until_expiry(self):
        arrival = rows(baro(False), now=MONDAY - 1)['baro']
        departure = rows(baro(True))['baro']
        self.assertEqual((arrival['state'], arrival['expiry']), ('До прибытия', MONDAY))
        self.assertEqual((departure['state'], departure['expiry'], departure['subtitle']),
                         ('До отлёта', MONDAY + 2 * DAY, 'Реле'))
        self.assertIsNone(rows(baro(False))['baro']['expiry'])
        for bad in (None, True, '2024', float('nan'), float('inf'), MONDAY * 1000):
            world = baro(True)
            world['cycles'][0]['expiry'] = bad
            self.assertIsNone(rows(world)['baro']['expiry'])

    def test_manual_counter_zero_is_known_and_rollover_preserves_only_limit_and_name(self):
        saved = update_settings({}, dict(standing_name='Тест', standing_limit=7000,
                                         standing_remaining=0), now=MONDAY - 1)
        self.assertEqual(saved['standing_day'], '2023-12-31')
        self.assertEqual(rows(settings=saved, now=MONDAY - 1)['standing']['subtitle'],
                         'Тест · Осталось 0 из 7 000')
        self.assertEqual(rows(settings=saved)['standing']['subtitle'],
                         'Тест · Остаток неизвестен · Лимит 7 000')
        updated = update_settings(saved, {'daily': True}, now=MONDAY)
        self.assertIsNone(updated['standing_remaining'])
        self.assertIsNone(updated['standing_day'])
        self.assertIsNone(normalize_settings({'standing_remaining': 20})['standing_remaining'])
        entered = update_settings(updated, {'standing_remaining': 400}, now=MONDAY)
        self.assertEqual(current_settings(entered, now=MONDAY)['standing_remaining'], 400)
        changed = update_settings(entered, {'standing_name': 'Другой'}, now=MONDAY)
        self.assertIsNone(changed['standing_limit'])
        self.assertIsNone(changed['standing_remaining'])
        self.assertIsNone(changed['standing_day'])

    def test_strict_edits_and_safe_loading(self):
        self.assertFalse(any(normalize_settings({})[k] for k in ('daily', 'weekly', 'baro', 'standing')))
        invalid = [
            {'before_minutes': 0}, {'before_minutes': 121}, {'before_minutes': True},
            {'quiet_start': '24:00'}, {'quiet_end': '01:60'}, {'daily': 1},
            {'standing_name': 'x' * 49}, {'standing_name': 'a\nb'},
            {'standing_remaining': -1}, {'standing_limit': False}, {'standing_limit': 2**31},
            {'standing_remaining': 3, 'standing_limit': 2},
            {'standing_day': '2024-01-01'}, {'unexpected': 'value'},
        ]
        for edit in invalid:
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                update_settings({}, edit, now=MONDAY)
        self.assertEqual(normalize_settings(dict(daily=1, quiet_start='90:00',
                                                 standing_day='2024-02-31')),
                         normalize_settings(None))


class Alerts(unittest.TestCase):
    def setUp(self):
        self.watch = CalendarWatcher()
        self.sent = {}

    def tick(self, now, world=None, **options):
        return self.watch.update(world, options, self.sent, now=now)

    def test_first_silent_before_once_restart_then_reset_once(self):
        on = dict(daily=True, weekly=True, standing=True)
        self.assertEqual(self.tick(MONDAY - 300, **on), [])
        before = self.tick(MONDAY - 299, **on)
        self.assertEqual([x[0] for x in before], ['Ежедневный сброс', 'Недельный сброс', 'Репутация'])
        self.assertIn('4 мин 59 с', before[0][1])
        self.watch = CalendarWatcher()
        self.assertEqual(self.tick(MONDAY - 100, **on), [])
        self.assertEqual(self.tick(MONDAY - 1, **on), [])
        self.assertEqual(len(self.tick(MONDAY, **on)), 3)
        self.assertEqual(self.tick(MONDAY + 1, **on), [])
        self.assertEqual(len(self.sent), 6)

    def test_disabled_then_enabled_and_independent_standing(self):
        self.assertEqual(self.tick(MONDAY - 301), [])
        self.assertEqual(self.tick(MONDAY - 300, standing=True), [])
        self.assertEqual(self.tick(MONDAY - 299, standing=True, before_minutes=1), [])
        self.assertEqual(self.tick(MONDAY - 60, standing=True, before_minutes=1),
                         [('Репутация', 'Сброс лимита через 1 мин 00 с')])
        self.assertEqual(self.tick(MONDAY), [])

    def test_baro_waits_for_confirmed_new_phase_even_after_missing_feed(self):
        arrival, active = baro(False), baro(True)
        self.assertEqual(self.tick(MONDAY - 301, arrival, baro=True), [])
        self.assertIn('Прибытие', self.tick(MONDAY - 300, arrival, baro=True)[0][1])
        self.assertEqual(self.tick(MONDAY, arrival, baro=True), [])
        self.assertEqual(self.tick(MONDAY + 1, None, baro=True), [])
        self.assertEqual(self.tick(MONDAY + 2, active, baro=True), [('Баро Ки’Тир', 'Баро прибыл')])
        self.assertEqual(self.tick(MONDAY + 5, active, baro=True), [])
        self.tick(MONDAY + 2 * DAY - 301, active, baro=True)
        self.assertIn('Отлёт', self.tick(MONDAY + 2 * DAY - 300, active, baro=True)[0][1])
        self.assertEqual(self.tick(MONDAY + 2 * DAY, None, baro=True), [])

    @patch('features.sessions_events.calendar.localtime')
    def test_quiet_uses_local_clock_consumes_receipt_and_does_not_replay(self, local):
        local.return_value = time.gmtime(MONDAY + 22 * 3600)
        on = dict(daily=True, quiet_enabled=True, quiet_start='22:00', quiet_end='08:00')
        self.tick(MONDAY - 301, **on)
        self.assertEqual(self.tick(MONDAY - 300, **on), [])
        self.assertIn('daily:before', self.sent)
        self.watch = CalendarWatcher()
        local.return_value = time.gmtime(MONDAY + 8 * 3600)
        self.tick(MONDAY - 50, **on)
        self.assertEqual(self.tick(MONDAY - 49, **on), [])
        self.assertEqual(len(self.tick(MONDAY, **on)), 1)
        local.assert_called_with(MONDAY)

    @patch('features.sessions_events.calendar.localtime')
    def test_daytime_overnight_and_all_day_silence(self, local):
        for start, end, hour in [('10:00', '17:00', 11), ('21:00', '05:00', 4),
                                 ('00:00', '00:00', 9)]:
            local.return_value = time.gmtime(MONDAY + hour * 3600)
            self.watch, self.sent = CalendarWatcher(), {}
            on = dict(weekly=True, quiet_enabled=True, quiet_start=start, quiet_end=end)
            self.tick(MONDAY - 301, **on)
            self.assertEqual(self.tick(MONDAY - 300, **on), [])
            self.assertEqual(self.tick(MONDAY, **on), [])
            self.assertEqual(len(self.sent), 2)
