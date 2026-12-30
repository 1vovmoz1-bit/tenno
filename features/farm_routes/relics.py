"""Join existing collection, relic planner and world snapshots without refreshing them."""
from __future__ import annotations

import time
from collections import defaultdict

from relic_contents import STATE_RU, TIERS, available_states, relic_name_ru, requiem_source
from relic_scanner import normalize_name
from world_events import Event, MISSION_RU, TIER_RU


def _labels(row):
    for key in ('name', 'name_en', 'name_ru', 'aliases', 'search_alias', 'search_aliases'):
        value = row.get(key)
        for label in value if isinstance(value, (tuple, list)) else (value,):
            if isinstance(label, str) and (name := normalize_name(label)):
                yield name


def _fissures(events, now):
    by_tier = defaultdict(list)
    for event in events or ():
        row = vars(event) if isinstance(event, Event) else event
        if not isinstance(row, dict) or row.get('kind', 'fissure') != 'fissure' or row.get('expired') is True:
            continue
        expiry = row.get('expiry')
        node = row.get('node')
        if type(expiry) not in (int, float) or not now < expiry < float('inf') or int(expiry) <= now:
            continue
        if not isinstance(node, str) or node.strip() in ('', '—', 'Локация не определена', 'Неизвестная локация'):
            continue
        tier = str(row.get('tier') or '').strip()
        tier = TIER_RU.get(tier.casefold(), tier.capitalize())
        mission = str(row.get('mission') or '').strip()
        mode = f'Разрыв {tier}'
        if mission and mission != '—':
            mode += ' · ' + MISSION_RU.get(mission.casefold(), mission)
        hard = row.get('is_hard')
        conditions = ['Стальной путь'] if hard is True else ([] if hard is False else ['Сложность не указана'])
        by_tier[tier].append(dict(location=node.strip(), mode=mode, expires=int(expiry), conditions=conditions))
    return by_tier


def _stock(inventory):
    # The planner omits empty stacks. An unidentified grade cannot prove a zero.
    amounts, uncertain = defaultdict(int), set()
    for stack in inventory or ():
        if not isinstance(stack, dict) or not isinstance(stack.get('id'), str):
            continue
        name, grade, quantity = stack['id'], stack.get('state'), stack.get('quantity')
        if grade not in STATE_RU or type(quantity) is not int or quantity < 0:
            uncertain.add(name)
        else:
            amounts[name, grade] += quantity
    return amounts, uncertain


def relic_sources(items, relics, fissures, *, now=None):
    """Project one alternative per grade and active fissure. All timestamps are Unix seconds."""
    if not relics or not relics.get('tables'):
        return {}
    # Planner rewards use WFM slugs or drop labels. Collection IDs are usually /Lotus/ refs.
    labels, ids = defaultdict(set), set()
    for item in items:
        ids.add(item['id'])
        for label in _labels(item):
            labels[label].add(item['id'])

    active = _fissures(fissures, time.time() if now is None else now)
    inventory = relics.get('inventory')
    amounts, uncertain = _stock(inventory)
    result = defaultdict(list)
    for table in relics['tables']:
        if not isinstance(table, dict):
            continue
        name, grade = table.get('id'), table.get('state')
        if not isinstance(name, str) or grade not in STATE_RU:
            continue
        era, _, code = name.partition(' ')
        era = TIERS.get(era.casefold())
        if not era or grade not in available_states(era, code):
            continue
        tier = TIER_RU[era.casefold()]
        events = active[tier]
        if era.casefold() != 'requiem':
            events = events + active[TIER_RU['omnia']]
        if not events:
            events = [dict(location=f'Разрыв {tier}', mode='Вскрытие реликвии', expires=None,
                           conditions=['Нет данных об активном Разрыве'])]
        quantity = amounts.get((name, grade), None if inventory is None or name in uncertain else 0)
        stock = 'запас неизвестен' if quantity is None else f'в запасе {quantity}'
        title = relic_name_ru(era, code)
        detail = f'{title} · {STATE_RU[grade]} · {stock}'
        source = requiem_source(code) if era == 'Requiem' else 'Награды реликвий · WFCD (кэш)'
        for reward in table.get('rewards') or ():
            if not isinstance(reward, dict):
                continue
            item_id = reward.get('id')
            if item_id not in ids:
                matches = {ref for key in _labels(reward) for ref in labels.get(key, ())}
                if len(matches) != 1:
                    continue
                item_id, = matches
            chance = reward.get('chance')
            if type(chance) not in (int, float) or not 0 <= chance <= 100:
                chance = None
            for event in events:
                # A player picks one relic and one reward per opening. Never bundle these
                # as simultaneous drops even if two alternatives share a fissure ID.
                available = (False if quantity == 0 or chance == 0 else
                             None if event['expires'] is None or quantity is None else True)
                result[item_id].append({
                    **event, 'kind': 'relic', 'relic': f'Реликвия {title}', 'mission': '', 'rotation': '', 'chance': chance,
                    'available': available, 'source': source, 'detail': detail,
                })
    return dict(result)
