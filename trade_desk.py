"""Session-only WFM inbox. No log reader, sale actions or network requests."""
from dataclasses import asdict
import ctypes
from ctypes import wintypes
import time
from uuid import uuid4

from relic_auto import _warframe_hwnd, warframe_client_bounds
from market_stock import (_orders_for_stock, _variant, distinct_orders, inventory_variant,
                          require_snapshot, sell_capacity, variant_capacity)
from trade_center import canonical_item, trade_rank_matches

STATES = ('waiting', 'done', 'cancelled')
VARIANT = ('rank', 'charges', 'subtype')
ORDER_FIELDS = ('id', 'itemId', 'type', 'platinum', 'quantity', 'perTrade', 'visible',
                *VARIANT, 'amberStars', 'cyanStars', 'subtype_label', 'name', 'name_ru',
                'name_en', 'display_name', 'ru_name', 'market_slug')


def _same_variant(request, order, *, partial=False):
    for key in VARIANT:
        wanted, actual = request.get(key), order.get(key)
        if partial and wanted is None:
            continue
        if key == 'rank' and wanted == 0 and actual is None:
            continue  # WFM may omit zero, never infer a missing buyer rank.
        if key == 'subtype' and wanted and isinstance(actual, str):
            if wanted.casefold() == actual.casefold():
                continue
        if wanted != actual:
            return False
    return True


def desk_stock(engine, order, orders):
    """Same planner and replacement rules as sell_capacity, with a reserve breakdown."""
    try:
        if order.get('type') not in ('sell', 'buy') or not order.get('id') or not order.get('itemId'):
            raise ValueError('Не выбран однозначный ордер WFM.')
        if any(order.get(k) is not None for k in ('amberStars', 'cyanStars')):
            raise ValueError('Инвентарь не подтверждает вариант со звёздами.')
        item_id, target = order['itemId'], _variant(order)
        exclude = order['id'] if order['type'] == 'sell' else ''
        remaining = _orders_for_stock(orders, item_id, target, exclude)
        with engine.lock:
            require_snapshot(engine)
            stock = engine._sale_stock(remaining)
        available, reason = variant_capacity(stock, item_id, target, order.get('market_slug'))
        reserved = 0
        for item in stock.items.values():
            if item.market_id != item_id:
                continue
            if item.source == 'PrimeSet':
                reserved = stock.book.sets.get(item.slug, 0)
                break
            try:
                rank, charges, subtype = inventory_variant(item)
            except ValueError:
                continue  # variant_capacity also skips unverified stacks.
            expected_rank = 0 if target[0] is None and rank is not None else target[0]
            if (rank, charges, subtype) == (expected_rank, *target[1:]):
                reserved += stock.rows[item.key]['reserved']
        return dict(available=available, reserved=reserved, reason='' if available else reason)
    except (OSError, ValueError) as exc:
        return dict(available=None, reserved=None, reason=str(exc))


def check_request(engine, request, *, private_rows=None, stock_for=None):
    """Match only private orders already loaded by this session, without a write preflight."""
    result = {'order_id': '', 'available': None, 'reason': '', 'matched': False}
    if request['intent'] != 'buy':
        result['reason'] = ('Игрок продаёт товар.' if request['intent'] == 'sell'
                            else 'Не удалось определить тип обращения.')
        return result
    name = canonical_item(request['item'])
    if not name:
        return dict(result, reason='Товар не указан.')
    with engine.lock:
        if not engine.trade.connected or not engine.orders:
            return dict(result, reason='Обнови свои ордера на WFM.')
        if private_rows is None:
            try:
                orders = distinct_orders(engine.orders)
            except ValueError as exc:
                return dict(result, reason=str(exc))
            localized = engine._order_rows()
        else:
            orders = localized = private_rows
        # Use the bridge's localized private list, excluding fuzzy search aliases.
        ids = {order['itemId'] for order in localized if order['type'] == 'sell'
               and name in (canonical_item(order['name_en']), canonical_item(order['name_ru']))}
        if len(ids) != 1:
            return dict(result, reason='Название неоднозначно.' if ids else 'Нет своего ордера на продажу.')
        item_id = ids.pop()
        rows = [o for o in orders if o['type'] == 'sell' and o['itemId'] == item_id]
        candidates = [o for o in rows if _same_variant(request, o)]
        if not candidates:
            return dict(result, reason='Ранг или вариант не указан либо отличается от ордера.')
        if any(o.get('visible') is True for o in candidates):
            candidates = [o for o in candidates if o.get('visible') is not False]
        if len(candidates) != 1:
            return dict(result, reason='Несколько ордеров на этот вариант. Уточни вручную.')
        row = candidates[0]
        lot = 1 if row.get('perTrade') is None else row['perTrade']
        price = row.get('platinum')
        if (type(lot) is not int or not 1 <= lot <= 6 or row['quantity'] % lot
                or type(price) is not int or not 1 <= price <= 900000):
            return dict(result, reason='Цена или размер лота в ордере не подтверждены.')
        # Only this listing is being fulfilled. The planner already charges every other
        # commitment (including hidden orders and reserved parts) exactly once.
        if stock_for is None:
            variant = {k: row[k] for k in (*VARIANT, 'amberStars', 'cyanStars') if row.get(k) is not None}
            available, explanation = sell_capacity(engine, item_id, variant, orders, exclude_id=row['id'])
        else:
            stock = stock_for(row)
            available, explanation = stock['available'], stock['reason']

    issues = []
    if row.get('visible') is not True:
        issues.append('Ордер скрыт или видимость неизвестна.')
    if not request['price']:
        issues.append('Уточни цену за штуку.')
    elif request['price'] * lot != price:
        issues.append(f'Цена в ордере — {price} пл. за {lot} шт.')
    count = request['quantity']
    if not count:
        issues.append('Уточни количество.')
    elif count > row['quantity']:
        issues.append(f"В ордере только {row['quantity']} шт.")
    elif count % lot:
        issues.append(f'Размер лота — {lot} шт.')
    if not available:
        issues.append(explanation or 'Свободный остаток не подтверждён.')
    elif count and count > available:
        issues.append(f'Недостаточно товара. Свободно {available} шт.')
    return dict(result, available=available or None, reason=' '.join(issues),
                matched=not issues, order_id='' if issues else row['id'],
                listed=row['quantity'], lot=lot, lot_price=price)


def _cached_orders(engine):
    if not engine.trade.connected or not engine.orders:
        return [], 'Обнови свои ордера на WFM.'
    try:
        # Validate duplicates before projection and keep only scalar display/order fields.
        unique = distinct_orders(engine.orders)
        localized = {row['id']: row for row in engine._order_rows()}
        orders = []
        for raw in unique:
            row = localized[raw['id']]
            if row['type'] == 'buy':
                if not isinstance(row.get('itemId'), str) or not row['itemId']:
                    raise ValueError('Не удалось определить товар в ордере на покупку.')
                _variant(row)
            orders.append({k: row[k] for k in ORDER_FIELDS if k in row
                           and isinstance(row[k], (str, int, type(None)))})
        return orders, ''
    except ValueError as exc:
        return [], str(exc)


def _identity(order):
    return tuple(order.get(k) for k in ('itemId', 'type', *VARIANT, 'amberStars', 'cyanStars'))


def _candidates(request, orders):
    side = {'buy': 'sell', 'sell': 'buy'}.get(request.get('intent'))
    if not side:
        return [], 'Не удалось определить тип обращения.'
    item_id = request.get('itemId')
    name = canonical_item(request.get('item'))
    if not item_id and not name:
        return [], 'Товар не указан.'
    rows = [o for o in orders if o['type'] == side and
            (o.get('itemId') == item_id if item_id else
             name in (canonical_item(o['name_en']), canonical_item(o['name_ru'])))]
    if not rows:
        return [], 'Нет своего ордера на ' + ('продажу.' if side == 'sell' else 'покупку.')
    possible = [o for o in rows if _same_variant(request, o, partial=True)]
    if not possible:
        return [], 'Ранг или вариант отличается от ордера.'
    if request.get('exchange'):
        # Never substitute a later listing with a similar name, even on a manual refresh.
        pinned = request.get('exchange_orders', {})
        possible = [o for o in possible if o['id'] in pinned
                    and _identity(o) == pinned[o['id']]]
        if not possible:
            return [], 'Подходящего ордера на момент обмена нет. Сверь историю WFM.'
        if request.get('exchange_order_id'):
            return possible, ''
        return possible, 'Уточни ордер вручную. Проверь вариант, количество и сумму EE.log.'
    if len({o.get('itemId') for o in rows}) != 1:
        return possible, 'Название неоднозначно. Выбери ордер вручную.'
    if len(possible) != 1:
        return possible, 'Несколько подходящих ордеров. Выбери один вручную.'
    if (not _same_variant(request, possible[0])
            or any(possible[0].get(k) is not None for k in ('amberStars', 'cyanStars'))):
        return possible, 'Вариант указан не полностью. Выбери ордер вручную.'
    return possible, ''


def _selection_warning(request, order, candidates):
    if not request:
        return ''
    if order not in candidates:
        return 'Выбранный ордер не совпадает с обращением.'
    lot = 1 if order.get('perTrade') is None else order['perTrade']
    price = order.get('platinum')
    if type(lot) is not int or not 1 <= lot <= 6 or type(price) is not int or not 1 <= price <= 900000:
        return 'Цена или размер лота в ордере не подтверждены.'
    if request.get('exchange'):
        qty, amount = request['exchanged'], request['actual_total']
        if qty > order['quantity'] or qty % lot:
            return 'Количество из EE.log несовместимо с остатком или размером лота.'
        if qty * price != amount * lot:
            return f'EE.log — {amount} пл. за {qty} шт. В ордере — {price * qty // lot} пл.'
    if request.get('price') and request['price'] * lot != price:
        return f'Цена в обращении отличается. В ордере — {price} пл. за {lot} шт.'
    return ''


def return_focus(user32, source, target):
    # A late Esc must not undo an Alt+Tab. Source is the native desk HWND,
    # never an arbitrary value supplied by the renderer.
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    if not target or user32.GetForegroundWindow() != source:
        return False
    return bool(user32.SetForegroundWindow(target))


class TradeDesk:
    def __init__(self, engine):
        self.engine = engine
        self.rows = []
        self.game = None

    def foreground(self, _):
        self.game = None
        bounds = warframe_client_bounds()
        if bounds:
            self.game = _warframe_hwnd(ctypes.windll.user32)
        return bounds if self.game else None

    def restore(self, args):
        game, self.game = self.game, None
        if not game:
            return False
        return return_focus(ctypes.windll.user32, args['source'], game)

    def receive(self, whisper):
        row = dict(asdict(whisper), id=uuid4().hex, stamp=time.time(), status='waiting')
        with self.engine.lock:
            self.rows = [row, *self.rows[:79]]
        return row

    def matches(self, request, order_id):
        """Check candidate identity without running the inventory planner."""
        with self.engine.lock:
            orders, _ = _cached_orders(self.engine)
            possible, _ = _candidates(request, orders)
            return any(o['id'] == order_id for o in possible)

    def record_exchange(self, request, exchange, oid, rank, qty, amount):
        """Freeze only candidates available at the time of this single-item exchange."""
        orders, _ = _cached_orders(self.engine)
        possible, _ = _candidates(request, orders)
        pinned = {o['id']: _identity(o) for o in possible
                  if (not oid or oid == o['id'])
                  and (rank is None or trade_rank_matches(rank, o.get('rank')))}
        request.update(exchange=exchange, exchanged=qty, actual_total=amount,
                       exchange_orders=pinned, exchange_order_id=oid)

    def view(self, args):
        with self.engine.lock:
            rows = [dict(row) for row in self.rows]
            request = None
            if rows and args.get('manual') is not True:
                request = next((r for r in rows if r['id'] == args.get('id')), None)
                if not request and not args.get('id'):
                    request = next((r for r in rows if r['status'] == 'waiting'), rows[0])
            orders, reason = _cached_orders(self.engine)
            candidates = []
            if request and orders:
                candidates, reason = _candidates(request, orders)
            selected = None
            if args.get('id') and not request and args.get('manual') is not True:
                reason = 'Обращение уже недоступно. Выбери другое в очереди.'
            elif args.get('order_id') and orders:
                selected = next((o for o in orders if o['id'] == args['order_id']), None)
                if request and request.get('exchange') and selected not in candidates:
                    selected = None
                if selected is None:
                    reason = 'Выбранный ордер уже недоступен.'
            elif candidates and not reason:
                selected = candidates[0]

            # The legacy SELL check and the highlighted order normally share one stock calculation.
            stocks = {}

            def stock_for(order):
                if order['id'] not in stocks:
                    stocks[order['id']] = desk_stock(self.engine, order, self.engine.orders)
                return stocks[order['id']]

            if selected:
                reason = _selection_warning(request, selected, candidates)
            return dict(rows=rows, id=request and request['id'], connected=bool(self.engine.trade.connected),
                        check=check_request(self.engine, request, private_rows=orders or None,
                                            stock_for=stock_for) if request else None,
                        orders=orders, candidates=[o['id'] for o in candidates],
                        selected=selected['id'] if selected else '', reason=reason,
                        stock=stock_for(selected) if selected else dict(available=None, reserved=None))

    def update(self, args):
        if args.get('status') not in STATES:
            raise ValueError('Неизвестный статус обращения.')
        with self.engine.lock:
            for row in self.rows:
                if row['id'] == args.get('id'):
                    row['status'] = args['status']
                    return True
        raise ValueError('Обращение уже недоступно.')
