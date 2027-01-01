"""Conservative, read-only estimate of realizable BUY lots on free stock."""
from collections import Counter, defaultdict
from time import time

from market_stock import inventory_variant, require_snapshot
from planner import eligible

BOOK_LIMIT = 12
UNIT_LIMIT = 600


def _curve(available, bids):
    """Best (platinum, units) for each capacity. Binary-split bounded lots."""
    cap = min(available, UNIT_LIMIT)
    curve = [(0, 0)] * (cap + 1)
    for bid in bids:
        lot = bid['per_trade']
        count = min(cap, bid['quantity']) // lot
        chunk = 1
        while count:
            take = min(count, chunk)
            size, value = take * lot, take * bid['platinum']
            for i in range(cap, size - 1, -1):
                prev, used = curve[i - size]
                curve[i] = max(curve[i], (prev + value, used + size))
            count -= take
            chunk *= 2
    return curve


def estimate(stock, market, owner, *, now=time):
    if stock.warning:
        raise ValueError(stock.warning)
    if not owner or not owner.strip():
        raise ValueError('Нужно войти в WFM для исключения своих ордеров.')
    free, identities, bundles = Counter(), {}, {}
    labels, priority = {}, Counter()
    for key, item in stock.items.items():
        row = stock.rows.get(key)
        count = row['available'] if row else item.quantity
        if not count or not eligible(item)[0]:
            continue
        try:
            identity = (item.market_id, *inventory_variant(item))
        except ValueError:
            continue
        if row:
            identities[key] = identity
        else:
            bundles[item.slug] = identity
        free[identity] += count
        labels[identity] = item.name_ru or item.name_en or item.name
        priority[identity] += count * ((row or {}).get('price') or 0)

    groups = []
    for group in stock.groups:
        root = bundles.get(group['slug'])
        if not root:
            continue
        parts = Counter()
        for part in group['parts']:
            if part['key'] not in identities:
                break
            parts[identities[part['key']]] += part['required']
        else:
            if parts and root not in parts:
                groups.append((root, parts))
                priority[root] = max(priority[root], free[root] * (group.get('price') or 0))

    # Keep a complete set near its parts in the bounded sample.
    linked = {k: family for root, parts in groups for family in [[root, *parts]] for k in family}
    targets = {}
    for key in sorted(free, key=lambda k: -priority[k]):
        for member in linked.get(key, [key]):
            targets.setdefault(member[0], None)
        if len(targets) >= BOOK_LIMIT:
            break
    books = {}
    for mid in list(targets)[:BOOK_LIMIT]:
        try:
            books[mid] = market.online_bids(mid, owner)
        except (OSError, RuntimeError, ValueError):
            # Do not keep hammering a failing service. Earlier books may still be useful.
            break
    stamp = now()
    curves, checks = {}, []
    for key, count in free.items():
        mid, *variant = key
        if mid not in books:
            continue
        checked, rows = books[mid]
        if not 0 <= stamp - checked < market.ttl:
            continue
        checks.append(checked)
        bids = [r for r in rows if [r[k] for k in ('rank','charges','subtype')] == variant]
        curves[key] = _curve(count, bids[:40])

    def quote(key, count):
        curve = curves.get(key)
        return curve[min(count, UNIT_LIMIT)] if curve else (0, 0)

    # Deduct components once across competing sets. Compare each whole-lot
    # option against the bid value lost on the remaining individual parts.
    remaining = free.copy()
    selected = {}
    for root, parts in groups:
        limit = min(free[root], UNIT_LIMIT, *(remaining[k] // n for k, n in parts.items()))
        def gain(count):
            value, used = quote(root, count)
            loss = sum(quote(k, remaining[k])[0] - quote(k, remaining[k] - used*n)[0]
                       for k, n in parts.items())
            return value - loss, -used
        _, negative = max(gain(n) for n in range(limit + 1))
        if negative:
            selected[root] = quote(root, -negative)
            for k, n in parts.items():
                remaining[k] += negative*n
    selected.update({k: quote(k, remaining[k]) for k in set(identities.values())})
    rows = sorted([dict(id=k[0], name=labels[k], rank=k[1], charges=k[2], quantity=n, value=v)
                   for k, (v, n) in selected.items() if v], key=lambda r: (-r['value'], r['name']))
    return dict(total=len(free), checked=len(checks), matched=len(rows), top=rows[:3],
                value=sum(r['value'] for r in rows) if checks else None,
                oldest=min(checks, default=None), ttl=market.ttl)


def liquidity(engine):
    client = engine.trade
    with engine.lock:
        require_snapshot(engine)
        if not client.connected:
            raise ValueError('Войди в WFM, чтобы проверить занятые остатки.')
        token = engine.snapshot.fingerprint, client.session_revision
        owner = client.username
    orders = client.my_orders()
    stock = engine._sale_stock(orders)
    result = estimate(stock, engine.public_order_market, owner)
    with engine.lock:
        require_snapshot(engine)
        if not client.connected or token != (engine.snapshot.fingerprint, client.session_revision):
            raise ValueError('Снимок или аккаунт изменился. Повтори проверку.')
    return result
