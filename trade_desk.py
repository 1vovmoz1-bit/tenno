"""Session-only WFM inbox. No log reader, sale actions or network requests."""
from dataclasses import asdict
import ctypes
from ctypes import wintypes
import time
from uuid import uuid4

from relic_auto import _warframe_hwnd, warframe_client_bounds
from market_stock import distinct_orders, sell_capacity
from trade_center import canonical_item

STATES = ('waiting', 'done', 'cancelled')
VARIANT = ('rank', 'charges', 'subtype')


def _same_variant(request, order):
    for key in VARIANT:
        wanted, actual = request[key], order.get(key)
        if key == 'rank' and wanted == 0 and actual is None:
            continue  # WFM may omit zero, never infer a missing buyer rank.
        if key == 'subtype' and wanted and actual:
            if wanted.casefold() == actual.casefold():
                continue
        if wanted != actual:
            return False
    return True


def check_request(engine, request):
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
        try:
            orders = distinct_orders(engine.orders)
        except ValueError as exc:
            return dict(result, reason=str(exc))
        # Use the bridge's localized private list, excluding fuzzy search aliases.
        ids = {order['itemId'] for order in engine._order_rows() if order['type'] == 'sell'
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
        variant = {k: row[k] for k in (*VARIANT, 'amberStars', 'cyanStars') if row.get(k) is not None}
        # Only this listing is being fulfilled. The planner already charges every other
        # commitment (including hidden orders and reserved parts) exactly once.
        available, explanation = sell_capacity(engine, item_id, variant, orders, exclude_id=row['id'])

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

    def view(self, args):
        with self.engine.lock:
            rows = [dict(row) for row in self.rows]
        selected = next((r for r in rows if r['id'] == args.get('id')), None)
        if not selected and rows:
            selected = next((r for r in rows if r['status'] == 'waiting'), rows[0])
        return {'rows': rows, 'id': selected and selected['id'],
                'check': check_request(self.engine, selected) if selected else None}

    def update(self, args):
        if args.get('status') not in STATES:
            raise ValueError('Неизвестный статус обращения.')
        with self.engine.lock:
            for row in self.rows:
                if row['id'] == args.get('id'):
                    row['status'] = args['status']
                    return True
        raise ValueError('Обращение уже недоступно.')
