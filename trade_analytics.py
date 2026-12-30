"""Read-only trading analytics with explicit data provenance.

WFM historical *closed orders* are NOT confirmed in-game sales.
Personal finance uses only successful EE.log game_trade entries, never WFM
order closures (which would double count and might not correspond to a sale).
"""
from __future__ import annotations

from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
import json
import math
import os
from statistics import median
from typing import Iterable

from trade_center import name_with_rank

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


def cost_key(name):
    """Keep distinct mod ranks separate, including ranks recorded as game glyphs."""
    base, rank = name_with_rank(name)
    return f'{base} (r{rank})' if base and rank is not None else base


def _valid_cost(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and 0 <= value <= 900000)


def _quantity(value):
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


def _consume(lots, qty):
    """Consume even incomplete sales so the next sale cannot reuse these purchases."""
    if not qty:
        lots.clear()  # Unknown outflow, no reliable balance for this item.
        return None
    cost = 0
    while lots and qty:
        available, price = lots[0]
        used = min(available, qty)
        cost = cost + used * price if price is not None and cost is not None else None
        qty -= used
        if used == available:
            lots.popleft()
        else:
            lots[0] = (available - used, price)
    return None if qty else cost


def _apply_exchange(stock, row, amount, costs):
    """Track lots chronologically without assigning a bundle price to one of its items."""
    side, qty = row.get('direction'), _quantity(row.get('quantity'))
    legacy = [(row.get('name'), qty)]
    offered = row.get('offered', legacy if side == 'sell' else [])
    received = row.get('received', legacy if side == 'buy' else [])
    if not isinstance(offered, (list, tuple)) or not isinstance(received, (list, tuple)):
        return 'Неизвестно', 0, None

    items = offered if side == 'sell' else received
    single = (side in ('sell', 'buy') and len(items) == 1
              and not (received if side == 'sell' else offered))
    name = 'Несколько предметов' if len(items) > 1 or (offered and received) else 'Неизвестно'
    units, cost = 0, None
    for outgoing, lines in ((True, offered), (False, received)):
        for line in lines:
            if not isinstance(line, (tuple, list)) or len(line) != 2 or not isinstance(line[0], str):
                continue
            key, count = cost_key(line[0]), _quantity(line[1])
            if not key:
                continue
            if single:
                name = line[0].strip()
                if qty == count and amount is not None:
                    units = qty
            if outgoing:
                basis = _consume(stock[key], count)
                if units:
                    cost = units * costs[key] if key in costs else basis
            elif count:
                stock[key].append((count, amount / count if units else None))
    return name, units, cost


def _price_group():
    return {'qty': 0, 'total': 0, 'count': 0, 'priced_total': 0}


def _summarise(groups):
    units = priced_total = 0
    rows = []
    for name, values in groups.items():
        qty = values['qty']
        priced = values.pop('priced_total')
        units += qty
        priced_total += priced
        if 'known_sales' in values:
            for field in ('cost_of_sales', 'realized_profit'):
                values[field] = round(values[field], 2) if values['known_sales'] else None
        rows.append({'name': name, **values, 'average_price': round(priced / qty, 2) if qty else None})
    rows.sort(key=lambda x: (-x['total'], x['name']))
    return rows, round(priced_total / units, 2) if units else None


def personal_report(entries: Iterable[dict], costs: dict | None = None, *, period='30d', today=None, session_id=None):
    """Confirmed game exchanges only. Manual unit costs override historical FIFO lots."""
    costs = {cost_key(k): v for k, v in (costs or {}).items() if _valid_cost(v)}
    now = today or datetime.now()
    days = {'1d': 1, '7d': 7, '30d': 30, 'all': None}.get(period, 30)
    cutoff = (now - timedelta(days=days)) if days is not None else None
    sales = defaultdict(lambda: {**_price_group(), 'known_sales': 0, 'unknown_sales': 0,
                                  'cost_of_sales': 0, 'realized_profit': 0})
    purchases = defaultdict(_price_group)
    stock = defaultdict(deque)
    gross = spend = count = other = 0
    sales_count = purchases_count = 0
    inquiries_count = changed_orders_count = incomplete_trades = 0
    profits = cost_of_sales = 0.0
    known_sales = unknown_sales = 0
    seen = {}
    primary_ids = set()
    # Replay purchases AND withdrawals before the cutoff without counting their cash flows.
    # Journal order breaks ties between exchanges recorded in the same second.
    dated = [(_good_entry_date(row), row) for row in entries if isinstance(row, dict)]
    for moment, row in sorted(dated, key=lambda pair: pair[0] or datetime.min):
        if moment is None or moment > now + timedelta(minutes=5):
            continue
        in_period = cutoff is None or moment >= cutoff
        event = row.get('event')
        if event == 'inquiry':
            inquiries_count += int(in_period)
            continue  # A WFM whisper is not an exchange.
        if event == 'wfm_changed':
            changed_orders_count += int(in_period)
            continue  # Closing a listing does not prove a sale.
        if event != 'game_trade':
            continue
        token = row.get('trade_token')
        # Prefer the exact success event. Older journal entries only
        # have the detector's short-lived offer fingerprint.
        primary = row.get('event_id')
        if isinstance(primary, str) and primary:
            if primary in primary_ids:
                continue
            primary_ids.add(primary)
        elif isinstance(token, str) and token:
            if token in seen and (moment - seen[token]).total_seconds() < 8:
                continue
            seen[token] = moment
        direction = row.get('direction')
        amount = row.get('price')
        if not isinstance(amount, int) or isinstance(amount, bool) or amount < 0:
            amount = None
        name, qty, cost = _apply_exchange(stock, row, amount, costs)
        # Lots cross session boundaries. Only count the selected cash flows
        # after consuming purchases and withdrawals outside the session.
        if session_id is not None and (row.get('session_id') != session_id or
                                       row.get('session_active') is not True):
            continue
        if not in_period:
            continue
        if amount is None:
            incomplete_trades += 1
            continue
        if direction not in ('sell', 'buy'):
            other += 1
            continue
        count += 1
        group = (sales if direction == 'sell' else purchases)[name]
        group['count'] += 1
        group['total'] += amount
        if qty:
            group['qty'] += qty
            group['priced_total'] += amount
        if direction == 'buy':
            purchases_count += 1
            spend += amount
        else:
            sales_count += 1
            gross += amount
            if cost is not None:
                cost_of_sales += cost
                profits += amount - cost
                known_sales += 1
                group['known_sales'] += 1
                group['cost_of_sales'] += cost
                group['realized_profit'] += amount - cost
            else:
                unknown_sales += 1
                group['unknown_sales'] += 1
    sale_rows, average_sell = _summarise(sales)
    purchase_rows, average_buy = _summarise(purchases)
    realized = round(profits, 2) if known_sales else None
    return {'sales': sale_rows, 'purchases': purchase_rows,
            'revenue': gross, 'expenses': spend, 'cash_flow': gross - spend,
            'average_sell_price': average_sell, 'average_buy_price': average_buy,
            'cost_of_sales': round(cost_of_sales, 2) if known_sales else None,
            'realized_profit': realized, 'known_profit': realized,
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
                self.values = {cost_key(k): float(v) for k,v in value.items()
                               if isinstance(k, str) and cost_key(k) and _valid_cost(v)}
        except (OSError, ValueError, TypeError):
            pass

    def set(self, name, cost):
        if not name or not cost_key(name):
            raise ValueError('Выбери предмет')
        try:
            value = float(str(cost).replace(',', '.'))
        except (ValueError, TypeError):
            raise ValueError('Введи стоимость в платине') from None
        if not math.isfinite(value) or value < 0 or value > 900000:
            raise ValueError('Стоимость должна быть от 0 до 900000 пл.')
        updated = {**self.values, cost_key(name): value}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_suffix('.tmp')
        try:
            temp.write_text(json.dumps(updated, indent=2, ensure_ascii=False), encoding='utf-8')
            os.replace(temp, self.path)
        finally:
            temp.unlink(missing_ok=True)
        self.values = updated
        return value
