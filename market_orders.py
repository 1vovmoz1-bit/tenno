"""Private WFM terminal. Renderer requests a preview, then returns only its one-use ticket."""
from __future__ import annotations

import secrets
import time
from dataclasses import dataclass, field

from market_catalog import subtype_label
from market_stock import distinct_orders, require_snapshot, sell_capacity
from repricing import recommend
from trade_analytics import cost_key
from trade_center import name_with_rank, trade_rank_matches
from wfm_trade import MarketAPIError, MarketAuthError, MarketUncertainError

# Frontend keys, wire names and catalogue capabilities are intentionally separate.
VARIANTS = (
    ('rank', 'rank', 'max_rank', 'Ранг'),
    ('charges', 'charges', 'max_charges', 'Заряды'),
    ('subtype', 'subtype', 'subtypes', 'Вариант'),
    ('amber_stars', 'amberStars', 'max_amber_stars', 'Янтарные звёзды'),
    ('cyan_stars', 'cyanStars', 'max_cyan_stars', 'Голубые звёзды'),
)
ACTIONS = {'reprice': 'Переоценка', 'create': 'Создать ордер', 'update': 'Изменить ордер', 'visibility': 'Видимость ордера',
           'close': 'Отметить состоявшийся обмен', 'delete': 'Удалить без записи сделки'}
ORDER_FIELDS = ('id', 'type', 'itemId', 'visible', 'platinum', 'quantity', 'perTrade',
                *(key for _, key, _, _ in VARIANTS))
PREVIEW_TTL = 90


def _integer(value, high, label, low=1):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f'{label} от {low} до {high}')
    return value


def _variant(row):
    return {wire: row[wire] for _, wire, _, _ in VARIANTS if row.get(wire) is not None}


def _create_body(args, item):
    if item.get('stale') is not False or item.get('tradable') is not True:
        raise ValueError('WFM не подтвердил актуальные условия торговли. Открой предмет на WFM.')
    side = args.get('type')
    if side not in ('buy', 'sell') or type(args.get('visible')) is not bool:
        raise ValueError('Нужно указать тип и видимость ордера')
    body = dict(type=side, itemId=item['item_id'], visible=args['visible'],
                platinum=_integer(args.get('platinum'), 900000, 'Цена'),
                quantity=_integer(args.get('quantity'), 9999, 'Количество'))
    if item.get('bulk') is True:
        body['perTrade'] = _integer(args.get('per_trade'), 6, 'Размер лота')
        if body['quantity'] % body['perTrade']:
            raise ValueError('Количество должно быть кратно размеру лота')
    elif args.get('per_trade') is not None:
        raise ValueError('WFM не поддерживает лоты для этого товара')
    for key, wire, capability, label in VARIANTS:
        limit = item.get(capability)
        value = args.get(key)
        if key == 'subtype' and limit:
            if not isinstance(value, str) or value not in limit:
                raise ValueError('Выбери вариант товара на WFM')
        elif key != 'subtype' and limit is not None:
            _integer(value, limit, label, 0)
        elif value is None:
            continue
        else:
            raise ValueError(f'Вариант «{label}» недоступен. Проверь товар на WFM.')
        body[wire] = value
    return body


def _same_variant(row, body):
    # Missing optional fields in an old listing must not permit a duplicate.
    return (row.get('type') == body['type'] and row.get('itemId') == body['itemId']
            and all(row.get(k) is None or row[k] == v for k, v in _variant(body).items()))


def _terms(row):
    quantity, price, lot = row['quantity'], row['platinum'], row.get('perTrade') or 1
    visibility = 'виден' if row['visible'] else 'скрыт'
    return f'{quantity} шт. · {price} пл. за {lot} шт. · всего {quantity // lot * price} пл. · {visibility}'


@dataclass
class Change:
    action: str
    before: dict
    body: dict
    name: str
    available: int | None = None
    fingerprint: str = ''
    catalog_item: dict | None = field(default=None, compare=False)
    advice: dict | None = None
    inquiry: str = ''
    exchange: str = ''
    actual_total: int | None = None

    @property
    def order(self):
        return self.before or self.body

    def summary(self):
        row = self.order
        side = 'Продажа (SELL)' if row['type'] == 'sell' else 'Покупка (BUY)'
        lines = [f"{ACTIONS[self.action]} · {side} · {self.name}"]
        if self.advice is not None:
            lines = [f"{self.name} · {row['quantity']} шт. · " + ('виден' if row['visible'] else 'скрыт')]
        elif self.before:
            lines.append(f"ID {row['id']}")
        variants = [subtype_label(row[k], (self.catalog_item or {}).get('subtypes')) if k == 'subtype'
                    else f'{label} {row[k]}' for _, k, _, label in VARIANTS if row.get(k) is not None]
        if variants:
            lines.append(' · '.join(variants))
        if self.advice is None:
            lines.append(_terms(row))
        if self.advice is None and self.action in ('update', 'visibility'):
            lines.append('После изменения — ' + _terms({**row, **self.body}))
        elif self.action == 'close':
            qty = self.body['quantity']
            amount = qty // (row.get('perTrade') or 1) * row['platinum']
            if self.actual_total and amount != self.actual_total:
                lines.append(f'По цене WFM — {amount} пл. Закрытие не меняет цену за лот.')
            amount = self.actual_total or amount
            lines.append(f"Обмен {qty} шт. на {amount} пл. · останется {row['quantity'] - qty} шт.")
        if self.available is not None:
            lines.append(f'Лимит SELL для этого ордера — {self.available} шт.')
        return '\n'.join(lines)

    def created_id(self, rows, response):
        """Only navigate to an ID from a single exact verified private listing."""
        matches = [r for r in rows if isinstance(r.get('id'), str) and r['id']
                   and all(r.get(k) == v for k, v in self.body.items()) and _variant(r) == _variant(self.body)]
        if len(matches) == 1 and (not response.get('id') or matches[0]['id'] == response['id']):
            return matches[0]['id']
        return ''

    def verify(self, rows, response):
        """A reduced/missing order alone is never proof of a recorded transaction."""
        if self.action == 'create':
            return bool(self.created_id(rows, response))
        current = next((r for r in rows if r.get('id') == self.before['id']), None)
        if self.action == 'delete':
            return current is None and response.get('id') == self.before['id']
        expected = {**self.before, **self.body}
        if self.action == 'close':
            if (not isinstance(response.get('id'), str) or not response['id']
                    or response.get('originId') != self.before['id']
                    or response.get('type') != self.before['type']
                    or type(response.get('quantity')) is not int or response['quantity'] != self.body['quantity']):
                return False
            item = response.get('item')
            if isinstance(item, dict) and (item.get('id', self.before['itemId']) != self.before['itemId']
                    or any(self.before.get(k) != v for k, v in _variant(item).items())):
                return False
            expected['quantity'] = self.before['quantity'] - self.body['quantity']
            if expected['quantity'] == 0:
                return current is None
        return current is not None and all(current.get(k) == expected.get(k) for k in ORDER_FIELDS)


class MarketOrders:
    def __init__(self, engine):
        self.engine = engine
        self.pending = None

    def book(self, args):
        # Older callers expect a stock check. Only browsing may opt out.
        include_stock = args.get('include_stock', True)
        if type(include_stock) is not bool:
            raise ValueError('Некорректный режим проверки остатка WFM')
        result = self.engine.market_catalog.book(args, offers_only=True)
        if not include_stock:
            return {**result, 'available': None, 'stock_reason': ''}
        result = {**result, 'available': None, 'stock_reason': 'Для проверки остатка войди в WFM.'}
        client = self.engine.trade
        if client.connected:
            variant = {wire: args[key] for key, wire, _, _ in VARIANTS if args.get(key) is not None}
            try:
                with self.engine._sales_lock, client.order_lock():
                    rows = client.my_orders()
                    result['available'], result['stock_reason'] = sell_capacity(
                        self.engine, result['item']['item_id'], variant, rows, catalog_item=result['item'], report_unknown=True)
            except (MarketAPIError, MarketAuthError, OSError, ValueError):
                result['stock_reason'] = 'Не удалось сверить собственные ордера WFM.'
        return result

    def _creation(self, args):
        catalog = self.engine.market_catalog
        if 'key' in args:  # Existing inventory button. Derive identity from the actual row.
            item = self.engine._item(args['key'])
            if item is None or not item.market_id or args.get('type') != 'sell':
                raise ValueError('Обнови инвентарь и выбери товар заново')
            args = dict(item_id=item.market_id, type='sell', visible=True,
                        platinum=args.get('platinum'), quantity=args.get('quantity'))
            details = catalog.resolve(args)
            if details.get('max_rank') is not None:
                args['rank'] = item.rank
            if details.get('max_charges') is not None:
                args['charges'] = item.charges
            if details.get('bulk'):
                args['per_trade'] = 1
        book = catalog.book(args)
        if (book.get('stale') is not False or type(book.get('checked')) not in (int, float)
                or not 0 <= time.time() - book['checked'] < book['ttl']):
            raise ValueError('Предложения устарели. Сначала обнови рынок.')
        item = book['item']
        if item['item_id'] != args.get('item_id'):
            raise ValueError('Каталог изменился. Выбери товар заново.')
        return Change('create', {}, _create_body(args, item), item['name'], catalog_item=item)

    def _existing(self, action, args, orders):
        oid = self.engine.trade._order_id(args.get('id'))
        source = next((r for r in orders if r.get('id') == oid), None)
        if not source or source.get('type') not in ('sell', 'buy') or not source.get('itemId'):
            raise ValueError('Собственный ордер не найден. Обнови список на WFM.')
        row = {key: source.get(key) for key in ORDER_FIELDS}
        lot = _integer(1 if row['perTrade'] is None else row['perTrade'], 6, 'Размер лота')
        _integer(row['platinum'], 900000, 'Цена')
        _integer(row['quantity'], 9999, 'Количество')
        if type(row['visible']) is not bool or row['quantity'] % lot:
            raise ValueError('Не удалось проверить параметры ордера. Открой WFM.')
        if action == 'update':
            body = {'platinum': _integer(args.get('platinum'), 900000, 'Цена'),
                    'quantity': _integer(args.get('quantity'), 9999, 'Количество')}
        elif action == 'visibility':
            if type(args.get('visible')) is not bool:
                raise ValueError('Укажи видимость')
            body = {'visible': args['visible']}
        elif action == 'close':
            body = {'quantity': _integer(args.get('quantity'), row['quantity'], 'Количество для обмена')}
        else:
            body = {}
        if body.get('quantity', 0) % lot:
            raise ValueError(f'Количество должно быть кратно {lot}')
        if action in ('update', 'visibility'):
            body = {k:v for k,v in body.items() if row[k] != v}
            if not body:
                raise ValueError('Изменений нет. Обнови список ордеров.')
        names = self.engine._item_names(row)
        return Change(action, row, body, names[-1] if names else 'Неизвестный предмет')

    def _repricing(self, args):
        if set(args) != {'action', 'id'}:
            raise ValueError('Цена переоценки рассчитывается только по данным WFM.')
        engine = self.engine
        client = engine.trade
        with engine.lock:
            loaded = self._existing('reprice', args, engine.orders)
        row = loaded.order
        query = {key: row[wire] for key, wire, _, _ in VARIANTS if row.get(wire) is not None}
        history, book = engine.market_history.read_with_book(
            dict(query, item_id=row['itemId'], force=True))
        item = history['item']
        if not book or item.get('stale') is not False or item.get('tradable') is not True:
            raise ValueError('Нет свежих предложений или условий торговли WFM. Обнови рынок.')
        # Read the authenticated order AFTER the public requests, including on confirmation.
        orders = distinct_orders(client.my_orders())
        change = self._existing('reprice', args, orders)
        if change != loaded or any(type(change.order[k]) is not type(row[k]) for k in ORDER_FIELDS):
            raise ValueError('Ордер изменился. Обнови список WFM и рассчитай цену заново.')
        change.catalog_item = item
        change.name = item.get('name_ru') or item.get('name') or change.name
        suffix = f" (R{row['rank']})" if row['rank'] is not None else ''
        names = (item.get('name_ru'), item.get('name_en'), change.name)
        costs = engine.costs.values
        # The manual ledger supports a rank, but cannot distinguish charges or subtypes.
        values = set()
        if row['type'] == 'sell' and not (query.keys() - {'rank'}):
            values = {costs[key] for name in names if name and (key := cost_key(name + suffix)) in costs}
        if len(values) > 1:
            raise ValueError('Для русского и английского названий указана разная себестоимость.')
        change.advice = recommend(row, book, history, unit_cost=next(iter(values), None),
                                  now=time.time(), own_name=client.username)
        if change.advice['eligible']:
            change.action = 'update'
            change.body = {'platinum': _integer(change.advice['proposed_price'], 900000, 'Цена')}
        return change, orders

    def _prepare(self, args):
        action = args.get('action')
        if not isinstance(action, str) or action not in ACTIONS:
            raise ValueError('Действие недоступно. Открой WFM.')
        engine = self.engine
        client = engine.trade
        if not client.connected:
            raise MarketAuthError('Нет подтверждённой API-сессии Warframe Market')
        if action == 'reprice':
            change, orders = self._repricing(args)
        else:
            change, orders = self._manual_change(args, action)
        row = change.order
        if row['type'] == 'sell' and (change.action in ('create', 'update') or change.body.get('visible') is True):
            self._check_stock(change, args, orders)
        if args.get('desk') or args.get('exchange'):
            self._review_exchange(change, args, orders)
        return change

    def _review_exchange(self, change, args, orders):
        """Recheck the displayed order and local evidence on BOTH ticket passes."""
        engine, row = self.engine, change.before
        if not row or change.action not in ('close', 'update', 'delete'):
            raise ValueError('Недоступная операция стола.')
        if args.get('desk'):
            expected = args.get('expected')
            if not isinstance(expected, dict) or any(expected.get(k) != row[k] for k in ORDER_FIELDS):
                raise ValueError('Ордер изменился. Обнови список WFM.')
        if change.action != 'close':
            return
        qty = change.body['quantity']
        change.actual_total = _integer(args.get('actual_total'), 900000 * qty, 'Сумма обмена')
        change.inquiry = args.get('inquiry') or ''
        change.exchange = args.get('exchange') or ''
        if change.inquiry:
            with engine.lock:
                request = next((r for r in engine.desk.rows if r['id'] == change.inquiry), None)
                if not request or request.get('closed') or request.get('uncertain'):
                    raise ValueError('Обращение уже обработано. Проверь историю WFM.')
                if request.get('ambiguous_exchange') and not change.exchange:
                    raise ValueError('Несколько обращений для одного обмена. Проверь историю WFM.')
                if request.get('exchange', '') != change.exchange:
                    raise ValueError('Данные обмена изменились. Открой обращение заново.')
                if not engine.desk.matches(request, row['id']):
                    raise ValueError('Вариант ордера не соответствует обращению.')
        if change.exchange:
            with engine.lock:
                handled = any(r.get('exchange') == change.exchange and (r.get('closed') or r.get('uncertain'))
                              for r in engine.desk.rows)
            if handled:
                raise ValueError('Этот обмен уже обработан. Проверь историю WFM.')
            # EE.log has already invalidated stock. Closing the listing must
            # neither require a second copy nor book a second financial event.
            entry = next((e for e in reversed(engine.journal.entries)
                          if e.get('event') == 'game_trade' and e.get('event_id') == change.exchange), None)
            # The original evidence is authoritative even after a manual choice
            # from an incomplete whisper. New terms cannot erase an explicit rank.
            _, rank = name_with_rank(entry.get('name') if entry else '')
            if (not entry or entry.get('wfm_close_attempt')
                    or (row['type'] == 'sell' and entry.get('received'))
                    or (row['type'] == 'buy' and entry.get('offered'))
                    or (rank is not None and not trade_rank_matches(rank, row.get('rank')))
                    or entry.get('quantity') != qty or entry.get('direction') != row['type']
                    or entry.get('price') != change.actual_total
                    or (entry.get('order_id') or row['id']) != row['id']
                    or (not entry.get('order_id') and not change.inquiry)
                    or any(e.get('event') == 'wfm_changed' and e.get('event_id') == change.exchange
                           for e in engine.journal.entries)):
                raise ValueError('Обмен уже обработан или не соответствует ордеру.')
        elif row['type'] == 'sell':
            with engine.lock:
                require_snapshot(engine)
                limit, reason = sell_capacity(engine, row['itemId'], _variant(row),
                                              distinct_orders(orders), exclude_id=row['id'])
                if limit < qty:
                    raise ValueError(reason or 'Недостаточно свободного остатка.')
                change.available = limit
                change.fingerprint = engine.snapshot.fingerprint

    def _manual_change(self, args, action):
        client = self.engine.trade
        change = self._creation(args) if action == 'create' else None
        # Always read private, including hidden, orders immediately before deciding.
        orders = client.my_orders()
        if change:
            if any(_same_variant(row, change.body) for row in orders):
                raise ValueError('Ордер с таким вариантом уже есть. Проверь в том числе скрытые ордера.')
        else:
            change = self._existing(action, args, orders)
        return change, orders

    def _check_stock(self, change, args, orders):
        engine = self.engine
        row = change.order
        if change.catalog_item is None:
            # The compact manifest can omit trading capabilities and rank limits.
            change.catalog_item = engine.market_catalog.resolve({'item_id': row['itemId']})
            if change.catalog_item.get('stale') or change.catalog_item.get('tradable') is not True:
                raise ValueError('Условия SELL не подтверждены. Открой предмет на WFM.')
            # An order could change while the detail request was in flight.
            orders = engine.trade.my_orders()
            if self._existing(change.action, args, orders) != change:
                raise ValueError('Ордер изменился. Обнови список WFM.')
        with engine.lock:
            limit, reason = sell_capacity(engine, row['itemId'], _variant(row), orders,
                                          exclude_id=row.get('id', ''), catalog_item=change.catalog_item,
                                          inventory_key=args.get('key') if change.action == 'create' else None)
            if change.body.get('quantity', row['quantity']) > limit:
                raise ValueError(f'Лимит SELL — {limit} шт. {reason}')
            change.available = limit
            change.fingerprint = engine.snapshot.fingerprint

    def preview(self, args):
        client = self.engine.trade
        with self.engine._sales_lock, client.order_lock():
            self.pending = None
            change = self._prepare(args)
            result = dict(summary=change.summary(), available=change.available)
            if change.advice is not None:
                result['advice'] = {**change.advice, 'side': change.order['type'],
                                    'quantity': change.order['quantity']}
                if not change.advice['eligible']:
                    return result
            ticket = secrets.token_urlsafe(24)
            self.pending = (ticket, time.monotonic() + PREVIEW_TTL, client.session_revision, dict(args), change)
            return dict(result, ticket=ticket, expires_in=PREVIEW_TTL)

    def confirm(self, args):
        client = self.engine.trade
        with self.engine._sales_lock, client.order_lock():
            if (set(args) != {'confirmed', 'ticket'} or args['confirmed'] is not True
                    or not self.pending or self.pending[0] != args['ticket']):
                raise ValueError('Сначала проверь параметры и подтверди действие заново.')
            _, expires, revision, request, shown = self.pending
            self.pending = None  # Consume before any network call, even on failure.
            if client.session_revision != revision or time.monotonic() >= expires:
                raise ValueError('Подтверждение устарело. Проверь параметры заново.')
            change = self._prepare(request)
            if change.advice != shown.advice:
                raise ValueError('Рынок или себестоимость изменились. Рассчитай цену заново.')
            if change != shown or time.monotonic() >= expires:
                raise ValueError('Ордер или остаток изменился. Проверь параметры заново.')
            if change.action == 'close':
                return self.engine.close_order(change.body, reviewed=change)
            return self._submit(change)

    def _submit(self, change):
        engine = self.engine
        client = engine.trade
        oid = change.before.get('id', '')
        if change.available is not None:
            require_snapshot(engine)
            if engine.snapshot.fingerprint != change.fingerprint:
                raise ValueError('Снимок изменился. Проверь параметры заново.')
        if change.action == 'close' and change.exchange:
            engine.journal.guard_game_close(change.exchange, oid)
        response = {}
        failure = ''
        try:
            engine._goal_orders = None
            reply = client.submit_order_change(change.action, oid, change.body)
            if isinstance(reply, dict):
                response = reply
        except Exception as exc:
            # Even a malformed success response may follow a committed mutation.
            if isinstance(exc, MarketAPIError) and not isinstance(exc, MarketUncertainError):
                failure = str(exc)[:230]
        row = change.order
        with engine.lock:
            engine._clear_plan()
            if change.action == 'close' and row['type'] == 'sell' and not change.exchange:
                engine._invalidate_sales()
        try:
            orders = client.my_orders()
            created_id = change.created_id(orders, response) if change.action == 'create' else ''
            verified = bool(created_id) if change.action == 'create' else change.verify(orders, response)
            with engine.lock:
                engine.orders = orders
                engine._goal_orders = (orders, client.session_revision, time.time())
                result = {'orders': engine._order_rows(), 'state': engine.state()}
        except Exception:
            verified, result = False, {}
        message = 'WFM подтвердил изменение.'
        if not verified and change.action == 'delete' and row['type'] == 'sell':
            # Without a deletion receipt a disappeared order could be a completed sale.
            if 'orders' not in result or not any(r.get('id') == oid for r in orders):
                with engine.lock:
                    engine._invalidate_sales()
        if verified:
            if change.action in ('close', 'delete'):
                try:
                    engine.journal.add('wfm_changed', order_id=oid, operation=change.action,
                                       before=row, quantity=change.body.get('quantity'), status='confirmed',
                                       **({'price': change.actual_total} if change.actual_total else {}),
                                       **({'event_id': change.exchange} if change.exchange else {}))
                except OSError:
                    message += ' Не удалось записать локальный журнал.'
        else:
            message = ' '.join(filter(None, (failure, 'Результат не подтверждён. Проверь ордера и историю на WFM. Запрос не повторялся.')))
        if verified and change.action == 'create':
            result['order_id'] = created_id
        return {**result, 'message': message, 'uncertain': not verified, 'mutation_confirmed': verified}
