"""Pure WFM repricing preview. A quote or a closed order never records a trade."""
from fractions import Fraction
from math import ceil, floor

from market_analysis import DUMP_MIN_GAP, DUMP_RATIO, ORDER_MAX_AGE, STATS_MAX_AGE


_WIRE = {'rank': 'rank', 'charges': 'charges', 'subtype': 'subtype',
         'amber_stars': 'amberStars', 'cyan_stars': 'cyanStars'}


def _integer(value, high):
    return type(value) is int and 1 <= value <= high


def _number(value, high=2**53 - 1):
    return type(value) in (int, float) and 0 <= value <= high


def _fresh(source, now, max_age):
    if not isinstance(source, dict) or source.get('stale') is not False:
        return False
    checked, ttl = source.get('checked'), source.get('ttl')
    return (_number(checked) and _number(ttl) and
            0 <= now - checked < min(ttl, max_age))


def _matches(row, variant):
    # Missing rank and rank 0 are distinct. bool must not compare equal to 0/1.
    return isinstance(row, dict) and all(type(row.get(key)) is type(value) and row.get(key) == value
                                         for key, value in variant.items())


def _same_item(item_id, variant, book, history):
    item, past = book.get('item'), history.get('item')
    if not (isinstance(item, dict) and isinstance(past, dict) and item_id and
            item.get('item_id') == past.get('item_id') == item_id and
            item.get('slug') and item['slug'] == past.get('slug') and
            item.get('stale') is False and past.get('stale') is False and
            history.get('complete') is True and _matches(book.get('variant'), variant) and
            _matches(history.get('variant'), variant)):
        return False
    for key, value in variant.items():
        if key == 'subtype':
            options = item.get('subtypes') or []
            if (value is not None or options) and (not isinstance(value, str) or value not in options):
                return False
        else:
            maximum = item.get('max_' + key)
            if value is not None or maximum is not None:
                if type(value) is not int or type(maximum) is not int or not 0 <= value <= maximum:
                    return False
    return True


def _quotes(rows, variant, own_name, buying):
    """Best exact unit price per independent online competitor, best first."""
    if not isinstance(rows, list):
        return []
    peers = {}
    for row in rows:
        if not _matches(row, variant) or row.get('status') not in ('online', 'ingame', 'in_game'):
            continue
        slug, name = row.get('slug'), row.get('name')
        slug = slug.strip().casefold() if isinstance(slug, str) else ''
        name = name.strip().casefold() if isinstance(name, str) and name != 'Игрок WFM' else ''
        player = slug or name
        if not player or (own_name and own_name in (slug, name)):
            continue
        price, lot, qty = row.get('platinum'), row.get('per_trade'), row.get('quantity')
        if not (_integer(price, 900000) and _integer(lot, 6) and _integer(qty, 9999) and qty >= lot):
            continue
        unit = Fraction(price, lot)
        peers[player] = (max if buying else min)(unit, peers.get(player, unit))
    return sorted(peers.values(), reverse=buying)


def recommend(order, book, history, *, unit_cost=None, min_profit=0, now, own_name=''):
    """Prices, threshold and projected cash/profit are per *lot*. Inputs for
    cost and minimum profit, market quotes and the history median are per unit.
    Only the caller can authorize a change. No timestamps enter the comparison.
    """
    if not isinstance(order, dict):
        order = {}
    old, side = order.get('platinum'), order.get('type')
    lot = 1 if order.get('perTrade') is None else order['perTrade']
    qty = order.get('quantity')
    result = dict(eligible=False, action='blocked', old_price=old if _integer(old, 900000) else None,
                  per_trade=lot if _integer(lot, 6) else None, proposed_price=None, threshold=None,
                  expected=None, expected_profit=None, best_quote=None, median=None, liquidity=None)

    def blocked(reason):
        return dict(result, reason=reason)

    if (side not in ('buy', 'sell') or not result['old_price'] or not result['per_trade']
            or not _integer(qty, 9999) or qty % lot):
        return blocked('Не удалось проверить сторону, цену или размер лота ордера.')
    own = own_name.strip().casefold() if isinstance(own_name, str) else ''
    if not own:
        return blocked('WFM не подтвердил имя профиля. Нельзя исключить собственные ордера.')
    if not _number(now) or not _fresh(book, now, ORDER_MAX_AGE):
        return blocked('Нет свежих котировок WFM. Обнови рынок.')
    variant = {key: order.get(wire) for key, wire in _WIRE.items()}
    if not isinstance(history, dict) or not _same_item(order.get('itemId'), variant, book, history):
        return blocked('Не подтверждены товар и точный вариант в каталоге, котировках и истории WFM.')
    if lot > 1 and book['item'].get('bulk') is False:
        return blocked('Размер лота не соответствует условиям торговли WFM.')
    snapshot = history.get('history')
    if not _fresh(snapshot, now, STATS_MAX_AGE):
        return blocked('Нет свежей истории закрытых ордеров WFM.')
    windows = snapshot.get('windows')
    week = windows.get('7d') if isinstance(windows, dict) else None
    if not isinstance(week, dict):
        return blocked('Нет истории этого варианта за 7 дней.')
    median, liquidity, last = week.get('median'), week.get('liquidity'), week.get('last')
    coverage = week.get('coverage')
    if not (_number(median, 900000) and median and _number(last) and 0 <= now - last <= 48 * 3600):
        return blocked('Нет надёжной медианы за 7 дней или последняя точка старше 48 часов.')
    if not (_integer(coverage, 7) and coverage >= 3 and _number(liquidity) and liquidity >= 2):
        return blocked('За 7 дней нужно хотя бы 3 дня данных и в среднем 2 закрытых ордера за день наблюдений.')
    result.update(median=median, liquidity=liquidity, coverage=coverage)

    buying = side == 'buy'
    bids = _quotes(book.get('buyers'), variant, own, True)
    asks = _quotes(book.get('sellers'), variant, own, False)
    peers, opposite = (bids, asks) if buying else (asks, bids)
    # A uniquely low ask or high bid must not set the price.
    ignored = False
    if len(peers) >= 3:
        low, high = sorted(peers[:2])
        if high - low >= DUMP_MIN_GAP and low / high <= DUMP_RATIO:
            peers = peers[1:]
            ignored = True
    if len(peers) < 3:
        return blocked(f'Нужно хотя бы три независимые сопоставимые цены {side.upper()} онлайн.')
    best = peers[0]
    result.update(best_quote=float(best), peer_median=float(peers[1]),
                  opposite_quote=float(opposite[0]) if opposite else None)
    if opposite and (best > opposite[0] if buying else best < opposite[0]):
        return blocked('Цена BUY выше цены SELL. Обнови котировки и проверь встречные ордера.')
    historical = Fraction(str(median))
    if buying:
        # Leave room below both the historical reference and the current ask.
        upper = min(historical, opposite[0]) if opposite else historical
        threshold = min(900000, ceil(upper * lot) - 1)
        target = min(threshold, floor(best * lot))
        rule = 'Лимит BUY ниже медианы за 7 дней' + (' и цены SELL.' if opposite else '.')
    else:
        if (not _number(min_profit, 900000) or (unit_cost is None and min_profit)
                or (unit_cost is not None and not _number(unit_cost, 900000))):
            return blocked('Не удалось проверить себестоимость и минимальную прибыль.')
        # The second of the nearest three asks is their median. Respect demand
        # and a known personal cost even when both market references are lower.
        threshold = ceil(min(historical, peers[1]) * lot)
        if opposite:
            threshold = max(threshold, floor(opposite[0] * lot) + 1)
        rule = 'Порог SELL учитывает цены продавцов и медиану за 7 дней.'
        if unit_cost is not None:
            cost = Fraction(str(unit_cost)) * lot
            threshold = max(threshold, ceil(cost + Fraction(str(min_profit)) * lot))
            rule += ' Учтена себестоимость.'
        else:
            rule += ' Себестоимость неизвестна, прибыль не рассчитана.'
        target = max(threshold, ceil(best * lot))
    result['threshold'] = threshold
    if not 1 <= target <= 900000:
        return blocked('В пределах порога нет допустимой цены WFM за лот.')
    reason = f'Лучшая сопоставимая цена {side.upper()} онлайн — {float(best):g} пл./шт. {rule}'
    if ignored:
        reason += ' Одиночная аномальная цена исключена.'
    if target == old:
        return dict(result, action='hold', reason='Текущая цена подходит. ' + reason)
    if not buying and unit_cost is not None:
        result['expected_profit'] = round(float(target - cost), 2)
    return dict(result, eligible=True, action='raise' if target > old else 'lower',
                proposed_price=target, expected=target, reason=reason)
