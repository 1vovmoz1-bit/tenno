"""Conservative, variant-aware Warframe Market signals. No trade execution.

The v1 statistics describe closed market orders, NOT verified completed trades.
The v2 live orders are current asking/bidding prices, NOT a transaction history.
"""
from __future__ import annotations
from dataclasses import dataclass
from statistics import median
from typing import Any
import math
import time
import urllib.parse

from categories import is_requiem_mod
from core import request_json, filter_live_orders

STATS_MAX_AGE = 20 * 60
ORDER_MAX_AGE = 90
DUMP_RATIO = .78           # one order <= 78% of peer baseline
DUMP_MIN_GAP = 3           # absolute >= 3 platinum gap


@dataclass(frozen=True)
class Insight:
    slug: str
    sell_count: int
    buy_count: int
    cheapest: float | None
    next_sell: float | None
    peer_median: float | None
    historical_median: float | None
    historical_volume: int
    historic_hours: int | None
    suspected_dump: bool
    suggested_price: int | None
    warning: str
    fetched_at: float
    history_note: str = ""


def _price(order: dict) -> float | None:
    raw, pt = order.get('platinum'), order.get('perTrade') or 1
    if not isinstance(raw, (int,float)) or isinstance(raw,bool) or not isinstance(pt,int) or pt <= 0:
        return None
    amount = raw / pt
    return float(amount) if math.isfinite(amount) and amount > 0 else None


def _weighted_median(values: list[tuple[float,int]]) -> float | None:
    ordered = sorted((value, qty) for value,qty in values if qty > 0 and math.isfinite(value) and value > 0)
    if not ordered:
        return None
    total = sum(qty for _,qty in ordered)
    lower = (total - 1) // 2
    upper = total // 2
    seen = 0
    first = last = ordered[-1][0]
    for price, qty in ordered:
        if seen <= lower < seen+qty: first = price
        if seen <= upper < seen+qty:
            last = price
            break
        seen += qty
    return round((first+last)/2, 1)


def historical_reference(payload: dict | None, item) -> tuple[float | None,int,int | None,str]:
    if not isinstance(payload,dict):
        return None,0,None,'История недоступна; используется только текущий рынок.'
    stats = (payload.get('payload') or {}).get('statistics_closed') or {}
    if not isinstance(stats,dict):
        return None,0,None,'В истории нет закрытых ордеров.'
    # An order close is not proof of an actual in-game trade.
    for window,hours in (('48hours',48),('90days',2160)):
        rows = stats.get(window) or []
        if not isinstance(rows,list): continue
        pool = []
        for row in rows:
            if not isinstance(row,dict): continue
            # No way to infer 3-charge Requiems from an unsegmented history.
            if is_requiem_mod(item):
                if item.charges is None or row.get('charges') != item.charges:
                    continue
            elif isinstance(item.max_rank,int) and item.max_rank > 0 and item.rank is not None:
                row_rank=row.get('mod_rank',row.get('rank'))
                if row_rank != item.rank:
                    continue
            med,vol = row.get('median'),row.get('volume')
            if isinstance(med,(int,float)) and not isinstance(med,bool) and isinstance(vol,(int,float)) and vol > 0 and math.isfinite(med) and med>0:
                pool.append((float(med),min(int(vol),1000000)))
        volume=sum(v for _,v in pool)
        if volume>=5 and len(pool)>=2:
            return _weighted_median(pool),volume,hours,'Оценка по медианам закрытых ордеров; сделки не подтверждены.'
    if is_requiem_mod(item):
        return None,0,None,'История без подтверждения зарядов не сравнивается с Реквиемом 3/3.'
    return None,0,None,'Недостаточно сопоставимой истории (ранг/объём).'


def evaluate(item, orders: list[dict], history: dict | None = None, now: float | None = None) -> Insight:
    sells=filter_live_orders(orders,item,'sell')
    buys=filter_live_orders(orders,item,'buy')
    prices=sorted(v for o in sells if (v:=_price(o)) is not None)
    cheap=prices[0] if prices else None
    next_low=prices[1] if len(prices)>1 else None
    baseline=float(median(prices[1:6])) if len(prices)>=4 else None
    dump=(baseline is not None and cheap is not None and
          baseline - cheap >= DUMP_MIN_GAP and cheap / baseline <= DUMP_RATIO)
    # A low outlier is NOT an automatic sell price recommendation.
    if dump:
        suggested=max(1,math.ceil(next_low)) if next_low is not None else None
        warning=(f'Возможный демпинг: один SELL по {cheap:g} пл.; '
                 f'ориентир остальных продавцов {baseline:g} пл. Не советуем повторять минимальную цену.')
    elif cheap is not None:
        suggested=max(1,math.ceil(cheap))
        warning='Аномально дешёвых одиночных SELL-объявлений по выбранному правилу не обнаружено.'
    else:
        suggested=None
        warning='Нет проверенных SELL-ордеров онлайн: цену нужно определить вручную.'
    hist,vol,hours,history_note=historical_reference(history,item)
    return Insight(item.slug,len(sells),len(buys),cheap,next_low,baseline,
                   hist,vol,hours,bool(dump),suggested,warning,
                   now if now is not None else time.time(),history_note)


def fetch_history(item) -> dict:
    slug = item if isinstance(item, str) else item.slug
    if not slug:
        raise ValueError('Предмет не сопоставлен с рынком')
    url='https://api.warframe.market/v1/items/'+urllib.parse.quote(slug,safe='')+'/statistics'
    result=request_json(url)
    if not isinstance(result,dict) or not isinstance(result.get('payload'),dict):
        raise RuntimeError('Некорректный ответ истории рынка')
    return result


def draft_warning(draft, insight: Insight | None, *, now: float | None = None) -> str | None:
    """Warnings to show before local approval, never block solely on price."""
    if insight is None or (now if now is not None else time.time())-insight.fetched_at>STATS_MAX_AGE:
        return f'{draft.name}: нет свежей аналитики SELL (проверь вручную)'
    notes=[]
    if insight.suspected_dump:
        notes.append(f'рынок: подозрение на демпинг по {insight.cheapest:g} пл.')
        if insight.suggested_price and draft.platinum <= insight.cheapest:
            notes.append(f'твоя цена {draft.platinum} повторяет демпинг; ориентир {insight.suggested_price}')
    if insight.historical_median and draft.platinum < insight.historical_median*.8:
        notes.append(f'цена {draft.platinum} ниже ориентира закрытых ордеров {insight.historical_median:g} более чем на 20%')
    if not insight.sell_count:
        notes.append('нет сопоставимых онлайн SELL для выбранного варианта')
    return f'{draft.name}: '+ '; '.join(notes) if notes else None
