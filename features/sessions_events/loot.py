"""Local reward journal. Only confirmed game trades can allocate sale proceeds."""
from __future__ import annotations

from collections import defaultdict
import math

from trade_analytics import cost_key

COMMANDS = {
    'journal': (), 'manual': ('id', 'event_id', 'item', 'quantity', 'method'),
    'confirm': ('id', 'event_id', 'own', 'selected', 'method'),
    'dismiss': ('id', 'event_id'),
    'journal_page': ('id', 'offset', 'pending_offset'),
    'attribute': ('id', 'event_id', 'origin', 'revision'),
}
OPTIONAL = {'refinement', 'rarity', 'selected_rarity'}
ATTRIBUTE_OPTIONAL = {'sale_id', 'quantity'}
SALE_PAGE_SIZE = 5
RARITIES = ('common', 'uncommon', 'rare')
REFINEMENTS = ('Intact', 'Exceptional', 'Flawless', 'Radiant')
MIN_SAMPLE = 20


def _id(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 160:
        raise ValueError('Некорректный идентификатор награды')
    return value


def _slot(item):
    if not isinstance(item, dict):
        raise ValueError('Некорректный предмет')
    slot = {}
    for key in ('slug', 'name', 'name_ru', 'name_en'):
        value = item.get(key) or ''
        if not isinstance(value, str) or len(value) > 256:
            raise ValueError('Некорректное название награды')
        slot[key] = value.strip()
    price, chance, rarity = item.get('price'), item.get('rare_chance'), item.get('rarity')
    if (price is not None and (type(price) not in (int, float) or not 0 <= price <= 999999999)
            or chance is not None and (type(chance) not in (int, float) or not 0 < chance <= 1)
            or rarity is not None and rarity not in RARITIES):
        raise ValueError('Некорректные данные награды')
    return dict(slot, price=price, rarity=rarity, rare_chance=chance)


def _checkpoint(data, entries):
    # Recover only sales newer than the last addition to the set of eligible rewards.
    data['before_rewards'] = [r['event_id'] for r in entries if r.get('event') == 'game_trade'
                              and r.get('event_id')]


def capture(data, event_id, slots, now, entries):
    current = data['current']
    if not current or current['status'] != 'running' or _id(event_id) in data.get('drops', {}):
        return False
    if not isinstance(slots, list) or not 1 <= len(slots) <= 4:
        raise ValueError('Ожидается от одной до четырёх наград')
    slots = [_slot(s) for s in slots]
    if not any(s['name'] for s in slots):
        return False
    event = dict(event_id=event_id, session_id=current['id'], at=now, slots=slots)
    data['drops'] = {**data.get('drops', {}), event_id: event}
    _checkpoint(data, entries)
    return True


def _choice(slots, index):
    if type(index) is not int or not 0 <= index < len(slots) or not slots[index]['name']:
        raise ValueError('Выбери распознанную награду')
    return slots[index]


def change(data, args, now, enrich, entries):
    action, sid, key = args['action'], args['id'], _id(args['event_id'])
    drops = data.get('drops', {})
    event = drops.get(key)
    current = data['current']
    if action == 'attribute':
        # A trade proves payment, not which inventory copy was exchanged.
        # Classify one actual exchange, optionally splitting its quantity.
        if (not event or event['session_id'] != sid or 'selected' not in event
                or type(args['revision']) is not int or args['revision'] != _revision(event)
                or args['origin'] not in ('loot', 'stock')):
            raise ValueError('Привязка продажи изменилась. Обнови журнал.')
        proposals = _proposals(event)
        sale_id = args.get('sale_id')
        if sale_id is None and len(proposals) == 1:  # Older single-sale callers.
            sale_id = proposals[0]['sale_id']
        sale = next((p for p in proposals if p['sale_id'] == sale_id), None)
        if sale is None:
            raise ValueError('Выбери конкретную продажу. Обнови журнал.')
        qty = args.get('quantity', sale['quantity'] if args['origin'] == 'loot' else 0)
        if (type(qty) is not int or not 0 <= qty <= sale['quantity']
                or (args['origin'] == 'stock' and qty != 0)
                or (args['origin'] == 'loot' and qty == 0)
                or (sale.get('legacy') and qty not in (0, sale['quantity']))):
            raise ValueError('Некорректное количество из добычи')
        confirmed_qty = event.get('confirmed_sold', 0) + qty
        confirmed_revenue = event.get('confirmed_revenue', 0) + sale['payout'] * qty / sale['quantity']
        remaining = [p for p in proposals if p['sale_id'] != sale_id]
        reward = dict(event, origin=args['origin'], revision=_revision(event) + 1,
                      pending_sales=remaining, confirmed_sold=confirmed_qty,
                      confirmed_revenue=confirmed_revenue,
                      sold=confirmed_qty + sum(p['quantity'] for p in remaining),
                      sold_price=confirmed_revenue + sum(p['payout'] for p in remaining))
        # If a review frees reserved units, offer the next previously deferred sale.
        _resolve(data, key, reward)
        data['drops'] = {**drops, key: reward}
        return
    if action == 'manual':
        if not current or current['id'] != sid or current['status'] != 'running':
            raise ValueError('Для добавления добычи нужна активная сессия')
        if event is not None:
            if event.get('manual') and event['session_id'] == sid:
                return
            raise ValueError('Награда уже записана')
        qty = args['quantity']
        slot = _slot(args['item'])
        if type(qty) is not int or not 1 <= qty <= 9999 or not slot['name']:
            raise ValueError('Укажи предмет и количество от 1 до 9999')
        reward = dict(event_id=key, session_id=sid, at=now, slots=[slot], manual=True,
                      quantity=qty, own=None, selected=0)
    else:
        if not event or event['session_id'] != sid or 'selected' in event or event.get('dismissed'):
            raise ValueError('Награда уже обработана или устарела')
        if action == 'dismiss':
            _resolve(data, key, None)
            data['drops'] = {**drops, key: dict(session_id=sid, dismissed=True)}
            return
        slots = [dict(s) for s in event['slots']]
        own, selected, refinement = args['own'], args['selected'], args.get('refinement')
        _choice(slots, selected)
        if own is not None:
            _choice(slots, own)
        if refinement is not None and (own is None or refinement not in REFINEMENTS):
            raise ValueError('Проверь уровень улучшения своей реликвии')
        for index, field in ((own, 'rarity'), (selected, 'selected_rarity')):
            rarity = args.get(field)
            if rarity is not None:
                if index is None or rarity not in RARITIES:
                    raise ValueError('Проверь редкость награды')
                if own == selected and args.get('rarity') not in (None, rarity):
                    raise ValueError('Для одной награды указана разная редкость')
                slots[index]['rarity'] = rarity
        if enrich:
            slots = [_slot(enrich(s, refinement if i == own else None)) if s['name'] else s
                     for i, s in enumerate(slots)]
        reward = dict(event, slots=slots, own=own, selected=selected, quantity=1,
                      refinement=refinement, manual=False)
    method = args['method']
    if not isinstance(method, str) or len(method) > 48:
        raise ValueError('Название способа фарма должно быть не длиннее 48 символов')
    reward.update(method=' '.join(method.split()) or 'Без категории', sold=0, sold_price=0, sales=[])
    if not reward['manual']:
        _resolve(data, key, reward)
    data['drops'] = {**drops, key: reward}
    _checkpoint(data, entries)


def _picked(reward):
    return reward['slots'][reward['selected']]


def _matches(item, slot):
    return any(item == cost_key(slot[field]) for field in ('name', 'name_ru', 'name_en'))


def _revision(event):
    return event.get('revision', len(event['sales']))


def _proposals(event):
    if 'pending_sales' in event:
        return event['pending_sales']
    # Preserve pre-release aggregate data without inventing transaction splits.
    qty = event['sold'] - event.get('confirmed_sold', 0)
    if qty:
        return [dict(sale_id='__legacy_aggregate__', quantity=qty,
                     payout=event['sold_price'] - event.get('confirmed_revenue', 0),
                     legacy=True)]
    return []


def _allocate(reward, sale):
    units = min(sale['left'], reward['quantity'] - reward['sold'])
    if units:
        reward.pop('origin', None)
        payout = sale['unit_price'] * units
        proposals = _proposals(reward)
        prior = next((p for p in proposals if p['sale_id'] == sale['key'] and not p.get('legacy')), None)
        if prior:
            reward['pending_sales'] = [dict(p, quantity=p['quantity'] + units, payout=p['payout'] + payout)
                                       if p is prior else p for p in proposals]
        else:
            reward['pending_sales'] = [*proposals, dict(
                sale_id=sale['key'], quantity=units, payout=payout, when=sale.get('when', ''))]
        reward['revision'] = _revision(reward) + 1
        reward['sold'] += units
        reward['sold_price'] += payout
        if sale['key'] not in reward['sales']:
            reward['sales'] = [*reward['sales'], sale['key']]
        sale['left'] -= units


def _resolve(data, key, reward):
    """One shared remaining quantity across all undecided screens for the same item."""
    held = []
    for sale in data.get('held_sales', ()):
        if key in sale['pending']:
            sale = dict(sale)
            if (reward and _matches(sale['item'], _picked(reward))
                    and reward.get('confirmed_sold', 0) < reward['quantity']):
                _allocate(reward, sale)
            else:
                sale['pending'] = [p for p in sale['pending'] if p != key]
        if sale['left'] and sale['pending']:
            held.append(sale)
    data['held_sales'] = held


def prune(data):
    retained = {r['id'] for r in data['history']}
    drops = {k: v for k, v in data['drops'].items() if v['session_id'] in retained}
    data['drops'] = drops
    data['held_sales'] = [dict(sale, pending=[p for p in sale['pending'] if p in drops])
                          for sale in data.get('held_sales', ())
                          if any(p in drops for p in sale['pending'])]


def match_sale(data, row):
    """Allocate a priced single-item exchange FIFO, including sales outside a session."""
    drops = data.get('drops')
    qty, price, key = row.get('quantity'), row.get('price'), row.get('event_id')
    if (not drops or row.get('event') != 'game_trade' or row.get('direction') != 'sell'
            or not key or type(qty) is not int or qty <= 0 or type(price) is not int
            or price < 0 or row.get('received') or key in data.get('before_rewards', ())):
        return False
    name = row.get('name')
    offered = row.get('offered', [(name, qty)])
    if (not isinstance(offered, (list, tuple)) or len(offered) != 1
            or not isinstance(offered[0], (list, tuple)) or len(offered[0]) != 2
            or not isinstance(offered[0][0], str) or type(offered[0][1]) is not int
            or offered[0][1] != qty):
        return False
    item = cost_key(offered[0][0])
    if not item or (name and item != cost_key(name)):
        return False
    held = data.get('held_sales', [])
    if any(s['key'] == key for s in held):
        return False
    matches, pending = [], []
    for reward in drops.values():
        if key in reward.get('sales', ()):
            return False
        if 'selected' in reward:
            if _matches(item, _picked(reward)) and reward.get('confirmed_sold', 0) < reward['quantity']:
                # Unreviewed allocations reserve capacity but do not prove which
                # copy sold. Retain the exchange for later review if all units
                # are temporarily reserved by another tentative allocation.
                pending.append(reward['event_id'])
                if reward['sold'] < reward['quantity']:
                    matches.append(reward)
        elif any(_matches(item, slot) for slot in reward.get('slots', ())):
            pending.append(reward['event_id'])
    if not matches and not pending:
        return False
    sale = dict(key=key, item=item, left=qty, unit_price=price / qty, pending=pending,
                when=str(row.get('when') or '')[:32])
    if matches:
        updated = drops.copy()
        for reward in matches:
            updated[reward['event_id']] = copy = reward.copy()
            _allocate(copy, sale)
            if not sale['left']:
                break
        data['drops'] = updated
    if pending and sale['left']:
        data['held_sales'] = [*held, sale]
    return True


def _estimate(rewards):
    if not rewards:
        return None
    total = 0
    for r in rewards:
        remaining = r['quantity'] - r.get('confirmed_sold', 0)
        if remaining:
            price = _picked(r)['price']
            if price is None:
                return None
            total += remaining * price
    return round(total, 2)


def _totals(rewards):
    count = unpriced = priced = sold = revenue = rare = known = 0
    for r in rewards:
        slot, qty = _picked(r), r['quantity']
        count += qty
        if slot['price'] is None:
            unpriced += qty
        else:
            priced += slot['price'] * qty
        sold += r.get('confirmed_sold', 0)
        revenue += r.get('confirmed_revenue', 0)
        if slot['rarity'] is not None:
            known += qty
            rare += qty if slot['rarity'] == 'rare' else 0
    return dict(count=count, unpriced=unpriced, priced_total=round(priced, 2),
                potential=None if unpriced or not count else round(priced, 2),
                sold=sold, revenue=round(revenue, 2), rare=rare, known=known)


def _hourly(value, seconds):
    return round(value * 3600 / seconds, 2) if seconds and value is not None else None


def _methods(rewards, sessions):
    groups = defaultdict(list)
    methods = defaultdict(set)
    for r in rewards:
        groups[r['method']].append(r)
        methods[r['session_id']].add(r['method'])
    durations = defaultdict(float)
    mixed = set()
    for session in sessions:
        names = methods[session['id']]
        if len(names) == 1 and session['active_seconds'] > 0:
            durations[next(iter(names))] += session['active_seconds']
        else:
            # No timestamps for method switches. Don't divide a mixed run equally.
            mixed.update(names)
    result = []
    for name, rows in groups.items():
        seconds = None if name in mixed else durations[name]
        totals = _totals(rows)
        result.append(dict(totals, method=name, active_seconds=seconds,
                           actual_per_hour=_hourly(totals['revenue'], seconds),
                           per_hour=_hourly(totals['potential'], seconds)))
    return result


def _luck(rewards):
    sample = rare = expected = 0
    for r in rewards:
        if r['own'] is None:
            continue
        own = r['slots'][r['own']]
        if own['rarity'] is not None and own['rare_chance'] is not None:
            sample += 1
            rare += int(own['rarity'] == 'rare')
            expected += own['rare_chance']
    return dict(sample=sample, rare=rare, expected=round(expected, 4),
                ratio=round(rare / expected, 4) if sample >= MIN_SAMPLE else None)


def _earnings(rewards):
    totals = {}
    for reward in rewards:
        if reward.get('confirmed_sold'):
            slot = _picked(reward)
            key = slot['slug'] or cost_key(slot['name'])
            item = totals.setdefault(key, dict(name=slot['name'], slug=slot['slug'], sold=0, revenue=0))
            item['sold'] += reward['confirmed_sold']
            item['revenue'] += reward['confirmed_revenue']
    top = sorted(totals.values(), key=lambda row: row['revenue'], reverse=True)[:5]
    return [dict(row, revenue=round(row['revenue'], 2)) for row in top]


def _stats(rewards, seconds):
    ally_count = gain = 0
    for r in rewards:
        if r['own'] is None:
            continue
        own = r['slots'][r['own']]
        if r['selected'] != r['own'] and own['price'] is not None and _picked(r)['price'] is not None:
            ally_count += 1
            gain += _picked(r)['price'] - own['price']
    totals = _totals(rewards)
    value = totals['potential']
    best = {}
    for r in rewards:
        slot = _picked(r)
        key = slot['slug'] or cost_key(slot['name'])
        if slot['price'] is not None and (key not in best or slot['price'] > best[key]['price']):
            best[key] = slot
    best = sorted(best.values(), key=lambda s: s['price'], reverse=True)[:3]
    return dict(totals, unsold=_estimate(rewards), best=best,
                confirmed_sold=totals['sold'], confirmed_revenue=totals['revenue'],
                actual_per_hour=_hourly(totals['revenue'], seconds),
                per_hour=_hourly(value, seconds),
                ally_gain=round(gain, 2) if ally_count else None, ally_count=ally_count,
                luck=_luck(rewards))


PAGE_SIZE = 10


def page(data, args):
    sid = args['id']
    offsets = (args['offset'], args['pending_offset'])
    if any(type(n) is not int or n < 0 for n in offsets):
        raise ValueError('Некорректная страница журнала')
    if not any(row and row['id'] == sid for row in [data['current'], *data['history']]):
        raise ValueError('Сессия недоступна')
    result = dict(rewards=[], pending=[], reward_count=0, pending_count=0,
                  offset=offsets[0], pending_offset=offsets[1])
    for event in reversed(data.get('drops', {}).values()):
        if event['session_id'] != sid or event.get('dismissed'):
            continue
        selected = 'selected' in event
        count, rows, offset = (('reward_count', 'rewards', offsets[0]) if selected
                               else ('pending_count', 'pending', offsets[1]))
        index = result[count]
        result[count] += 1
        if offset <= index < offset + PAGE_SIZE:
            row = {k: v for k, v in event.items() if k not in ('sales', 'pending_sales')}
            if selected:
                row.setdefault('confirmed_sold', 0)
                row.setdefault('confirmed_revenue', 0)
                proposals = _proposals(event)
                row.update(revision=_revision(event), verified=not proposals,
                           pending_sales=proposals[:SALE_PAGE_SIZE], pending_sale_count=len(proposals))
            result[rows].append(row)
    return result


def decorate(snapshot, data, detailed):
    rewards, pending = defaultdict(list), defaultdict(int)
    for event in reversed(data.get('drops', {}).values()):
        if 'selected' in event:
            rewards[event['session_id']].append(event)
        elif detailed and not event.get('dismissed'):
            pending[event['session_id']] += 1

    def session(row):
        events = rewards[row['id']]
        if not detailed:
            return dict(row, loot_estimate=_estimate(events), reward_count=len(events),
                        reward_units=sum(r['quantity'] for r in events)) if events else row
        return dict(row, pending_count=pending[row['id']], reward_count=len(events),
                    stats=_stats(events, row['active_seconds']))

    if snapshot['current']:
        snapshot['current'] = session(snapshot['current'])
    snapshot['history'] = [session(row) for row in snapshot['history']]
    if detailed:
        all_rewards = [r for group in rewards.values() for r in group]
        sessions = [*snapshot['history']]
        if snapshot['current']:
            sessions.append(snapshot['current'])
        snapshot.update(methods=_methods(all_rewards, sessions), luck=_luck(all_rewards),
                        earnings=_earnings(all_rewards))
    return snapshot


def restore(data, entries):
    drops = data.get('drops', {})
    if not isinstance(drops, dict) or not isinstance(data.get('before_rewards', []), list):
        raise ValueError('Повреждён журнал добычи')
    if not drops:
        return
    ids = {s['id'] for s in data['history']}
    if data['current']:
        ids.add(data['current']['id'])
    for key, event in drops.items():
        if event['session_id'] not in ids:
            raise ValueError('Не найдена сессия награды')
        if event.get('dismissed'):
            continue
        if _id(event['event_id']) != key or not 1 <= len(event['slots']) <= 4:
            raise ValueError('Повреждена запись награды')
        slots = [_slot(s) for s in event['slots']]
        if 'selected' in event:
            _choice(slots, event['selected'])
            if event['own'] is not None:
                _choice(slots, event['own'])
            if (not 0 <= event.get('confirmed_sold', 0) <= event['sold'] <= event['quantity'] <= 9999
                    or not 0 <= event.get('confirmed_revenue', 0) <= event['sold_price']
                    or not 0 <= event['sold_price'] < float('inf')
                    or not isinstance(event['sales'], list) or not isinstance(event['method'], str)):
                raise ValueError('Повреждена запись о продаже награды')
            proposals = _proposals(event)
            if (not isinstance(proposals, list) or type(_revision(event)) is not int
                    or any(not isinstance(p, dict) or type(p.get('quantity')) is not int
                           or p['quantity'] <= 0 or not isinstance(p.get('sale_id'), str)
                           or type(p.get('payout')) not in (int, float)
                           or not 0 <= p['payout'] < float('inf')
                           or (not p.get('legacy') and p['sale_id'] not in event['sales'])
                           for p in proposals)
                    or len({p['sale_id'] for p in proposals}) != len(proposals)
                    or sum(p['quantity'] for p in proposals) != event['sold'] - event.get('confirmed_sold', 0)
                    or not math.isclose(sum(p['payout'] for p in proposals) + event.get('confirmed_revenue', 0),
                                        event['sold_price'], rel_tol=1e-12, abs_tol=1e-6)):
                raise ValueError('Повреждена запись ожидающей привязки продажи')
    for sale in data.get('held_sales', ()):
        if (not isinstance(sale['pending'], list) or type(sale['left']) is not int or sale['left'] <= 0
                or not isinstance(sale['item'], str) or not isinstance(sale['key'], str)
                or not 0 <= sale['unit_price'] < float('inf')):
            raise ValueError('Повреждена запись ожидающей продажи')
    for row in entries:
        match_sale(data, row)
