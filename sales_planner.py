"""Sale allocation on private copies of a synchronized inventory. No network or writes to WFM."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import json
import time

from categories import is_requiem_mod
from core import Item
from inventory_paging import item_name
from item_names import localized_names
from item_metadata import _normalized_ref
from planner import MAX_PRICE_AGE, eligible, make_draft, potential_sell_duplicate, suggest_price
from snapshot_cache import _atomic_json
from market_stock import UnverifiedStarsError, distinct_orders, inventory_variant, matches_variant, variant_capacity


DEFAULT_RULE = dict(manual=0, craft=0, mastery=0, keep_last=False)


def _count(value, maximum=9999):
    if type(value) is not int or not 0 <= value <= maximum:
        raise ValueError(f'Количество должно быть целым числом от 0 до {maximum}')
    return value


def _rule(value):
    if not isinstance(value, dict) or type(value.get('keep_last')) is not bool:
        raise ValueError('Проверь защиту последней копии')
    return dict(keep_last=value['keep_last'],
                **{k: _count(value.get(k)) for k in ('manual', 'craft', 'mastery')})


class ReserveBook:
    """Only public inventory keys, set slugs and counts. Never forget a damaged file silently."""
    def __init__(self, path):
        self.path = path
        self.limit, self.items, self.sets = 12, {}, {}
        try:
            raw = json.loads(path.read_text(encoding='utf-8'))
            if raw['version'] != 1 or not 1 <= _count(raw['limit'], 40):
                raise ValueError
            self.limit = raw['limit']
            self.items = {k: _rule(v) for k, v in raw['items'].items()}
            self.sets = {k: _count(v) for k, v in raw['sets'].items()}
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            raise ValueError('Не удалось прочитать резервы. Проверь файл ' + path.name) from error

    def requested(self, it, in_sets=0):
        rule = self.items.get(it.key, DEFAULT_RULE)
        count = rule['manual'] + rule['craft'] + rule['mastery'] + in_sets
        floor = int(rule['keep_last'] and not it.equipped_quantity)
        return max(count, floor), floor

    def raise_craft(self, changes):
        """Apply one confirmed preview atomically. Preserve manual, mastery and set rules."""
        rules = self.items.copy()
        for key, (expected, count) in changes.items():
            current = rules.get(key, DEFAULT_RULE)
            if current != expected or _count(count) <= current['craft']:
                raise ValueError('Резервы изменились. Проверь их заново.')
            rules[key] = dict(current, craft=count)
        _atomic_json(self.path, dict(version=1, limit=self.limit, items=rules, sets=self.sets))
        self.items = rules

    def change(self, args, items, sets):
        if not any(k in args for k in ('limit', 'item', 'set')):
            return
        limit = _count(args.get('limit', self.limit), 40)
        if not limit:
            raise ValueError('Нужно от 1 до 40 объявлений')
        rules, chosen = self.items.copy(), self.sets.copy()
        if 'item' in args:
            value = args['item']
            key = value.get('key') if isinstance(value, dict) else None
            if not isinstance(key, str) or not any(i.key == key for i in items):
                raise ValueError('Предмет отсутствует в текущем снимке')
            rule = _rule(value)
            if rule == DEFAULT_RULE:
                rules.pop(key, None)
            else:
                rules[key] = rule
        if 'set' in args:
            value = args['set']
            slug = value.get('slug') if isinstance(value, dict) else None
            if not isinstance(slug, str):
                raise ValueError('Выбери комплект')
            quantity = _count(value.get('quantity'))
            if not quantity and slug in chosen:
                chosen.pop(slug)
            elif any(s['slug'] == slug and s['composition_known'] for s in sets):
                if quantity:
                    chosen[slug] = quantity
            else:
                raise ValueError('Состав комплекта неизвестен. Сначала обнови состав на WFM')
        _atomic_json(self.path, dict(version=1, limit=limit, items=rules, sets=chosen))
        self.limit, self.items, self.sets = limit, rules, chosen


def fresh_price(item):
    """Only comparable online unit asks, within the existing automatic pricing window."""
    if (not item.market_id or not item.slug or getattr(item, 'price_scope', 'online') != 'online'
            or type(item.price_checked) not in (int, float)
            or not 0 <= time.time() - item.price_checked <= MAX_PRICE_AGE
            or type(item.best_sell) not in (int, float) or not 0 < item.best_sell <= 900000
            or type(item.sell_per_trade) is not int or item.sell_per_trade != 1):
        return None
    return suggest_price(item)


def unsafe_variant(item):
    if item.game_tradable is False:
        return 'Обмен запрещён в игре'
    if is_requiem_mod(item):
        try:
            inventory_variant(item)
        except ValueError as exc:
            return str(exc)
    elif item.max_rank is not None or item.source in ('RawUpgrades', 'Upgrades'):
        if (type(item.rank) is not int or type(item.max_rank) is not int
                or not 0 <= item.rank <= item.max_rank):
            return 'Ранг предмета не подтверждён'
    return ''


def _quoted_item(member, quantity):
    return Item('set:' + member['slug'], 'PrimeSet', '', quantity,
                slug=member['slug'], market_id=member['id'], **localized_names(member),
                best_sell=member['sell_unit'], price_checked=member['price_checked'],
                tradable=member.get('tradable'), set_root=True)


@dataclass
class _Option:
    value: int
    drafts: list
    keys: set
    reason: str
    group: dict | None = None
    choice: str = ''


class SaleStock:
    """The same physical stock ledger backs previews, manual actions and final preflight."""
    def __init__(self, items, orders, groups, book, *, orders_known=True, catalog=()):
        self.book = book
        # Engine handed us detached copies for this calculation (including transient price_scope).
        self.items = {i.key: i for i in items}
        self.rows, self.groups, self.set_items = {}, [], {}
        self.warning = ''
        self._blocked_items = {}
        self.direct = set()
        self.by_id = defaultdict(list)
        for it in self.items.values():
            if it.market_id:
                self.by_id[it.market_id].append(it)
        known_ids = set(self.by_id) | {g['id'] for g in groups}
        known_ids.update(row['id'] for row in catalog if isinstance(row.get('id'), str))
        sells = defaultdict(list)
        try:
            for order in distinct_orders(orders):
                if order['type'] != 'sell':
                    continue
                if order['itemId'] not in known_ids:
                    self.warning = 'Неизвестный товар в ордере. Обнови каталог WFM'
                sells[order['itemId']].append(order)
        except ValueError as exc:
            self.warning = str(exc)

        held, listed = defaultdict(int), defaultdict(int)
        # Resolve set commitments before any individual or bundle suggestion.
        for group in groups:
            slug, mid = group['slug'], group['id']
            qty = book.sets.get(slug, 0)
            active = sum(o['quantity'] for o in sells[mid])
            known = group['composition_known'] and bool(group['parts'])
            if not known and (qty or active):
                self.warning = f'Обнови состав «{group["name"]}» для проверки резервов и ордеров'
            entry = dict(slug=slug, **localized_names(group), quantity=qty, listed=active,
                         price=fresh_price(_quoted_item(group, 1)), parts_price=None,
                         available=None, known=known, parts=[], reason='', choice='')
            self.groups.append(entry)
            if not known:
                entry['reason'] = 'Состав неизвестен. Запроси данные WFM'
                continue
            for part in group['parts']:
                part_id, count = part['id'], part['quantity']
                held[part_id] += count * qty
                listed[part_id] += count * active
                candidates = self.by_id[part_id]
                it = candidates[0] if len(candidates) == 1 and candidates[0].slug == part['slug'] else None
                if it and (it.rank is not None or it.charges is not None or it.set_root
                           or (part.get('game_ref') and _normalized_ref(part['game_ref']) != _normalized_ref(it.game_ref))):
                    it = None
                quote = _quoted_item(part, 1)
                if it:
                    if part.get('tradable') is False or it.tradable is None:
                        it.tradable = part.get('tradable')
                    if fresh_price(quote) and (not fresh_price(it) or quote.price_checked > it.price_checked):
                        it.best_sell, it.price_checked = quote.best_sell, quote.price_checked
                        it.sell_per_trade, it.price_scope = 1, 'online'
                entry['parts'].append(dict(key=it.key if it else '', **localized_names(part, it),
                                           required=count, available=0,
                                           price=fresh_price(it or quote)))
            if all(p['price'] is not None for p in entry['parts']):
                entry['parts_price'] = sum(p['price'] * p['required'] for p in entry['parts'])
            self.set_items[slug] = _quoted_item(group, 0)
        for missing in book.sets.keys() - {g['slug'] for g in groups}:
            self.warning = 'В каталоге отсутствует выбранный комплект. Обнови каталог или сними резерв'
            self.groups.append(dict(slug=missing, **localized_names(fallback='Неизвестный комплект'),
                                    quantity=book.sets[missing],
                                    listed=None, known=False, available=None, price=None,
                                    parts_price=None, parts=[], reason=self.warning, choice=''))
        if not orders_known:
            self.warning = 'Ордера WFM не проверены. Проверь подключение и пересчитай план'
        # Reservations belong to an inventory key. WFM orders only identify a variant,
        # so charge each commitment once across all interchangeable physical stacks.
        direct, set_orders, set_holds = self._allocate(sells, listed, held)
        for it in self.items.values():
            self.rows[it.key] = self._row(it, direct[it.key], set_orders[it.key], set_holds[it.key])
        for group in self.groups:
            if self.warning:
                group['listed'] = group['available'] = None
                if group['known']:
                    group['reason'] = 'Остаток не подтверждён'
            if not group['known']:
                continue
            for part in group['parts']:
                stock = self.rows.get(part['key'])
                if stock:
                    part['available'] = stock['available']
            if not self.warning:
                group['available'] = min(p['available'] // p['required'] for p in group['parts'])
            self.set_items[group['slug']].quantity = group['available'] or 0
            if group['available']:
                self.items['set:' + group['slug']] = self.set_items[group['slug']]

    def _allocate(self, sells, listed, held):
        direct, set_orders, set_holds = defaultdict(int), defaultdict(int), defaultdict(int)
        for mid, items in self.by_id.items():
            if not (sells.get(mid) or listed.get(mid) or held.get(mid)):
                continue
            # Spend unreserved, tradable copies first. Show any shortage on one row.
            candidates = sorted(items, key=lambda it: (bool(unsafe_variant(it)) or not eligible(it)[0], it.key))
            remaining = {}
            for it in candidates:
                requested, _ = self.book.requested(it)
                remaining[it.key] = max(0, it.quantity - requested)

            def assign(stacks, count, ledger):
                for it in stacks:
                    spent = min(count, remaining[it.key])
                    ledger[it.key] += spent
                    remaining[it.key] -= spent
                    count -= spent
                    if not count:
                        return
                if stacks:
                    ledger[stacks[-1].key] += count

            assign(candidates, listed[mid], set_orders)
            assign(candidates, held[mid], set_holds)
            for order in sells[mid]:
                matches = []
                for it in candidates:
                    try:
                        variant = inventory_variant(it)
                    except ValueError:
                        continue  # This stack is already blocked by unsafe_variant.
                    try:
                        matched = matches_variant(order, variant)
                    except UnverifiedStarsError as exc:
                        # The order belongs to this item, but none of its stacks can
                        # prove a star configuration. Keep unrelated stock usable.
                        self._blocked_items[mid] = str(exc)
                        break
                    except ValueError as exc:
                        self.warning = str(exc)
                        continue
                    if matched:
                        matches.append(it)
                    # A missing rank may block creation for several ranks, but
                    # the order still spends its physical quantity only once.
                    if matched or potential_sell_duplicate(order, it):
                        self.direct.add(it.key)
                assign(matches, order['quantity'], direct)
        return direct, set_orders, set_holds

    def _row(self, it, direct, in_orders, in_sets):
        rule = self.book.items.get(it.key, DEFAULT_RULE)
        requested, floor = self.book.requested(it, in_sets)
        listed = direct + in_orders
        free = max(0, it.quantity - listed)
        reserved = min(requested, free)
        available = free - reserved
        reasons = []
        if it.equipped_quantity:
            reasons.append(f'Экипировано {it.equipped_quantity}')
        if it.unverified_quantity:
            reasons.append(f'Не проверено {it.unverified_quantity}')
        if direct:
            reasons.append(f'Уже есть ордер на {direct} шт.')
        elif it.key in self.direct:
            reasons.append('Возможен дубликат SELL. Проверь вариант существующего ордера')
        if in_orders:
            reasons.append(f'В ордерах комплектов {in_orders} шт.')
        if requested > free or listed > it.quantity:
            reasons.append(f'Не хватает {requested + listed - it.quantity} шт. для резервов и ордеров')
        if floor and requested == 1:
            reasons.append('Защита последней копии')
        for label, n in [('Ручной резерв', rule['manual']), ('Крафт', rule['craft']),
                         ('Мастерство', rule['mastery']), ('Комплекты', in_sets)]:
            if n:
                reasons.append(f'{label} × {n}')
        price = fresh_price(it)
        if it.quantity:
            problem = unsafe_variant(it)
            ok, why = eligible(it)
            if problem or not ok or it.set_root:
                available = 0
                reasons.append(problem or (why if not ok else 'Нужно проверить состав комплекта'))
            if price is None and it.slug and it.market_id:
                reasons.append('Нет свежей цены продажи за штуку')
        if it.market_id in self._blocked_items:
            listed, available = None, 0
            reasons.append(self._blocked_items[it.market_id])
        if not reasons:
            reasons.append('Свободный остаток' if it.quantity else 'Нет в наличии')
        return dict(key=it.key, **localized_names(it), slug=it.slug, rank=it.rank, charges=it.charges,
                    total=it.quantity + it.equipped_quantity + it.unverified_quantity,
                    equipped=it.equipped_quantity, unverified=it.unverified_quantity,
                    reserved=reserved, sets=in_sets, listed=None if self.warning else listed,
                    available=None if self.warning else available, planned=0,
                    price=price, reason=' · '.join(reasons), **rule)

    def check_quantity(self, key, quantity):
        if self.warning:
            raise ValueError(self.warning)
        item = self.items.get(key)
        if not item or type(quantity) is not int or quantity < 1:
            raise ValueError('Не подтверждены предмет и количество')
        limit, _ = variant_capacity(self, item.market_id, inventory_variant(item), item.slug)
        # A draft also commits to a specific stack. Never consume a different
        # stack's free copies to bypass a reservation on that key.
        row = self.rows.get(key)
        if quantity > limit or (row and quantity > row['available']):
            raise ValueError('Недостаточный остаток с учётом резервов и ордеров')

    def _set_option(self, group, token):
        if not group['known']:
            return None
        parts = group['parts']
        if not group['available']:
            missing = [p['name'] for p in parts if (p['available'] or 0) < p['required']]
            group['reason'] = 'Недостаточно проверенных деталей — ' + ', '.join(missing)
            return None
        price, split = group['price'], group['parts_price']
        if price is None or split is None:
            group['reason'] = 'Цена неизвестна. Обнови цены комплекта и деталей'
            return None
        keys = {p['key'] for p in parts}
        for key in keys:
            it = self.items[key]
            if unsafe_variant(it) or not eligible(it)[0]:
                group['reason'] = f'Обмен не проверен — {item_name(it)}'
                return None
        root = self.set_items[group['slug']]
        try:
            if price >= split:
                if group['listed']:
                    group['reason'] = 'На комплект уже есть ордер'
                    return None
                drafts = [make_draft(root, token)]
                reason = (f'Комплект дороже на {price-split} пл.' if price > split
                          else 'Цена одинакова. Достаточно одного ордера')
                return _Option(price, drafts, keys, reason, group, 'set')
            if keys & self.direct:
                group['reason'] = 'На часть деталей уже есть ордер'
                return None
            drafts = [make_draft(self.items[p['key']], token, quantity=p['required']) for p in parts]
            return _Option(split, drafts, keys, f'По частям дороже на {split-price} пл.', group, 'parts')
        except ValueError as exc:
            group['reason'] = str(exc)
            return None

    def allocation(self):
        # A new recipe must be reviewed even if its root ID and selling price did not change.
        return {g['slug']: (g['choice'], tuple(sorted((p['key'], p['required']) for p in g['parts'])))
                for g in self.groups if g['choice']}

    def recommend(self, token):
        if self.warning:
            return []
        options, grouped = [], set()
        for group in self.groups:
            option = self._set_option(group, token)
            if group['available']:
                # Never silently split a complete set with an incomplete comparison.
                for part in group['parts']:
                    grouped.add(part['key'])
                    if not option:
                        self.rows[part['key']]['reason'] += ' · ' + group['reason']
            if option:
                options.append(option)
        for key, row in self.rows.items():
            it = self.items[key]
            if (not row['available'] or not row['price'] or key in self.direct
                    or key in grouped or unsafe_variant(it) or it.set_root):
                continue
            try:
                draft = make_draft(it, token)
            except ValueError:
                continue
            options.append(_Option(draft.platinum, [draft], {key},
                                   f'Свободно {row["available"]} шт. · Цена WFM за штуку'))
        # A bundle or a complete split is indivisible, even at the listing limit.
        chosen, used, identities = [], set(), set()
        for op in sorted(options, key=lambda x: -x.value):
            markets = {(d.market_id, d.rank, d.charges) for d in op.drafts}
            if op.keys & used or markets & identities or len(markets) != len(op.drafts):
                why = 'Уже учтено в другом предложении'
            elif len(chosen) + len(op.drafts) > self.book.limit:
                why = 'Не хватает мест в плане'
            else:
                why = ''
            if why:
                if op.group:
                    op.group['reason'] = why
                for key in op.keys - used:
                    self.rows[key]['reason'] += ' · ' + why
                continue
            if op.group:
                op.group.update(choice=op.choice, reason=op.reason)
                if op.choice == 'set':
                    for key in op.keys:
                        self.rows[key]['reason'] += ' · В составе «' + op.group['name'] + '»'
            for draft in op.drafts:
                draft.reason = op.reason
                if draft.item_key in self.rows:
                    row = self.rows[draft.item_key]
                    row['planned'] = draft.quantity
                    row['reason'] = op.reason if row['reason'] == 'Свободный остаток' else row['reason'] + ' · ' + op.reason
            chosen.extend(op.drafts)
            used.update(op.keys)
            identities.update(markets)
        return chosen
