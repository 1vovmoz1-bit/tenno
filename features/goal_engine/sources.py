"""Read-only, local projection for the goal planner. Never prepares or submits an order."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from copy import deepcopy
import re
import time

from features.build_completeness import build_snapshot
from features.collection_crafting.adapter import _MASTERY_CATEGORIES
from features.collection_crafting.projection import collection_snapshot
from features.farm_routes import project_routes
from item_database import CACHE_DIR, _cached_category
from item_metadata import _normalized_ref
from item_names import localized_names
from market_stock import MAX_INVENTORY_AGE, distinct_orders, snapshot_issue
from planner import MAX_PRICE_AGE
from relic_planner_v2.bridge import relic_snapshot


def _targets(args):
    # The renderer evaluates capacity, ranks and polarities. Only public IDs
    # select data here. Never use client-provided quantities, prices or status.
    def ref(value):
        if not isinstance(value, str) or not re.fullmatch(r'/Lotus/[^\s\x00-\x1f]{1,592}', value):
            raise ValueError('Некорректный предмет цели.')
        return _normalized_ref(value)

    if not isinstance(args, dict) or set(args) - {'masteryId', 'build', 'targetId'}:
        raise ValueError('Проверь параметры целей.')
    if 'targetId' in args:
        ref(args['targetId'])
    mastery = args.get('masteryId')
    target = '' if mastery in ('', None) else ref(mastery)
    build = args.get('build')
    if build is None:
        return target, set()
    if (not isinstance(build, dict) or set(build) != {'name', 'equipment'}
            or not isinstance(build['name'], str) or not 1 <= len(build['name']) <= 80
            or not isinstance(build['equipment'], list) or not 1 <= len(build['equipment']) <= 16):
        raise ValueError('Проверь выбранный билд.')
    ids = set()
    for gear in build['equipment']:
        if (not isinstance(gear, dict) or set(gear) != {'id', 'capacity', 'slots'}
                or not isinstance(gear['slots'], list) or len(gear['slots']) > 16):
            raise ValueError('Проверь снаряжение билда.')
        ids.add(ref(gear['id']))
        for slot in gear['slots']:
            if not isinstance(slot, dict) or set(slot) != {'id', 'polarity', 'rank'}:
                raise ValueError('Проверь слоты билда.')
            if slot['id'] != '':
                ids.add(ref(slot['id']))
    return target, ids


def _orders_valid(engine, record):
    orders, session, checked = record
    return (orders is engine.orders and engine.trade.connected and session == engine.trade.session_revision
            and 0 <= time.time() - checked < 300)


def _orders(engine):
    # An empty display list before the first successful refresh is not evidence.
    record = getattr(engine, '_goal_orders', None)
    if record and _orders_valid(engine, record):
        return distinct_orders(record[0])
    return None


def _commitment(orders):
    if orders is None:
        return None
    total = 0
    for order in orders:
        if order['type'] != 'buy':
            continue
        count, price, lot = order.get('quantity'), order.get('platinum'), order.get('perTrade')
        if lot is None:
            lot = 1
        if (any(type(n) is not int or n < 1 for n in (count, price, lot))
                or lot > 6 or count % lot or price > 900000):
            return None
        total += count // lot * price
    return total if total < 2**53 else None


def _stock(engine, verified, warnings):
    try:
        orders = _orders(engine)
    except ValueError as exc:
        warnings.append(str(exc))
        orders = None
    commitment = _commitment(orders)
    if orders is None:
        warnings.append('Обнови свои ордера WFM для проверки свободного остатка и суммы заявок на покупку.')
    elif commitment is None:
        warnings.append('Сумму открытых ордеров на покупку подтвердить не удалось.')
    if not verified:
        return None, commitment
    try:
        # Without args this reads the existing reserve book on detached copies.
        stock = engine._sale_stock(orders or [], orders_known=orders is not None)
    except ValueError as exc:
        warnings.append(str(exc))
        return None, commitment
    if stock.warning and orders is not None:
        warnings.append(stock.warning)
    return stock, commitment


def _sales(stock, token, warnings):
    """Keep the original planner's variant, set, order and price checks."""
    if not stock or stock.warning:
        return []
    drafts = stock.recommend(token)
    grouped = {}
    for group in stock.groups:
        if group['choice'] == 'set':
            grouped[stock.set_items[group['slug']].key] = group
        elif group['choice'] == 'parts':
            grouped.update((part['key'], group) for part in group['parts'])
    emitted = set()
    result = []
    for draft in drafts:
        group = grouped.get(draft.item_key)
        if group:
            if group['slug'] in emitted:
                continue
            emitted.add(group['slug'])
            # Keep either choice from the existing sale planner indivisible. A
            # set has no extra physical copy: its components are its entire cost.
            parts = []
            stamps = [stock.set_items[group['slug']].price_checked]
            for part in group['parts']:
                item = stock.items[part['key']]
                if not item.game_ref.startswith('/Lotus/'):
                    break
                parts.append(dict(id=item.game_ref, stockKey=item.key, rank=item.rank, charges=item.charges,
                                  **localized_names(item), quantity=part['required']))
                stamps.append(item.price_checked)
            else:
                if len({_normalized_ref(p['id']) for p in parts}) == len(parts):
                    result.append(dict(**localized_names(group), choice=group['choice'], parts=parts,
                                       marketId=stock.set_items[group['slug']].market_id,
                                       price=group['price'] if group['choice']=='set' else group['parts_price'],
                                       stale=False, expires=min(stamps)+MAX_PRICE_AGE))
            continue
        if draft.item_key not in stock.rows:
            continue
        item = stock.items[draft.item_key]
        row = stock.rows[draft.item_key]
        if not item.game_ref.startswith('/Lotus/'):
            continue
        result.append(dict(id=item.game_ref, stockKey=item.key, charges=item.charges, **localized_names(item), rank=item.rank,
                           quantity=1 if item.bulk else row['available'], price=draft.platinum,
                           stale=False, expires=draft.based_on_time + MAX_PRICE_AGE))
    if any(row['available'] and row['price'] is None for row in stock.rows.values()):
        warnings.append('Позиции без свежей цены продажи за штуку исключены из предложений.')
    return result


def _availability(rows, owned, kind, verified):
    """Owned is physical stock. Free excludes every commitment on the sales ledger."""
    listed = sum(row['listed'] for row in rows) if all(row['listed'] is not None for row in rows) else None
    if not verified or owned is None:
        free = None
    elif owned == 0 or (kind == 'equipment' and not rows):
        free = owned
    elif not rows or listed is None:
        free = None
    else:
        free = min(owned, sum(row['free'] for row in rows))
    return dict(free=free, listed=listed, reserved=sum(row['reserved'] for row in rows),
                equipped=sum(row['equipped'] for row in rows),
                reason=' · '.join(dict.fromkeys(row['reason'] for row in rows)))


def _paths(sources):
    routes, relics, conditional = {}, {}, {}
    for source in sources:
        fields = [source.get('detail') or source.get('relic'), source.get('location'), source.get('mode')]
        if source.get('rotation'):
            fields.append('Ротация ' + source['rotation'])
        if source.get('chance') is not None:
            fields.append(f"Шанс {source['chance']:g}%")
        fields.extend(source.get('conditions') or ())
        if source.get('available') is False:
            fields.append('Сейчас недоступно')
        if source.get('kind') == 'relic' and source.get('available') is not True:
            fields.append('Проверь запас и активный разрыв')
        kind = source.get('kind')
        waiting = (source.get('available') is False or source.get('hint') or source.get('chance') == 0
                   or source.get('phase') or (kind == 'relic' and source.get('available') is not True))
        if source.get('phase'):
            fields.append('Проверь текущую фазу в маршруте')
        summary = ' · '.join(dict.fromkeys(filter(None, fields)))
        if not summary:
            continue
        if waiting:
            conditional[(('relic' if kind == 'relic' else 'farm'), summary)] = None
        else:
            (relics if kind == 'relic' else routes)[summary] = None
    return list(routes)[:5], list(relics)[:5], [dict(mode=k, detail=v) for k, v in list(conditional)[:4]]


def _needed(catalog, roots):
    pending, chosen = list(roots), set()
    while pending:
        key = pending.pop()
        if key in chosen:
            continue
        chosen.add(key)
        recipe = catalog.get(key, {}).get('recipe')
        if recipe:
            pending.extend(_normalized_ref(part['id']) for part in recipe['ingredients'])
    return chosen


def _offers(bridge, inventory, issue):
    warnings = []
    stock, commitment = _stock(bridge, not issue, warnings)
    sales = _sales(stock, inventory.fingerprint if inventory else '', warnings)
    indexed = defaultdict(list)
    if stock:
        for key, row in stock.rows.items():
            item = stock.items[key]
            # Crafting uses physical copies, even if WFM trading permission is
            # missing. Keep unknown commitments unknown and sale checks separate.
            free = (None if row['listed'] is None else
                    max(0, item.quantity - row['listed'] - row['reserved']))
            indexed[_normalized_ref(item.game_ref)].append(dict(row, free=free))
    return sales, dict(indexed), commitment, warnings


def snapshot(bridge, args, *, projections=None):
    def read(name, create):
        return projections.read(name, create) if projections else create()

    mastery, selected = _targets(args)
    with bridge.lock:
        inventory = bridge.snapshot
        catalog = bridge.catalog
        world = getattr(bridge, '_farm_world', None)
    collection = read('collection', lambda: collection_snapshot(bridge, local_only=True))
    records = {_normalized_ref(entry['id']): entry for entry in collection['items']}
    wisp = [key for key, entry in records.items() if entry['category'] == 'Warframes'
            and any((entry.get(field) or '').casefold() in ('wisp prime', 'висп прайм')
                    for field in ('name_en', 'name_ru', 'name'))]
    wisp_key = wisp[0] if len(wisp) == 1 else ''
    candidates = [key for key, entry in records.items()
                  if entry['kind'] == 'item' and entry['category'] in _MASTERY_CATEGORIES]
    if not mastery and candidates:
        mastery = min(candidates, key=lambda key: {'unmastered': 0, 'unknown': 1, 'mastered': 2}.get(
            (records[key].get('mastery') or {}).get('status'), 1))
    target = _normalized_ref(args['targetId']) if 'targetId' in args else wisp_key
    needed = _needed(records, selected | {mastery, target})
    # Match prices and relic rewards against the full catalog, before filtering.
    # Otherwise an ambiguous name could be made unique by the user's selection.
    routes = read('routes', lambda: project_routes(collection, rows=_cached_category(CACHE_DIR / 'Components.json') or (),
                            world=world, relics=relic_snapshot(bridge), catalog=catalog, cache=bridge.price_cache))
    paths = {entry['id']: entry for entry in routes['items']}
    warnings = list(routes['warnings'])
    build = read('build', lambda: build_snapshot(bridge, selected=selected)) if selected else {'items': [], 'price_ttl': None}
    gear = {_normalized_ref(item['id']): deepcopy(item) for item in build['items']
            if _normalized_ref(item['id']) in selected}
    with bridge.lock:
        if inventory is not bridge.snapshot or catalog is not bridge.catalog:
            raise ValueError('Инвентарь или каталог изменился. Обнови цели.')
        issue = snapshot_issue(bridge)
    if issue:
        warnings.append(issue)
    order_record = getattr(bridge, '_goal_orders', None)
    sales, indexed, commitment, issues = read('stock', lambda: _offers(bridge, inventory, issue))
    sales = deepcopy(sales)
    warnings.extend(issues)
    for sale in (part for row in sales for part in row.get('parts', [row])):
        key = _normalized_ref(sale['id'])
        records.setdefault(key, dict(sale, quantity=sum(row['total'] for row in indexed.get(key, ())),
                                     kind='item', category=''))
        sale['id'] = records[key]['id']
        needed.add(key)
    for key, entry in gear.items():
        stacks = entry['stacks']
        count = sum(stack['quantity'] for stack in stacks) if stacks is not None else None
        records.setdefault(key, dict(entry, quantity=count))
        entry['id'] = records[key]['id']
        if issue:
            entry.update(stacks=None, stacks_complete=False)
        elif entry['kind'] == 'mod' and stacks:
            for stack in stacks:
                ranked = [row for row in indexed.get(key, ()) if row['rank'] == stack['rank']]
                limit = _availability(ranked, stack['quantity'], 'mod', not issue)['free']
                if limit is None:
                    entry['stacks_complete'] = False
                stack['quantity'] = limit or 0

    items = []
    deadlines = []
    if not issue:
        # Use the same timestamp and age policy as the stock verifier.
        synced_at = datetime.strptime(inventory.synced_utc, '%Y-%m-%d %H:%M UTC').replace(tzinfo=timezone.utc)
        deadlines.append((synced_at + MAX_INVENTORY_AGE).timestamp())
    for key, record in records.items():
        masteryable = record['kind'] == 'item' and record['category'] in _MASTERY_CATEGORIES
        # Keep the chooser compact. Only expand the selected recipe and its descendants.
        if key not in needed and not masteryable:
            if record.get('recipe') or record['kind'] in ('component', 'blueprint'):
                items.append(dict(id=record['id'], **localized_names(record), targetable=True, choiceOnly=True))
            continue
        kind = 'equipment' if masteryable else record['kind']
        owned = record.get('quantity')
        if owned is None and record.get('owned') is True:
            owned = 1
        path = paths.get(record['id'], {})
        quote = path.get('price') or {}
        stale = bool(quote.get('stale'))
        mastery_status = None if issue else (record.get('mastery') or {}).get('status')
        origins = path.get('sources') or record.get('sources') or ()
        sources, relics, conditional = _paths(origins)
        deadlines.extend(s['expires'] for s in origins if s.get('kind') == 'relic' and s.get('available') is True
                         and type(s.get('expires')) in (int, float))
        items.append(dict(id=record['id'], kind=kind, **localized_names(record), owned=owned,
                          **_availability(indexed.get(key, ()), owned, kind, not issue),
                          masteryable=masteryable, targetable=(
                              masteryable or bool(record.get('recipe')) or kind in ('component', 'blueprint')),
                          mastered={'mastered': True, 'unmastered': False}.get(mastery_status),
                          recipe=record.get('recipe') if key in needed else None,
                          sources=sources, relics=relics, conditional=conditional, marketId=gear.get(key, {}).get('market_id') or path.get('market_id'), price=None if stale else quote.get('unit'),
                          stale=stale, expires=quote.get('expires'), stacks=gear.get(key, {}).get('stacks')))
    with bridge.lock:
        if (inventory is not bridge.snapshot or catalog is not bridge.catalog
                or order_record is not getattr(bridge, '_goal_orders', None)
                or (not issue and snapshot_issue(bridge))):
            raise ValueError('Остатки или ордера изменились. Пересчитай план.')
    order_expiry = order_record[2] + 300 if order_record and _orders_valid(bridge, order_record) else None
    return dict(items=items, sales=sales, catalog_incomplete=bool(routes.get('catalog_incomplete')),
                ordersExpire=order_expiry, build=dict(items=list(gear.values()), price_ttl=build['price_ttl']),
                balances={} if issue else getattr(inventory, 'balances', {}),
                platinum=None, buyCommitment=commitment, verified=not issue, warnings=warnings,
                sourceExpires=min(deadlines, default=None),
                defaultMasteryId=records[mastery]['id'] if mastery in candidates else '',
                synced=collection['synced'], wispId=records[wisp_key]['id'] if wisp_key else '')
