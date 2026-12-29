"""Offline fixtures for WFM v1 closed-order statistics."""
from datetime import datetime, timedelta, timezone
import unittest

from market_series import summarize


NOW = datetime(2026, 10, 12, 12, 30, tzinfo=timezone.utc)


def row(at=NOW, price=10, volume=2, **fields):
    return {'datetime': at.isoformat(), 'median': price, 'volume': volume, **fields}


def report(*, hourly=None, daily=None, variant=None):
    stats = {'48hours': hourly, '90days': daily}
    return summarize({'payload': {'statistics_closed': stats}}, variant or {}, now=NOW.timestamp())


class MarketSeriesTests(unittest.TestCase):
    def test_hourly_gaps_duplicates_and_current_hour(self):
        start = NOW.replace(minute=0) - timedelta(hours=47)
        first = row(start, 20, 1, min_price=18, max_price=24)
        last = row(NOW, 15, 4, min_price=11, max_price=17)
        result = report(hourly=[
            last, row(NOW.replace(minute=1)), row(start - timedelta(seconds=1)),
            row(start), first, row(NOW + timedelta(seconds=1)),
        ])
        self.assertEqual(result['48h'], {
            'median': 15, 'low': 11, 'high': 24, 'volume': 5,
            'trend': -25, 'liquidity': 2.5, 'coverage': 2, 'expected': 48,
            'last': NOW.timestamp(), 'points': [
                {'at': start.timestamp(), 'median': 20, 'volume': 1},
                {'at': NOW.timestamp(), 'median': 15, 'volume': 4},
            ],
        })
        self.assertIsNone(result['7d'])
        self.assertIsNone(result['90d'])

    def test_utc_calendar_boundaries_with_missing_days(self):
        today = NOW.replace(hour=0, minute=0)
        start = today - timedelta(days=89)
        week = today - timedelta(days=6)
        result = report(daily=[
            row(today, 30), row(start), row(start - timedelta(seconds=1)),
            row(week - timedelta(seconds=1)),
            row(week.astimezone(timezone(timedelta(hours=-5))), 20),
            row(NOW + timedelta(minutes=1)),
        ])
        self.assertIsNone(result['48h'])
        self.assertEqual(result['90d']['coverage'], 4)
        self.assertEqual(result['90d']['expected'], 90)
        self.assertEqual(result['90d']['points'][0]['at'], start.timestamp())
        self.assertEqual(result['7d']['points'], result['90d']['points'][-2:])
        self.assertEqual(result['7d']['expected'], 7)
        self.assertEqual(result['7d']['median'], 25)
        self.assertEqual(result['7d']['trend'], 50)

    def test_single_bucket_does_not_invent_trend_or_extrema(self):
        result = report(daily=[row(datetime(2026, 10, 3), min_price=12, max_price=0)])
        self.assertIsNone(result['7d'])
        for field in ('low', 'high', 'trend'):
            self.assertIsNone(result['90d'][field])
        self.assertEqual(result['90d']['coverage'], 1)

    def test_only_exact_variant_including_zero_and_aliases(self):
        variant = dict(rank=0, charges=3, subtype='a', amber_stars=0, cyan_stars=2)
        valid = row(mod_rank=0, charges=3, subtype='a', amberStars=0, cyanStars=2)
        rows = [valid, row(), row(**dict(variant, rank=False))]
        for field in variant:
            rows.append(row(**{key: v for key, v in variant.items() if key != field}))
            rows.append(row(**dict(variant, **{field: 'b' if field == 'subtype' else 1})))
        # A nonmatching row at the same timestamp must never overwrite the selected one.
        valid['volume'] = 7
        self.assertEqual(report(daily=rows, variant=variant)['7d']['volume'], 7)
        self.assertIsNone(report(hourly=[valid])['48h'])
        self.assertIsNone(report(hourly=[row()], variant={'rank': 0})['48h'])

    def test_malformed_and_unavailable_are_null(self):
        empty = dict.fromkeys(('48h', '7d', '90d'))
        for payload in (None, {}, {'payload': []}, {'payload': {'statistics_live': {'90days': [row()]}}}):
            self.assertEqual(summarize(payload, {}, now=NOW.timestamp()), empty)
        bad = [None, {}, row(datetime='bad'), row(volume=1.5)]
        for value in (None, True, 0, -1, '12', float('nan'), float('inf'), 10**400):
            bad.extend((row(price=value), row(volume=value)))
        self.assertEqual(report(hourly=bad, daily=bad), empty)


if __name__ == '__main__':
    unittest.main()
