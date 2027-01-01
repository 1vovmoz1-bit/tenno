"""Read-only WFM public listings, bounded by item/variant, with short memory cache.

The arithmetic average is an average of *asking* SELL prices of online orders,
not a historical completed-sale average. No authenticated WFM action is made here.
"""
from __future__ import annotations

import re
import threading
import time
from collections import OrderedDict
from concurrent.futures import Future
from datetime import datetime, timezone
from statistics import mean, median
from urllib.parse import quote

from core import BASE, request_json

_IDENTIFIER = re.compile(r'^[a-zA-Z0-9_-]{1,128}$')
_ONLINE = {'online', 'ingame', 'in_game'}


def _variant_match(row, variant, *, exact=False):
    for field in ('rank', 'charges', 'subtype', 'amber_stars', 'cyan_stars'):
        requested = variant.get(field)
        if requested is None or requested == '':
            continue
        if field != 'subtype':
            if type(requested) is not int or not 0 <= requested <= 100:
                return False
            actual = row.get(field)
            if not exact and actual is None and field == 'rank' and requested == 0:
                actual = 0  # WFM may omit the default unranked variant.
            if type(actual) is not int or actual != requested:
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


def _listings(payload, *, item_id=None):
    data = payload.get('data') if isinstance(payload, dict) else None
    if not isinstance(data, list) or payload.get('error'):
        raise ValueError('WFM не вернул список объявлений')
    entries = []
    for order in data:
        if not isinstance(order, dict) or order.get('type') not in ('buy', 'sell') or order.get('visible') is False:
            continue
        user = order.get('user') if isinstance(order.get('user'), dict) else {}
        name = user.get('ingameName') or user.get('slug') or ''
        if not isinstance(name, str):
            name = ''
        slug = user.get('slug') if isinstance(user.get('slug'), str) else ''
        price = order.get('platinum')
        qty = order.get('quantity')
        batch = order.get('perTrade')
        if batch is None:
            batch = 1
        if type(price) is not int or not 1 <= price <= 900000 or type(batch) is not int or not 1 <= batch <= 6:
            continue
        if type(qty) is not int or qty < 1:
            continue
        status = str(user.get('status') or '').lower()
        listing = {
            'name': name[:90] or 'Игрок WFM', 'slug': slug[:128],
            'status': status if status == 'offline' or status in _ONLINE else 'unknown',
            'platinum': price, 'per_trade': batch, 'unit_price': round(price / batch, 2),
            'quantity': qty, 'updated_at': _updated_timestamp(order),
            'subtype': order.get('subtype') if isinstance(order.get('subtype'), str) else None,
            'link': 'https://warframe.market/profile/' + quote(slug, safe='') if _IDENTIFIER.fullmatch(slug) else None,
        }
        for field, remote in (('rank', 'rank'), ('charges', 'charges'),
                              ('amber_stars', 'amberStars'), ('cyan_stars', 'cyanStars')):
            value = order.get(remote)
            if value is not None and (type(value) is not int or value < 0):
                break
            listing[field] = value
        else:
            if item_id and order['type']=='buy' and order.get('visible') is True and (
                    order.get('itemId', item_id) == item_id and
                    (order.get('subtype') is None or isinstance(order['subtype'], str))):
                listing['_verified_bid'] = True
            entries.append((order['type'], listing))
    return entries


def _summarize(listings, *, variant, own_name, max_list, include_book=False, exact_variant=False):
    entries = {'buy': [], 'sell': []}
    own = own_name.casefold()
    for side, row in listings:
        if own and own in (row['slug'].casefold(), row['name'].casefold()):
            continue
        if _variant_match(row, variant, exact=include_book or exact_variant):
            entries[side].append({k:v for k,v in row.items() if k != '_verified_bid'} if '_verified_bid' in row else row)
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
    result = {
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

    if include_book:
        selling = sorted(entries['sell'], key=lambda r: (r['status'] not in _ONLINE, r['unit_price']))
        def book_rows(sorted_rows):
            return [dict(row, unit_price=row['platinum'] / row['per_trade']) for row in sorted_rows[:40]]
        result.update(buyers=book_rows(buying), sellers=book_rows(selling), sell_total=len(selling))
    return result


def parse_market_orders(payload, *, variant=None, own_name='', max_list=12):
    return _summarize(_listings(payload), variant=variant or {}, own_name=own_name, max_list=max_list)


class SnapshotCache:
    """Bounded single-flight cache shared by public order and statistics readers."""
    def __init__(self, *, ttl, clock=time.time, limit=100):
        self.limit = limit
        self.clock = clock
        self.ttl = ttl
        self.lock = threading.RLock()
        self.cache = OrderedDict()
        self.pending = {}
        self.retry = set()

    def _snapshot(self, path, load, force):
        with self.lock:
            cached = self.cache.get(path)
            if not force and cached and path not in self.retry and 0 <= self.clock() - cached[0] < self.ttl:
                self.cache.move_to_end(path)
                return cached
            future = self.pending.get(path)
            if future is None:
                self.pending[path] = future = Future()
                leader = True
            else:
                leader = False
        if not leader:
            return future.result()
        try:
            rows = load()
            snapshot = self.clock(), rows
            with self.lock:
                self.retry.discard(path)
                self.cache[path] = snapshot
                self.cache.move_to_end(path)
                while len(self.cache) > self.limit or sum(len(value[1]) for value in self.cache.values()) > 24000:
                    removed, _ = self.cache.popitem(last=False)
                    self.retry.discard(removed)
            future.set_result(snapshot)
            return snapshot
        except Exception as exc:
            with self.lock:
                if path in self.cache:
                    self.retry.add(path)
            future.set_exception(exc)
            raise
        finally:
            with self.lock:
                del self.pending[path]

    def get(self, path, load, *, force=False, allow_stale=False):
        stale = False
        try:
            checked, rows = self._snapshot(path, load, force)
        except (OSError, RuntimeError, ValueError):
            with self.lock:
                cached = self.cache.get(path)
            if not allow_stale or cached is None:
                raise
            checked, rows = cached
            stale = True
        return checked, rows, stale


class PublicOrderMarket:
    def __init__(self, *, loader=request_json, clock=time.time, ttl=90):
        self.loader = loader
        self.ttl = ttl
        self.snapshots = SnapshotCache(clock=clock, ttl=ttl)

    def _book(self, path, item_id):
        return _listings(self.loader(BASE + path), item_id=item_id)

    def online_bids(self, item_id, owner):
        """Cache only bids with explicit visibility and identifiable counterparties."""
        if not _IDENTIFIER.fullmatch(item_id):
            raise ValueError('Нет достоверного идентификатора предмета WFM')
        path = '/orders/itemId/' + item_id

        checked, book, _ = self.snapshots.get(path, lambda: self._book(path, item_id))
        rows = [r for side, r in book if side == 'buy' and r.get('_verified_bid')
                and r['status'] in _ONLINE and r['name'] != 'Игрок WFM'
                and r['amber_stars'] is None and r['cyan_stars'] is None]
        # One offer per buyer and exact variant, even on duplicate API rows.
        bids = {}
        for r in sorted(rows, key=lambda x: -x['platinum'] / x['per_trade']):
            if owner.casefold() not in (r['slug'].casefold(), r['name'].casefold()):
                bids.setdefault((r['name'].casefold(), r['rank'], r['charges'], r['subtype']), r)
        return checked, list(bids.values())

    def fetch(self, *, item_id='', slug='', rank=None, charges=None, subtype=None, own_name='', force=False,
              amber_stars=None, cyan_stars=None, include_book=False, allow_stale=False, exact_variant=False):
        if item_id and _IDENTIFIER.fullmatch(item_id):
            path = '/orders/itemId/' + quote(item_id, safe='')
        elif slug and _IDENTIFIER.fullmatch(slug):
            path = '/orders/item/' + quote(slug, safe='')
        else:
            raise ValueError('Нет достоверного идентификатора предмета WFM')
        checked, rows, stale = self.snapshots.get(
            path, lambda: self._book(path, item_id), force=force, allow_stale=allow_stale)
        variant = {'rank': rank, 'charges': charges, 'subtype': subtype,
                   'amber_stars': amber_stars, 'cyan_stars': cyan_stars}
        result = _summarize(rows, variant=variant, own_name=own_name, max_list=12,
                            include_book=include_book, exact_variant=exact_variant)
        result['checked'] = checked
        if include_book:
            result.update(stale=stale, ttl=self.ttl)
        return result
