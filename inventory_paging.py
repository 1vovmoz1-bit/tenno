"""Page the canonical snapshot BEFORE projecting artwork, trade rules or mod text."""
from copy import copy
from hashlib import sha256
import json
from heapq import nsmallest
from math import floor, isfinite

from inventory_prices import MAX_STALE_AGE, PRICE_TTL
from snapshot_cache import _atomic_json
from inventory_collation import name_key
from item_metadata import _normalized_ref
from item_names import localized_names, public_title
from relic_contents import requiem_inventory_names
from categories import CATEGORY_NAMES, item_category

MAX_PAGE = 100
_CATEGORIES = frozenset(key for key, _ in CATEGORY_NAMES)


def inventory_names(item, metadata, market=None):
    meta = metadata.get(_normalized_ref(item.game_ref)) if metadata else None
    if names := requiem_inventory_names(item.game_ref):
        return localized_names(names, market, item, meta)
    # A late WFCD translation remains searchable without replacing a bound WFM title.
    return localized_names(market, item, meta) if item.market_id else localized_names(meta, item)


def item_name(item, metadata=None):
    # Sorting/valuation visit every stack. Project the complete label/alias
    # record only for search hits, legacy items and the eight valuation winners.
    identities = (item.key, item.market_id, item.slug, item.game_ref)
    if names := requiem_inventory_names(item.game_ref):
        return names['name_ru']
    if item.market_id:
        russian = public_title(item.name_ru, identities)
        if russian:
            return russian
    if metadata:
        meta = metadata.get(_normalized_ref(item.game_ref))
        if meta and meta.get('name_ru'):
            return inventory_names(item, metadata)['name']
    for value in (item.name_ru, item.name, item.name_en, item.game_name):
        name = public_title(value, identities)
        if name:
            return name
    return inventory_names(item, metadata)['name']


def _valuation(items, metadata):
    groups = {}
    total = units = priced = 0
    value = 0.0

    def valued():
        nonlocal total, units, priced, value
        for item in items:
            qty, unit = item.quantity, item.sell_unit
            if type(qty) is not int or qty <= 0:
                continue
            total += 1
            units += qty
            if unit is None or not isfinite(unit) or unit <= 0:
                continue
            amount = unit * qty
            value += amount
            priced += 1
            cat = item_category(item)
            group = groups.setdefault(cat, dict(category=cat, value=0, items=0, units=0))
            group['value'] += amount
            group['items'] += 1
            group['units'] += qty
            yield item, amount

    # Only eight winners are retained; do not make a parallel full inventory.
    best = nsmallest(8, valued(), key=lambda pair: (-pair[1], name_key(item_name(pair[0], metadata))))
    return dict(totalItems=total, totalUnits=units, pricedItems=priced, unpricedItems=total-priced,
                value=floor(value*100+0.5)/100,
                top=[dict(**inventory_names(i, metadata), quantity=i.quantity, price=i.sell_unit,
                          value=v, category=item_category(i), id=i.key, asset=i.game_ref,
                          rank=i.rank, charges=i.charges) for i, v in best],
                byCategory=sorted(groups.values(), key=lambda g: (-g['value'], g['category'])))


def _digest(data):
    return sha256(json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


class InventoryValuation:
    """Read-only portfolio. Saved price keys never restore a tradable identity."""
    def __init__(self, path):
        self.path = path
        self.saved = {}
        try:
            record = json.loads(path.read_text(encoding='utf-8'))
            if isinstance(record, dict) and record.get('schema') == 1:
                self.saved = record
        except (OSError, ValueError, RecursionError):
            pass

    def calculate(self, items, metadata, cache, *, bound):
        items = [i for i in items if type(i.quantity) is int and i.quantity > 0]
        identities = _digest([(i.source, i.game_ref, i.rank, i.charges) for i in items])
        stock = _digest([identities, [i.quantity for i in items]])
        keys = [cache.key(i) for i in items]
        # A restored snapshot has no market IDs until the local catalog is ready.
        prior = self.saved.get('keys')
        if (not bound and not any(keys) and self.saved.get('identities') == identities
                and isinstance(prior, list) and len(prior) == len(items)
                and all(k is None or isinstance(k, str) for k in prior)):
            keys = prior
        with cache.lock:
            now = cache.now()
            quotes = [cache.get_key(key) for key in keys]
        stamps = []
        prices = []
        reference_stamps = []
        for key, quote in zip(keys, quotes):
            if quote and (quote.get('sell') or 0) > 0:
                stamp = quote['timestamp']
                # Exact-name candidates and fallback books (which may include offline
                # listings) are for individual reference, not portfolio pricing.
                if not key.startswith('verified:') or quote.get('scope') != 'online':
                    reference_stamps.append(stamp)
                    prices.append(None)
                    continue
                stamps.append(stamp)
                prices.append((quote['sell'], quote.get('sell_per_trade', 1), stamp,
                               now - stamp <= PRICE_TTL))
            else:
                prices.append(None)

        signature = _digest(["online-asks-v3", [i.key for i in items], stock, keys, prices, reference_stamps])
        result = self.saved.get('result')
        labels = self._labels(items, metadata, prices)
        if (signature == self.saved.get('signature') and isinstance(result, dict)
                and self.saved.get('checksum') == _digest(result)
                and isinstance(result.get('top'), list) and isinstance(result.get('byCategory'), list)
                and (not bound or self.saved.get('labels') == labels)):
            return result

        def projected():
            for item, price in zip(items, prices):
                if not price and item.best_sell is None:
                    yield item
                    continue
                row = copy(item)
                row.best_sell, row.sell_per_trade = price[:2] if price else (None, 1)
                yield row

        result = _valuation(projected(), metadata)
        fresh = sum(1 for price in prices if price and price[3])
        result.update(freshItems=fresh, staleItems=len(stamps)-fresh, referenceItems=len(reference_stamps),
                      coverage=round(100*result['pricedItems']/result['totalItems'], 1) if result['totalItems'] else None,
                      oldestPrice=min(stamps, default=None), newestPrice=max(stamps, default=None),
                      freshMinutes=PRICE_TTL//60,
                      nextChange=min([t + (PRICE_TTL if now-t <= PRICE_TTL else MAX_STALE_AGE)
                                      for t in stamps] + [t + MAX_STALE_AGE for t in reference_stamps],
                                     default=None))
        self.saved = dict(schema=1, identities=identities, keys=keys, signature=signature,
                          checksum=_digest(result),
                          labels=labels, result=result)
        try:
            _atomic_json(self.path, self.saved)
        except (OSError, ValueError):
            pass  # A read-only profile can still display the current portfolio.
        return result

    @staticmethod
    def _labels(items, metadata, prices):
        return _digest([(item_name(i, metadata), item_category(i))
                        for i, price in zip(items, prices) if price])


def query_inventory(items, args, tile, *, metadata=None):
    category = args.get('category', 'all')
    sort = args.get('sort', 'name')
    keyword = args.get('keyword', '')
    size, page = args.get('page_size', MAX_PAGE), args.get('page', 0)
    summary = args.get('summary_only', False)
    if (not isinstance(category, str) or category not in _CATEGORIES or
            sort not in ('name', 'quantity', 'sell', 'buy') or
            not isinstance(keyword, str) or len(keyword) > 1024 or
            type(size) is not int or not 1 <= size <= MAX_PAGE or
            type(page) is not int or not 0 <= page <= 2**31-1 or type(summary) is not bool):
        raise ValueError('Некорректные параметры страницы инвентаря')
    keyword = keyword.strip().casefold().replace('ё', 'е')
    matches = []
    total = priced = 0
    for item in items:
        if category != 'all' and item_category(item) != category:
            continue
        if keyword:
            names = inventory_names(item, metadata)
            terms = (names['name_ru'], names['name_en'], *names['aliases'], item.slug, item.game_ref)
            if not any(keyword in text.casefold().replace('ё', 'е') for text in terms if text):
                continue
        total += 1
        if any(v is not None and isfinite(v) for v in (item.sell_unit, item.buy_unit)):
            priced += 1
        if not summary:
            matches.append(item)
    page = min(page, max(0, (total-1)//size))
    if matches:
        if sort == 'name':
            matches.sort(key=lambda i: name_key(item_name(i, metadata)))
        else:
            attr = {'quantity':'quantity', 'sell':'sell_unit', 'buy':'buy_unit'}[sort]
            def numeric(item):
                value = getattr(item, attr)
                return value if value is not None else -1
            matches.sort(key=numeric, reverse=True)
    return dict(items=[tile(i) for i in matches[page*size:(page+1)*size]],
                total=total, priced=priced, page=page, page_size=size,
                **({} if args.get('page_only') is True else {'valuation': _valuation(items, metadata)}))
