"""Read-only WFM public listings, bounded by item/variant, with short memory cache.

The arithmetic average is an average of *asking* SELL prices of online orders,
not a historical completed-sale average. No authenticated WFM action is made here.
"""
from __future__ import annotations

import re
import threading
import time
from datetime import datetime, timezone
from statistics import mean, median
from urllib.parse import quote

from core import BASE, request_json

_IDENTIFIER = re.compile(r'^[a-zA-Z0-9_-]{1,128}$')
_ONLINE = {'online', 'ingame', 'in_game'}


def _variant_match(row, variant):
    for field in ('rank', 'charges', 'subtype'):
        requested = variant.get(field)
        if requested is None or requested == '':
            continue
        if field in ('rank', 'charges'):
            if type(requested) is not int or not 0 <= requested <= 100:
                return False
            actual = row.get(field)
            if actual is None and field == 'rank' and requested == 0:
                actual = 0  # WFM may omit the default unranked variant.
            if actual != requested:
                return False
        elif str(row.get(field) or '') != str(requested):
            return False
    return True


def _updated_timestamp(order):
    """WFM v2 publishes timestamps for *listings*, never confirmed trades."""
    value = order.get('updatedAt') or order.get('createdAt')
    if not isinstance(value, str) or len(value) > 48:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if parsed.tzinfo is None:
            return None
        seconds = parsed.astimezone(timezone.utc).timestamp()
        return seconds if 0 < seconds < 5000000000 else None
    except (ValueError, OverflowError, OSError):
        return None


def price_guidance(market, *, own_price, own_per_trade=1, side='sell'):
    """Conservative *asking price* comparison, never automatic repricing."""
    fallback = {'action':'insufficient','target':None,'message':'Недостаточно сопоставимых SELL онлайн.'}
    if side != 'sell' or type(own_price) not in (int,float) or not 0 < own_price <= 900000:
        return {'action':'insufficient','target':None,'message':'Совет доступен для SELL-ордера с известной ценой.'}
    if type(own_per_trade) is not int or not 1 <= own_per_trade <= 100:
        return fallback
    own = own_price / own_per_trade
    peers = sorted(market.get('peer_sell_prices') or [])
    if len(peers) < 3:
        return fallback
    # Ignore a uniquely ultra-cheap quote when at least 3 OTHER offers support
    # the market. Avoid recommending blind 1-pt undercutting of dumping orders.
    suspected_dump = len(peers) >= 4 and peers[1]-peers[0] >= 3 and peers[0] <= .75*peers[1]
    reference = peers[1:] if suspected_dump else peers
    low = reference[0]
    typical = median(reference[:min(len(reference),5)])
    if own >= low + 3 and own >= low*1.15:
        target = max(1, int(low)-1)
        return {'action':'lower','target':target*own_per_trade,
                'message':('Есть одиночный демпинг; сравниваем с остальными. ' if suspected_dump else '')+
                          f'Твоя цена выше конкурентных SELL (от {low:g} за шт.).'}
    if own + 3 <= low and own <= typical * .80:
        target = max(1, int(low)-1)
        if target > own:
            return {'action':'raise','target':target*own_per_trade,
                    'message':f'Твоя цена заметно ниже сопоставимых SELL (от {low:g} за шт.).'}
    return {'action':'hold','target':None,
            'message':('Один дешёвый ордер похож на демпинг; не стоит повторять его цену.' if suspected_dump else
                       'Твоя цена близка к текущему конкурентному диапазону.')}


def parse_market_orders(payload, *, variant=None, own_name='', max_list=12):
    data = payload.get('data') if isinstance(payload, dict) else None
    if not isinstance(data, list):
        raise ValueError('WFM не вернул список объявлений')
    variant = variant or {}
    entries = {'buy': [], 'sell': []}
    for order in data[:4000]:
        if not isinstance(order, dict) or order.get('type') not in entries:
            continue
        if not _variant_match(order, variant):
            continue
        user = order.get('user') if isinstance(order.get('user'), dict) else {}
        name = user.get('ingameName') or user.get('slug') or ''
        if not isinstance(name, str):
            name = ''
        slug = user.get('slug') if isinstance(user.get('slug'), str) else ''
        if own_name and (slug.casefold() == own_name.casefold() or name.casefold() == own_name.casefold()):
            continue
        price = order.get('platinum')
        qty = order.get('quantity')
        batch = order.get('perTrade') or 1
        if type(price) is not int or not 1 <= price <= 900000 or type(batch) is not int or batch < 1:
            continue
        if type(qty) is not int or qty < 1:
            continue
        status = str(user.get('status') or 'offline').lower()
        entries[order['type']].append({
            'name': name[:90] or 'Игрок WFM', 'slug': slug[:128],
            'status': status if status in _ONLINE else 'offline',
            'platinum': price, 'per_trade': batch, 'unit_price': round(price / batch, 2),
            'quantity': qty, 'updated_at': _updated_timestamp(order),
        })
    sell_online = [r for r in entries['sell'] if r['status'] in _ONLINE]
    buy_online = [r for r in entries['buy'] if r['status'] in _ONLINE]
    buying = sorted(entries['buy'], key=lambda r:(r['status'] not in _ONLINE, -r['unit_price']))
    # Concrete comparable offers. Always use online status and unit price,
    # and retain the order's batch size for honest price interpretation.
    top_sell_orders = sorted(sell_online, key=lambda r:(r['unit_price'],r['platinum']))[:3]
    top_buy_orders = sorted(buy_online, key=lambda r:(-r['unit_price'],r['platinum']))[:3]
    # A single seller must not count as many independent price signals.
    seller_lowest = {}
    for row in sell_online:
        seller = row['slug'].casefold() or row['name'].casefold()
        if not seller:
            continue
        seller_lowest[seller] = min(seller_lowest.get(seller, float('inf')), row['unit_price'])
    dated = [row for row in sell_online if row['updated_at'] is not None]
    if len(dated) >= 2:
        recent = sorted(dated, key=lambda r:r['updated_at'], reverse=True)[:3]
        recent_type = 'recent'
    else:
        recent = sorted(sell_online, key=lambda r:r['unit_price'])[:3]
        recent_type = 'lowest'
    return {
        'average_sell': round(mean(x['unit_price'] for x in sell_online), 1) if sell_online else None,
        'sell_online_count': len(sell_online),
        'best_sell': min((x['unit_price'] for x in sell_online), default=None),
        'best_sell_visible': min((x['unit_price'] for x in entries['sell']), default=None),
        'best_buy_visible': max((x['unit_price'] for x in entries['buy']), default=None),
        'best_buy': max((x['unit_price'] for x in buy_online), default=None),
        'peer_sell_prices': sorted(seller_lowest.values())[:100],
        'recent_sell_type': recent_type,
        'recent_sells': [{'price':r['unit_price'], 'updated_at':r['updated_at']} for r in recent],
        'sell_orders': top_sell_orders,
        'buy_online_orders': top_buy_orders,
        'buy_orders': buying[:max_list],
        'buy_total': len(buying),
        'checked': time.time(),
    }


class PublicOrderMarket:
    def __init__(self, *, loader=request_json, clock=time.time, ttl=90):
        self.loader=loader
        self.clock=clock
        self.ttl=ttl
        self.lock=threading.RLock()
        self.cache={}

    def fetch(self, *, item_id='', slug='', rank=None, charges=None, subtype=None, own_name='', force=False):
        if item_id and _IDENTIFIER.fullmatch(item_id):
            path='/orders/itemId/'+quote(item_id, safe='')
        elif slug and _IDENTIFIER.fullmatch(slug):
            path='/orders/item/'+quote(slug, safe='')
        else:
            raise ValueError('Нет достоверного идентификатора предмета WFM')
        variant={'rank':rank,'charges':charges,'subtype':subtype}
        key=(path,rank,charges,subtype,own_name.casefold())
        with self.lock:
            cached=self.cache.get(key)
            if not force and cached and self.clock()-cached[0]<self.ttl:
                return dict(cached[1])
        data=self.loader(BASE+path)
        parsed=parse_market_orders(data,variant=variant,own_name=own_name)
        parsed['checked']=self.clock()
        with self.lock:
            self.cache[key]=(self.clock(),parsed)
            if len(self.cache)>1000:
                self.cache={k:v for k,v in self.cache.items() if self.clock()-v[0]<self.ttl}
        return dict(parsed)
