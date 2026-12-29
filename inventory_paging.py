"""Page the canonical snapshot BEFORE projecting artwork, trade rules or mod text."""
from heapq import nsmallest
from math import floor, isfinite
from inventory_collation import name_key
from categories import CATEGORY_NAMES, item_category

MAX_PAGE = 100
_CATEGORIES = frozenset(key for key, _ in CATEGORY_NAMES)


def item_name(item):
    return item.name or item.game_name or item.game_ref.rsplit('/', 1)[-1]


def _valuation(items):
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
    best = nsmallest(8, valued(), key=lambda pair: (-pair[1], name_key(item_name(pair[0]))))
    return dict(totalItems=total, totalUnits=units, pricedItems=priced, unpricedItems=total-priced,
                value=floor(value*100+0.5)/100,
                top=[dict(name=item_name(i), quantity=i.quantity, price=i.sell_unit,
                          value=v, category=item_category(i)) for i, v in best],
                byCategory=sorted(groups.values(), key=lambda g: (-g['value'], g['category'])))


def query_inventory(items, args, tile):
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
    keyword = keyword.lower()
    matches = []
    total = priced = 0
    for item in items:
        if category != 'all' and item_category(item) != category:
            continue
        if keyword and not any(keyword in x.lower() for x in (item_name(item), item.slug, item.game_ref) if x):
            continue
        total += 1
        if any(v is not None and isfinite(v) for v in (item.sell_unit, item.buy_unit)):
            priced += 1
        if not summary:
            matches.append(item)
    page = min(page, max(0, (total-1)//size))
    if matches:
        if sort == 'name':
            matches.sort(key=lambda i: name_key(item_name(i)))
        else:
            attr = {'quantity':'quantity', 'sell':'sell_unit', 'buy':'buy_unit'}[sort]
            def numeric(item):
                value = getattr(item, attr)
                return value if value is not None else -1
            matches.sort(key=numeric, reverse=True)
    return dict(items=[tile(i) for i in matches[page*size:(page+1)*size]],
                total=total, priced=priced, page=page, page_size=size, valuation=_valuation(items))
