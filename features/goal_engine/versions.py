"""One generation per projection, serialized by Engine._sales_lock."""
from __future__ import annotations

from hashlib import blake2b
from secrets import token_hex
import time

from core import DETAIL_CACHE_FILE, DETAILS_TTL, load_detail_cache
from inventory_prices import PRICE_TTL, MAX_STALE_AGE
from item_database import CACHE_DIR as DATABASE, TTL
from item_metadata import DATA_DIR
from market_stock import snapshot_issue
from features.sessions_events.book import _summary
from mod_localization import CACHE_FILE
from planner import MAX_PRICE_AGE
from relic_contents import CACHE_DIR as REWARDS
from . import sources


def _stamp(path, now, ttl=None):
    try:
        stat = path.stat()
        return stat.st_mtime_ns, stat.st_size, stat.st_ino, ttl and stat.st_mtime + ttl <= now
    except FileNotFoundError:
        return None


def _digest(value):
    # Local version only. Never serialize inventory or private orders to the renderer.
    return blake2b(repr(value).encode('utf-8', 'backslashreplace'), digest_size=16).digest()


def _age(stamp, now, ttl):
    if type(stamp) in (float, int):
        return now < stamp, now >= stamp + ttl, now > stamp + MAX_PRICE_AGE, now > stamp + MAX_STALE_AGE


def _quotes(cache, now, *, relic=False):
    if cache is None:
        return None
    with cache.lock:
        rows = cache._rows if relic else cache.entries
        stamp, ttl = ('checked', cache.ttl) if relic else ('timestamp', PRICE_TTL)
        # Cache writers replace rows. Keep only the economic fields, including
        # exact variant keys and time transitions without any file writes.
        return tuple((key, row.get(stamp), row.get('sell'), row.get('buy'), row.get('scope'),
                      row.get('sell_per_trade'), row.get('buy_per_trade'), _age(row.get(stamp), now, ttl))
                     for key, row in rows.items())


def _inputs(engine, directory):
    now = time.time()
    with engine.lock:
        inv = engine.snapshot
        catalog = id(engine.catalog), len(engine.catalog), getattr(engine, '_relic_revision', 0)
        metadata = getattr(engine, 'metadata', None)
        inventory = (id(inv), getattr(inv, 'fingerprint', ''), getattr(inv, 'synced_utc', ''),
                     getattr(inv, 'verified_for_trading', False), id(metadata), len(metadata or {}))
        stacks = tuple((item.key, item.quantity, item.equipped_quantity, item.market_id, item.rank,
                        item.charges, item.tradable, item.game_tradable, item.name_ru) for item in engine.items)
        offers = tuple((item.price_checked, item.best_sell, item.sell_per_trade, getattr(item, 'price_scope', None),
                        _age(item.price_checked, now, PRICE_TTL)) for item in engine.items)
        orders = getattr(engine, '_goal_orders', None)
        order_key = orders and (sources._orders_valid(engine, orders), _digest(orders))
        trust = snapshot_issue(engine)
        world = getattr(engine, '_farm_world', None) or {}
    events = []
    for group in ('cycles', 'fissures'):
        for event in world.get(group) or ():
            row = event if isinstance(event, dict) else getattr(event, '__dict__', {})
            expiry = row.get('expiry')
            if type(expiry) in (int, float) and expiry > now and not row.get('expired'):
                events.append(tuple(row.get(k) for k in ('kind', 'key', 'state', 'tier', 'node', 'mission',
                                                         'is_hard', 'expiry')))
    files = tuple((path.name, _stamp(path, now, TTL)) for path in sorted(DATABASE.glob('*.json')))
    collection = inventory, files, _stamp(CACHE_FILE, now), _stamp(DATA_DIR, now)
    quotes = _quotes(engine.price_cache, now)
    rewards = (_stamp(REWARDS, now), _quotes(getattr(engine, 'relic_prices', None), now, relic=True))
    stock = (inventory, catalog, stacks, offers, quotes, order_key, trust, getattr(engine, '_inspected_set', None),
             *(_stamp(directory / name, now) for name in ('sale_reserves_v1.json', DETAIL_CACHE_FILE,
                                                           'prime_sets_v1.json')))
    unranked = tuple(row for row in quotes or () if row[0].endswith('|r:-|c:-'))
    return dict(collection=collection, routes=(collection, stacks, catalog, unranked, rewards, _digest(events)),
                build=(collection, stacks, catalog, quotes), stock=stock)


class Projections:
    def __init__(self, keys):
        self.keys = keys
        self.entries = {}

    def read(self, name, create):
        if name not in self.entries:
            self.entries[name] = create()
        return self.entries[name]


def read(engine, args, directory):
    if not isinstance(args, dict):
        raise ValueError('Проверь параметры целей.')
    args = dict(args)
    known = args.pop('known', None)
    if known is not None and (not isinstance(known, dict) or set(known) - {'items', 'sales', 'build'}
                              or any(not isinstance(v, str) or len(v) != 24 for v in known.values())):
        raise ValueError('Проверь версии целей.')
    mastery, selected = sources._targets(args)
    keys = _inputs(engine, directory)
    keys['build'] += (frozenset(selected),)
    keys['plan'] = mastery, args.get('targetId'), tuple(keys.values())
    previous = getattr(engine, '_goal_cache', None) if known is not None else None
    current = Projections(keys)
    if previous:
        for name, value in previous.entries.items():
            if keys[name] == previous.keys[name]:
                current.entries[name] = value
    if previous and time.time() >= previous.stock_expiry:
        current.entries.pop('stock', None)
        current.entries.pop('plan', None)
    detail_files = keys['stock'][-2:]
    if previous and previous.detail_files == detail_files and time.time() < previous.stock_expiry:
        current.stock_expiry = previous.stock_expiry
    else:
        # Cached item restrictions and set membership can expire between writes.
        now = time.time()
        sets = getattr(getattr(engine, '_prime_sets', None), '_entries', {})
        stamps = [r.get('checked') for r in sets.values() if isinstance(r, dict)]
        stamps.extend(r['timestamp'] for r in load_detail_cache().values())
        current.stock_expiry = min((t + DETAILS_TTL for t in stamps
                                    if type(t) in (float, int) and t + DETAILS_TTL > now), default=float('inf'))
    current.detail_files = detail_files
    if 'plan' not in current.entries:
        plan = sources.snapshot(engine, args, projections=current)
        check = _inputs(engine, directory)
        check['build'] += (frozenset(selected),)
        if any(keys[name] != key for name, key in check.items()):
            raise ValueError('Данные изменились во время расчёта. Обнови цели.')
        versions = {}
        old = previous and previous.entries['plan']
        for name in ('items', 'sales', 'build'):
            versions[name] = old['versions'][name] if old and old[name] == plan[name] else token_hex(12)
        current.entries['plan'] = dict(plan, versions=versions)
    engine._goal_cache = current
    plan = current.entries['plan']
    result = dict(plan, warnings=list(plan['warnings']))
    # Ranks, placement and capacity can change without changing the set of IDs.
    if selected:
        from features.build_completeness.rules import validate
        try:
            validate(args['build'], plan['build']['items'])
        except ValueError as exc:
            result['buildInvalid'] = True
            result['warnings'].append(f'Исправь сохранённый билд: {exc}')
    if current.stock_expiry < (result['sourceExpires'] or float('inf')):
        result['sourceExpires'] = current.stock_expiry
    for name, version in plan['versions'].items():
        if known and known.get(name) == version:
            result.pop(name)
    return result


def finances(engine, result):
    """Reuse the session revenue, never the running clock or an old goal balance."""
    sessions = engine.sessions
    result['finance'] = engine.goal_ledger.capture(sessions, 'snapshot')
    with sessions.lock:
        if sessions.problem:
            result['warnings'].append('Нет данных текущей сессии.')
            return
        current = sessions._current(sessions.clock())
        if not current:
            engine._goal_income = None
            result['hourly'] = None
            return
        # SessionBook replaces its ledger on every recorded trade and finish.
        rows = sessions.data['ledger']
        previous = getattr(engine, '_goal_income', None)
        if previous and previous[0] == current['id'] and previous[1] is rows:
            revenue = previous[2]
        else:
            revenue = _summary(current, rows, sessions.costs.values, sessions.wall())['revenue']
            engine._goal_income = current['id'], rows, revenue
        seconds = current['active_seconds']
        result['hourly'] = round(revenue * 3600 / seconds, 2) if seconds > 0 and revenue is not None else None
