"""Two-step handoff to the local reserve book. No WFM writes."""
import time
from uuid import uuid4

from inventory_paging import item_name
from market_stock import require_snapshot
from sales_planner import DEFAULT_RULE, ReserveBook
from .projection import sales_keys


def preview(engine, args, path):
    with engine.lock:
        engine._craft_offer = None
        require_snapshot(engine)
        snapshot = engine.snapshot
        if args.get('fingerprint') != snapshot.fingerprint:
            raise ValueError('Инвентарь изменился. Обнови коллекцию.')
        if 'build' not in args:
            needs = args.get('needs')
            if not isinstance(needs, dict) or not 1 <= len(needs) <= 500:
                raise ValueError('Нет подходящих деталей для резерва.')
            for ref, count in needs.items():
                if (not isinstance(ref, str) or not 0 < len(ref) <= 600
                        or type(count) is not int or not 0 < count <= 9999):
                    raise ValueError('Проверь состав и количество деталей.')
            keys = sales_keys(snapshot, needs)
            return _offer(engine, path, snapshot, ((ref, None, keys.get(ref), count) for ref, count in needs.items()))
        from features.build_completeness.reserves import build_keys, checked_stock
        from features.build_completeness import check_build
        from item_metadata import _normalized_ref
        requested = list(build_keys(snapshot, args['build']))
        loadout = args.get('loadout')
    check_build(engine, {'build': loadout})
    # Allocate each requested copy to a distinct target of at least its rank.
    targets = {}
    for gear in loadout['equipment']:
        for slot in gear['slots']:
            if slot['id']:
                targets.setdefault(_normalized_ref(slot['id']), []).append(slot['rank'])
    for ref, rank, _, count in requested:
        available = targets.get(_normalized_ref(ref), [])
        for _ in range(count):
            target = min((n for n in available if n >= rank), default=None)
            if target is None:
                raise ValueError('Резерв не соответствует модам выбранного билда.')
            available.remove(target)
    with checked_stock(engine, snapshot) as (stock, session):
        return _offer(engine, path, snapshot, requested, stock=stock, session=session)


def _offer(engine, path, snapshot, requested, *, stock=None, session=None):
    items = {item.key: item for item in engine.items}
    book = ReserveBook(path)
    changes, rows = {}, []
    for ref, rank, key, count in requested:
        item = items.get(key)
        if not item or key in changes or count > item.quantity:
            raise ValueError('Состав инвентаря изменился. Обнови коллекцию.')
        rule = book.items.get(key, DEFAULT_RULE)
        if count <= rule['craft']:
            continue
        if stock is not None:
            _check_increase(stock, key, rule, count)
        changes[key] = (rule, count)
        rows.append(dict(id=ref, name=item_name(item), before=rule['craft'], after=count))
        if rank is not None:
            rows[-1]['rank'] = rank
    if not rows:
        return {'rows': []}
    ticket = uuid4().hex
    engine._craft_offer = (ticket, time.monotonic() + 120, snapshot, changes, session)
    return dict(ticket=ticket, rows=rows)


def _check_increase(stock, key, rule, count):
    row = stock.rows.get(key, {})
    free = row.get('available')
    if stock.warning or type(free) is not int or free < count - rule['craft']:
        raise ValueError(stock.warning or 'Недостаточно подтверждённых свободных экземпляров с учётом резервов и SELL-ордеров.')


def confirm(engine, args, path):
    with engine.lock:
        offer = getattr(engine, '_craft_offer', None)
        if not offer or args.get('ticket') != offer[0] or args.get('confirmed') is not True:
            raise ValueError('Сначала проверь и подтверди изменения резервов.')
        engine._craft_offer = None
        _, expiry, snapshot, changes, session = offer
        require_snapshot(engine)
        if time.monotonic() >= expiry or engine.snapshot is not snapshot:
            raise ValueError('Предложение устарело. Проверь резервы заново.')
        if session is None:  # Existing collection flow, entirely local.
            return _commit(engine, path, changes)
    from features.build_completeness.reserves import checked_stock
    with checked_stock(engine, snapshot, session) as (stock, _):
        if time.monotonic() >= expiry:
            raise ValueError('Предложение устарело. Проверь резервы заново.')
        for key, (rule, count) in changes.items():
            _check_increase(stock, key, rule, count)
        return _commit(engine, path, changes)


def _commit(engine, path, changes):
    available = {item.key: item.quantity for item in engine.items}
    if any(available.get(key, 0) < count for key, (_, count) in changes.items()):
        raise ValueError('Количество изменилось. Обнови коллекцию.')
    ReserveBook(path).raise_craft(changes)
    engine._clear_plan()
    return {'changed': len(changes)}
