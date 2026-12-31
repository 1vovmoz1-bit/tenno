"""Translate the sales planner's available stock into a limit for one WFM listing."""
from datetime import datetime, timedelta, timezone

from categories import is_requiem_mod


MAX_INVENTORY_AGE = timedelta(hours=24)
POST_TRADE_BLOCK = 'После игрового обмена синхронизируй инвентарь заново.'
_VARIANT_FIELDS = ('rank', 'charges', 'subtype')


class UnverifiedStarsError(ValueError):
    """Unsupported sculpture variant, scoped to this market item."""


def _variant(data):
    rank, charges, subtype = (data.get(key) for key in _VARIANT_FIELDS)
    if any(value is not None and (type(value) is not int or value < 0)
           for value in (rank, charges)):
        raise ValueError('Ранг или заряды варианта не подтверждены.')
    if subtype is not None and (not isinstance(subtype, str) or not subtype.strip()):
        raise ValueError('Подтип товара не подтверждён.')
    return rank, charges, subtype


def snapshot_issue(engine):
    """One clock and trust policy for previews, edits and each SELL write."""
    snapshot = engine.snapshot
    if engine._restored_inventory:
        return 'Сохранённый снимок доступен только для просмотра. Синхронизируй инвентарь.'
    if (snapshot is None or snapshot.verified_for_trading is not True
            or not isinstance(snapshot.fingerprint, str) or not snapshot.fingerprint.strip()):
        return 'Отсутствует полный инвентарь или получен неполный снимок. Синхронизируй инвентарь.'
    if engine._sales_changed_at < 0:
        return 'Не удалось прочитать время последней продажи. Проверь локальные данные.'
    if engine._sales_dirty:
        return POST_TRADE_BLOCK
    try:
        stamp = datetime.strptime(snapshot.synced_utc, '%Y-%m-%d %H:%M UTC').replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return 'Время игрового снимка неизвестно. Синхронизируй инвентарь.'
    if not timedelta(0) <= datetime.now(timezone.utc) - stamp <= MAX_INVENTORY_AGE:
        return 'Для продажи нужен игровой снимок за последние 24 часа. Проверь время синхронизации.'
    return ''


def require_snapshot(engine):
    issue = snapshot_issue(engine)
    if issue:
        raise ValueError(issue)


def distinct_orders(orders):
    """A repeated private order is one commitment. Conflicting copies are unsafe."""
    if not isinstance(orders, list):
        raise ValueError('Не удалось проверить собственные ордера WFM.')
    seen = {}
    for order in orders:
        if not isinstance(order, dict) or order.get('type') not in ('sell', 'buy'):
            raise ValueError('Не удалось определить тип собственного ордера WFM.')
        oid = order.get('id')
        if not isinstance(oid, str) or not oid.strip():
            raise ValueError('WFM не вернул ID собственного ордера.')
        if order['type'] == 'sell':
            if (not isinstance(order.get('itemId'), str) or not order['itemId']
                    or type(order.get('quantity')) is not int or order['quantity'] <= 0):
                raise ValueError('Не удалось проверить предмет или количество в ордере WFM.')
            _variant(order)
            for field in ('amberStars', 'cyanStars'):
                stars = order.get(field)
                if stars is not None and (type(stars) is not int or stars < 0):
                    raise ValueError('Некорректное количество звёзд в собственном ордере WFM.')
        if oid in seen and seen[oid] != order:
            raise ValueError('WFM вернул разные данные для одного ордера.')
        seen[oid] = order
    return list(seen.values())


def matches_variant(order, target):
    """Use the same WFM variant identity both when charging and replacing an order."""
    if any(order.get(field) is not None for field in ('amberStars', 'cyanStars')):
        raise UnverifiedStarsError('Инвентарь не подтверждает вариант со звёздами собственного SELL-ордера.')
    rank, charges, subtype = _variant(order)
    # WFM may omit rank 0. Charges and subtypes do not have a safe default.
    if (rank or 0) != (target[0] or 0):
        return False
    if any((one is None) != (other is None) for one, other in ((charges, target[1]), (subtype, target[2]))):
        raise ValueError('Вариант собственного SELL-ордера не подтверждён. Проверь его на WFM.')
    return charges == target[1] and subtype == target[2]


def _orders_for_stock(orders, item_id, target, exclude_id):
    """Keep every distinct private order except the exact SELL being replaced."""
    rows = distinct_orders(orders)
    if not exclude_id:
        return rows
    replaced = next((order for order in rows if order['id'] == exclude_id), None)
    if not replaced:
        raise ValueError('Изменяемый SELL-ордер отсутствует в списке собственных ордеров WFM.')
    if (replaced['type'] != 'sell' or replaced.get('itemId') != item_id
            or not matches_variant(replaced, target)):
        raise ValueError('Изменяемый SELL-ордер не относится к выбранному варианту товара.')
    return [order for order in rows if order is not replaced]


def inventory_variant(item):
    rank = item.rank if type(item.max_rank) is int else None
    if is_requiem_mod(item):
        if (type(item.rank) is not int or type(item.charges) is not int
                or not 0 <= item.charges <= 3 or item.charges != 3 - item.rank):
            raise ValueError('Заряды не удалось определить из инвентаря.')
        charges = item.charges if type(item.max_charges) is int else None
        if rank is None and charges is None:
            raise ValueError('Каталог WFM не подтверждает вариант Реквиема по рангу или зарядам.')
        return rank, charges, None
    return rank, None, None


def variant_capacity(stock, item_id, target, slug, *, inventory_key=None):
    if stock.warning:
        raise ValueError(stock.warning)
    maximum = 0
    matched = False
    reasons = []
    for key, item in stock.items.items():
        # An inventory click selects one physical stack. The market terminal
        # selects a variant and can use all of its interchangeable stacks.
        if item.market_id != item_id or (inventory_key is not None and key != inventory_key):
            continue
        try:
            physical = inventory_variant(item)
        except ValueError as exc:
            reasons.append(str(exc))
            continue
        rank = 0 if target[0] is None and physical[0] is not None else target[0]
        if physical != (rank, target[1], target[2]):
            continue
        matched = True
        if item.source == 'PrimeSet':
            group = next((g for g in stock.groups if g['slug'] == item.slug), None)
            if (not group or not group['known'] or not group['parts'] or item.tradable is not True
                    or type(group['available']) is not int or group['available'] != item.quantity):
                raise ValueError('Состав и свободный остаток комплекта не подтверждены планировщиком.')
            return item.quantity, f'Проверенные комплекты с учётом резервов деталей и ордеров: {item.quantity}.'
        row = stock.rows[key]
        value = row['available']
        if type(value) is not int or value < 0:
            raise ValueError(row['reason'] or 'Свободный остаток не подтверждён планировщиком.')
        maximum += value  # The planner has already charged all reservations and private SELL orders.
        if row['reason'] and row['reason'] not in reasons:
            reasons.append(row['reason'])
    if not matched:
        group = next((g for g in stock.groups if g['slug'] == slug), None)
        if group is not None:
            raise ValueError(group['reason'] or 'Недостаточно свободных проверенных деталей комплекта.')
        raise ValueError(next(iter(reasons), 'Нет проверенного остатка для выбранного варианта товара.'))
    return maximum, f'Доступно для SELL: {maximum}. ' + ' · '.join(reasons)


def sell_capacity(engine, item_id, variant, orders, *, exclude_id='', catalog_item=None,
                  inventory_key=None, report_unknown=False) -> tuple[int | None, str]:
    # The book must distinguish an unverifiable balance from a confirmed zero.
    # Write callers retain the original fail-closed integer limit.
    unavailable = None if report_unknown else 0
    if not isinstance(item_id, str) or not item_id or not isinstance(variant, dict):
        return unavailable, 'Не выбран однозначный товар и вариант WFM.'
    if set(variant) - set(_VARIANT_FIELDS):
        return unavailable, 'Инвентарь не поддерживает параметры выбранного варианта.'
    if catalog_item is not None:
        if (not isinstance(catalog_item, dict) or catalog_item.get('item_id') != item_id
                or catalog_item.get('stale') is not False or catalog_item.get('tradable') is not True):
            return unavailable, 'Свежая карточка WFM не подтверждает торговлю этим товаром.'
        if (catalog_item.get('subtypes') or catalog_item.get('max_amber_stars') is not None
                or catalog_item.get('max_cyan_stars') is not None):
            return unavailable, 'Снимок не подтверждает подтип или звёзды выбранного товара.'
    try:
        target = _variant(variant)
        rows = _orders_for_stock(orders, item_id, target, exclude_id)
        with engine.lock:
            require_snapshot(engine)
            stock = engine._sale_stock(rows, market_item=catalog_item)
            return variant_capacity(stock, item_id, target, (catalog_item or {}).get('slug'),
                                    inventory_key=inventory_key)
    except (OSError, ValueError) as exc:
        return unavailable, str(exc)
