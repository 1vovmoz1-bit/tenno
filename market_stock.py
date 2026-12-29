"""Translate the sales planner's available stock into a limit for one WFM listing."""
from datetime import datetime, timedelta, timezone

from categories import is_requiem_mod


MAX_INVENTORY_AGE = timedelta(hours=24)
_VARIANT_FIELDS = ('rank', 'charges', 'subtype')


def _variant(data):
    rank, charges, subtype = (data.get(key) for key in _VARIANT_FIELDS)
    if any(value is not None and (type(value) is not int or value < 0)
           for value in (rank, charges)):
        raise ValueError('Ранг или заряды варианта не подтверждены.')
    if subtype is not None and (not isinstance(subtype, str) or not subtype.strip()):
        raise ValueError('Подтип товара не подтверждён.')
    return rank, charges, subtype


def _check_snapshot(engine):
    snapshot = engine.snapshot
    if (snapshot is None or snapshot.verified_for_trading is not True
            or engine._restored_inventory or not snapshot.fingerprint):
        raise ValueError('Обнови полный игровой снимок для проверки остатка SELL.')
    try:
        stamp = datetime.strptime(snapshot.synced_utc, '%Y-%m-%d %H:%M UTC').replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        raise ValueError('В игровом снимке неизвестно время синхронизации.') from None
    if not timedelta(0) <= datetime.now(timezone.utc) - stamp <= MAX_INVENTORY_AGE:
        raise ValueError('Для SELL нужен игровой снимок за последние 24 часа. Проверь время синхронизации.')


def _orders_for_stock(orders, item_id, target, exclude_id):
    """Keep every distinct private order except the exact SELL being replaced."""
    if not isinstance(orders, list):
        raise ValueError('Не удалось проверить собственные ордера WFM.')
    result, seen = [], {}
    replaced = False
    for order in orders:
        if not isinstance(order, dict) or order.get('type') not in ('sell', 'buy'):
            raise ValueError('Не удалось определить тип собственного ордера WFM.')
        oid = order.get('id')
        if not isinstance(oid, str) or not oid:
            raise ValueError('WFM не вернул ID собственного ордера.')
        if oid in seen:
            if seen[oid] != order:
                raise ValueError('WFM вернул разные данные для одного ордера.')
            continue
        seen[oid] = order
        matches_item = order['type'] == 'sell' and order.get('itemId') == item_id
        matches_variant = False
        if matches_item:
            if any(order.get(field) is not None for field in ('amberStars', 'cyanStars')):
                raise ValueError('Инвентарь не подтверждает вариант со звёздами собственного SELL-ордера.')
            rank, charges, subtype = _variant(order)
            if type(order.get('quantity')) is not int or order['quantity'] <= 0:
                raise ValueError('Не удалось проверить количество собственного SELL-ордера.')
            # WFM may omit rank 0. Charges and subtypes do not have a safe default.
            matches_rank = (rank or 0) == (target[0] or 0)
            if matches_rank and any(a != b and (a is None or b is None)
                                    for a, b in ((charges, target[1]), (subtype, target[2]))):
                raise ValueError('Вариант собственного SELL-ордера не подтверждён. Проверь его на WFM.')
            matches_variant = matches_rank and charges == target[1] and subtype == target[2]
        if oid == exclude_id:
            if not matches_item or not matches_variant:
                raise ValueError('Изменяемый SELL-ордер не относится к выбранному варианту товара.')
            replaced = True
        else:
            result.append(order)
    if exclude_id and not replaced:
        raise ValueError('Изменяемый SELL-ордер отсутствует в списке собственных ордеров WFM.')
    return result


def _inventory_variant(item):
    rank = item.rank if type(item.max_rank) is int else None
    if is_requiem_mod(item):
        if (type(item.rank) is not int or type(item.charges) is not int
                or not 0 <= item.charges <= 3 or item.charges != 3 - item.rank):
            raise ValueError('В снимке не подтверждены оставшиеся заряды Реквиема.')
        charges = item.charges if type(item.max_charges) is int else None
        if rank is None and charges is None:
            raise ValueError('Каталог WFM не подтверждает вариант Реквиема по рангу или зарядам.')
        return rank, charges, None
    return rank, None, None


def _available(stock, item_id, target, slug):
    if stock.warning:
        raise ValueError(stock.warning)
    maximum = 0
    matched = False
    reasons = []
    for key, item in stock.items.items():
        if item.market_id != item_id:
            continue
        try:
            physical = _inventory_variant(item)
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


def sell_capacity(engine, item_id, variant, orders, *, exclude_id='', catalog_item=None) -> tuple[int, str]:
    if not isinstance(item_id, str) or not item_id or not isinstance(variant, dict):
        return 0, 'Не выбран однозначный товар и вариант WFM.'
    if set(variant) - set(_VARIANT_FIELDS):
        return 0, 'Инвентарь не поддерживает параметры выбранного варианта.'
    if catalog_item is not None:
        if (not isinstance(catalog_item, dict) or catalog_item.get('item_id') != item_id
                or catalog_item.get('stale') is not False or catalog_item.get('tradable') is not True):
            return 0, 'Свежая карточка WFM не подтверждает торговлю этим товаром.'
        if (catalog_item.get('subtypes') or catalog_item.get('max_amber_stars') is not None
                or catalog_item.get('max_cyan_stars') is not None):
            return 0, 'Снимок не подтверждает подтип или звёзды выбранного товара.'
    try:
        target = _variant(variant)
        rows = _orders_for_stock(orders, item_id, target, exclude_id)
        with engine.lock:
            _check_snapshot(engine)
            stock = engine._sale_stock(rows, market_item=catalog_item)
            return _available(stock, item_id, target, (catalog_item or {}).get('slug'))
    except (OSError, ValueError) as exc:
        return 0, str(exc)
