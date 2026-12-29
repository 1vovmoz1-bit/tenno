"""Two-step handoff to the existing sales reserve book. No WFM calls."""
import time
from uuid import uuid4

from inventory_paging import item_name
from market_stock import require_snapshot
from sales_planner import DEFAULT_RULE, ReserveBook
from .projection import sales_keys


def preview(engine, args, path):
    engine._craft_offer = None
    require_snapshot(engine)
    snapshot = engine.snapshot
    if args.get('fingerprint') != snapshot.fingerprint:
        raise ValueError('Инвентарь изменился. Обнови коллекцию.')
    needs = args.get('needs')
    if not isinstance(needs, dict) or not 1 <= len(needs) <= 500:
        raise ValueError('Нет подходящих деталей для резерва.')
    for ref, count in needs.items():
        if (not isinstance(ref, str) or not 0 < len(ref) <= 600
                or type(count) is not int or not 0 < count <= 9999):
            raise ValueError('Проверь состав и количество деталей.')
    keys = sales_keys(snapshot, needs)
    items = {item.key: item for item in engine.items}
    book = ReserveBook(path)
    changes, rows = {}, []
    for ref, count in needs.items():
        key = keys.get(ref)
        item = items.get(key)
        if not item or key in changes or count > item.quantity:
            raise ValueError('Состав инвентаря изменился. Обнови коллекцию.')
        rule = book.items.get(key, DEFAULT_RULE)
        if count <= rule['craft']:
            continue
        changes[key] = (rule, count)
        rows.append(dict(id=ref, name=item_name(item), before=rule['craft'], after=count))
    if not rows:
        return {'rows': []}
    ticket = uuid4().hex
    engine._craft_offer = (ticket, time.monotonic() + 120, snapshot, changes)
    return dict(ticket=ticket, rows=rows)


def confirm(engine, args, path):
    offer = getattr(engine, '_craft_offer', None)
    if not offer or args.get('ticket') != offer[0] or args.get('confirmed') is not True:
        raise ValueError('Сначала проверь и подтверди изменения резервов.')
    engine._craft_offer = None
    _, expiry, snapshot, changes = offer
    require_snapshot(engine)
    if time.monotonic() >= expiry or engine.snapshot is not snapshot:
        raise ValueError('Предложение устарело. Проверь резервы заново.')
    available = {item.key: item.quantity for item in engine.items}
    if any(available.get(key, 0) < count for key, (_, count) in changes.items()):
        raise ValueError('Количество изменилось. Обнови коллекцию.')
    ReserveBook(path).raise_craft(changes)
    engine._clear_plan()
    return {'changed': len(changes)}
