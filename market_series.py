"""Dated WFM closed-order summaries. Closures do not confirm in-game trades."""
from __future__ import annotations

from datetime import datetime, timezone

from market_analysis import _weighted_median
from trade_analytics import closed_order_week, finite_positive


_FIELDS = {
    'rank': ('mod_rank', 'rank'),
    'charges': ('charges',),
    'subtype': ('subtype',),
    'amber_stars': ('amber_stars', 'amberStars'),
    'cyan_stars': ('cyan_stars', 'cyanStars'),
}


def _matches(row, variant):
    # Missing segmentation is distinct from rank 0 or an empty star socket.
    for field, aliases in _FIELDS.items():
        target = variant.get(field)
        values = [row[key] for key in aliases if row.get(key) is not None]
        if not values and target is not None:
            return False
        if any(type(value) is not type(target) or value != target for value in values):
            return False
    return True


def _positive(value):
    # Keep oversized JSON integers out of float calculations.
    return isinstance(value, (int, float)) and 0 < value <= 2**53 - 1 and finite_positive(value)


def _buckets(rows, variant, now, step, count):
    if not isinstance(rows, list):
        return []
    start = now // step - count + 1
    buckets = {}
    for row in rows:
        if not isinstance(row, dict) or not _matches(row, variant):
            continue
        price, volume = row.get('median'), row.get('volume')
        if not (_positive(price) and _positive(volume) and int(volume) == volume):
            continue
        try:
            stamp = datetime.fromisoformat(row['datetime'].replace('Z', '+00:00'))
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=timezone.utc)
            at = stamp.timestamp()
        except (AttributeError, KeyError, TypeError, ValueError, OverflowError, OSError):
            continue
        bucket = at // step
        if at > now or bucket < start:
            continue
        # Latest snapshot wins. On an exact tie follow closed_order_week's last-row rule.
        if bucket not in buckets or at >= buckets[bucket]['at']:
            buckets[bucket] = dict(row, at=at, volume=int(volume))
    return [buckets[key] for key in sorted(buckets)]


def _summary(rows, expected):
    if not rows:
        return None
    points = [{key: row[key] for key in ('at', 'median', 'volume')} for row in rows]
    volume = sum(row['volume'] for row in rows)
    first, last = points[0]['median'], points[-1]['median']
    lows = [r['min_price'] for r in rows if _positive(r.get('min_price')) and r['min_price'] <= r['median']]
    highs = [r['max_price'] for r in rows if _positive(r.get('max_price')) and r['max_price'] >= r['median']]
    return {
        # Approximation: each bucket median stands for its reported closed-order volume.
        'median': _weighted_median([(r['median'], r['volume']) for r in rows]),
        'low': min(lows) if len(lows) == len(rows) else None,
        'high': max(highs) if len(highs) == len(rows) else None,
        'volume': volume,
        'trend': round(100 * (last - first) / first, 2) if len(rows) > 1 else None,
        'liquidity': round(volume / len(rows), 2),
        'coverage': len(rows),
        'expected': expected,
        'last': points[-1]['at'],
        'points': points,
    }


def summarize(payload, variant: dict, *, now: float) -> dict:
    """Include the current UTC hour/day, with no interpolation across missing buckets."""
    data = payload.get('payload') if isinstance(payload, dict) else None
    stats = data.get('statistics_closed') if isinstance(data, dict) else None
    if not isinstance(stats, dict) or not isinstance(variant, dict) or variant.keys() - _FIELDS.keys():
        return dict.fromkeys(('48h', '7d', '90d'))
    hourly = _buckets(stats.get('48hours'), variant, now, 3600, 48)
    daily = _buckets(stats.get('90days'), variant, now, 86400, 90)
    # After deduplication and future filtering, the week is the last N observed days.
    week = closed_order_week({'payload': {'statistics_closed': {'90days': daily}}},
                             today=datetime.fromtimestamp(now, timezone.utc).date())
    return {
        '48h': _summary(hourly, 48),
        '7d': _summary(daily[-week['days']:], 7) if week else None,
        '90d': _summary(daily, 90),
    }
