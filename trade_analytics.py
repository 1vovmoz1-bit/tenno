"""Read-only trading analytics with explicit data provenance.

WFM historical *closed orders* are NOT confirmed in-game sales.
Personal finance uses only successful EE.log game_trade entries, never WFM
order closures (which would double count and might not correspond to a sale).
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
import json
import math
import os
from statistics import median
from typing import Iterable

from trade_center import canonical_item

CACHE_PATH = Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'TennoTrade' / 'market_analytics_cache.json'
COST_PATH = Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'TennoTrade' / 'trade_cost_basis.json'


def finite_positive(number):
    return isinstance(number, (int, float)) and not isinstance(number, bool) and math.isfinite(number) and number > 0


def closed_order_week(payload: dict, *, today=None):
    """Last seven UTC calendar days, estimated turnover from daily median prices.

    Statistics 'volume' refers to closed WFM orders, not verified trades.
    No rank/charges breakdown is promised by an unsegmented statistic.
    """
    if not isinstance(payload, dict):
        return None
    stats = payload.get('payload', {}).get('statistics_closed', {}) if isinstance(payload.get('payload'), dict) else {}
    rows = stats.get('90days') if isinstance(stats, dict) else None
    if not isinstance(rows, list):
        return None
    today = today or datetime.now(timezone.utc).date()
    begin = today - timedelta(days=6)
    days = {}
    for entry in rows:
        if not isinstance(entry, dict):
            continue
        try:
            stamp = datetime.fromisoformat(str(entry['datetime']).replace('Z', '+00:00'))
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=timezone.utc)
            day = stamp.astimezone(timezone.utc).date()
        except (ValueError, TypeError, KeyError, OverflowError):
            continue
        if not begin <= day <= today:
            continue
        price = entry.get('median')
        volume = entry.get('volume')
        if not finite_positive(price) or not finite_positive(volume):
            continue
        volume = int(volume)
        if not volume:
            continue
        # Repeated records for one day are not summed: this is a daily series.
        days[day] = (float(price), volume)
    if not days:
        return None
    volume = sum(count for _, count in days.values())
    turnover = sum(price * count for price, count in days.values())
    # Weighted median of daily median observations; a price indication only.
    pair = sorted(days.values())
    midpoint = volume / 2
    running = 0
    median_price = pair[-1][0]
    for price, count in pair:
        running += count
        if running >= midpoint:
            median_price = price
            break
    return {'median': round(median_price, 1), 'volume': volume,
            'turnover': round(turnover), 'days': len(days),
            'daily_volume': round(volume / 7, 1), 'last_day': max(days).isoformat()}


def _good_entry_date(entry):
    try:
        return datetime.strptime(entry['when'], '%Y-%m-%d %H:%M:%S')
    except (KeyError, ValueError, TypeError):
        return None


def _single_item_name(entry, side):
    rows = entry.get('offered') if side == 'sell' else entry.get('received')
    if not isinstance(rows, list) or len(rows) != 1:
        return 'Несколько предметов' if rows else (entry.get('name') or 'Неизвестно')
    row = rows[0]
    return str(row[0]) if isinstance(row, (list, tuple)) and len(row) == 2 else 'Неизвестно'


def personal_report(entries: Iterable[dict], costs: dict | None = None, *, period='30d', today=None):
    """Confirmed game exchanges only. Historical WFM order edits do not qualify."""
    costs = costs or {}
    now = today or datetime.now()
    days = {'1d': 1, '7d': 7, '30d': 30, 'all': None}.get(period, 30)
    cutoff = (now - timedelta(days=days)) if days is not None else None
    sales = defaultdict(lambda: {'qty': 0, 'total': 0, 'count': 0})
    purchases = defaultdict(lambda: {'qty': 0, 'total': 0, 'count': 0})
    gross = spend = count = other = 0
    sales_count = purchases_count = 0
    inquiries_count = changed_orders_count = incomplete_trades = 0
    profits = 0.0
    known_sales = 0
    unknown_sales = 0
    seen = {}
    for row in entries:
        if not isinstance(row, dict):
            continue
        moment = _good_entry_date(row)
        if moment is None or (cutoff and moment < cutoff) or moment > now + timedelta(minutes=5):
            continue
        event = row.get('event')
        if event == 'inquiry':
            inquiries_count += 1
            continue  # A WFM whisper is not an exchange.
        if event == 'wfm_changed':
            changed_orders_count += 1
            continue  # Closing a listing does not prove a sale.
        if event != 'game_trade':
            continue
        token = row.get('trade_token')
        # Avoid log replay duplicates within two minutes; distinct later trades
        # can share item/price/partner and must still be accounted for.
        if token and token in seen and abs((moment-seen[token]).total_seconds()) < 8:
            continue
        if token:
            seen[token] = moment
        direction = row.get('direction')
        amount = row.get('price')
        if not isinstance(amount, int) or isinstance(amount, bool) or amount < 0:
            incomplete_trades += 1
            continue
        if direction not in ('sell', 'buy'):
            other += 1
            continue
        name = _single_item_name(row, direction)
        count += 1
        qty = row.get('quantity')
        valid_qty = isinstance(qty, int) and not isinstance(qty, bool) and qty > 0
        grouping = sales if direction == 'sell' else purchases
        group = grouping[name]
        group['count'] += 1
        group['total'] += amount
        if valid_qty:
            group['qty'] += qty
        if direction == 'buy':
            purchases_count += 1
            spend += amount
        else:
            sales_count += 1
            gross += amount
            unit_cost = costs.get(canonical_item(name))
            if valid_qty and (finite_positive(unit_cost) or unit_cost == 0):
                profits += amount - qty * unit_cost
                known_sales += 1
            else:
                unknown_sales += 1
    def summarise(group):
        return sorted(({ 'name': name, **values } for name, values in group.items()),
                      key=lambda x: (-x['total'], x['name']))
    return {'sales': summarise(sales), 'purchases': summarise(purchases),
            'revenue': gross, 'expenses': spend, 'cash_flow': gross - spend,
            'known_profit': round(profits, 1) if known_sales else None,
            'known_sales': known_sales, 'unknown_sales': unknown_sales,
            'trades': count, 'other': other, 'sales_count': sales_count,
            'purchases_count': purchases_count, 'inquiries_count': inquiries_count,
            'changed_orders_count': changed_orders_count,
            'incomplete_trades': incomplete_trades}


class CostBasis:
    def __init__(self, path=COST_PATH):
        self.path = Path(path)
        self.values = {}
        try:
            value = json.loads(self.path.read_text(encoding='utf-8'))
            if isinstance(value, dict):
                self.values = {canonical_item(k): float(v) for k,v in value.items()
                               if isinstance(k, str) and (finite_positive(v) or v == 0)}
        except (OSError, ValueError, TypeError):
            pass

    def set(self, name, cost):
        if not name or not canonical_item(name):
            raise ValueError('Выбери предмет')
        try:
            value = float(str(cost).replace(',', '.'))
        except (ValueError, TypeError):
            raise ValueError('Введи стоимость в платине') from None
        if not math.isfinite(value) or value < 0 or value > 900000:
            raise ValueError('Стоимость должна быть от 0 до 900000 пл.')
        self.values[canonical_item(name)] = value
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_suffix('.tmp')
        try:
            temp.write_text(json.dumps(self.values, indent=2, ensure_ascii=False), encoding='utf-8')
            os.replace(temp, self.path)
        finally:
            temp.unlink(missing_ok=True)
        return value
