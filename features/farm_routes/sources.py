"""Read-only projections of WFCD drop locations and the bundled resource guide."""
from __future__ import annotations

import math
import re
from dataclasses import asdict

from catalog_sources_ru import source_ru
from resource_guide import ZONES, guide_for
from world_events import Event, MISSION_RU
from relic_contents import STATE_RU, relic_name_ru, requiem_contents

# Names from WFCD i18n/ru. The guide stores English equipment identifiers.
_TOOLS = {
    'Lanzo / Tulok / Peram': 'Ланзо / Тулок / Перам', 'Peram': 'Перам',
    'Shockprod / Stunna': 'Шокпрод / Станна', 'Spari / Ebisu': 'Спари / Эбису',
    'Sunpoint Plasma Drill': 'Сол-точечный плазменный бур',
}
_BAIT = {
    'Norg Bait': 'Наживка на Норгу', 'Cuthol Bait': 'Наживка на Кутола',
    'Twilight Bait': 'Сумеречная наживка', 'Murkray Bait': 'Наживка на Мюркрея',
    'Glappid Bait': 'Наживка на Глаппиду', 'Longwinder Bait': 'Приманка на длиннокрута',
    'Narrow-Spectrum Bait': 'Наживка узкого спектра', 'Tromyzon Bait': 'Наживка на тромазона',
    'Charamote Bait': 'Наживка на карамота', 'Synathid Bait': 'Наживка на синафиду',
    'Fass Residue': 'Останки Фэза', 'Vome Residue': 'Останки Воум',
    'Processed Fass Residue': 'Обработанные останки Фэза',
    'Processed Vome Residue': 'Обработанные останки Воум',
}
_ZONES = {ZONES['E']: 'cetus', ZONES['V']: 'vallis', ZONES['C']: 'cambion'}
_PHASES = {'День', 'Ночь', 'Тепло', 'Холод', 'Фэсс', 'Вом'}
_NODE = re.compile(r'([^/]+)/(.+) \(([^()]+)\)')
_ROTATION = re.compile(r', (?:Rotation|ротация) ([A-Z])$', re.I)
_RELIC = re.compile(r'(?:Реликвия |(?:Lith|Meso|Neo|Axi|Requiem) \w+ Relic\b)')
_REPEATABLE = {'survival', 'defense', 'interception', 'excavation', 'disruption', 'void cascade'}


def current_cycles(events, now):
    result = {}
    for entry in events:
        row = asdict(entry) if isinstance(entry, Event) else entry
        if not isinstance(row, dict) or row.get('kind', 'cycle') != 'cycle':
            continue
        end = row.get('expiry')
        if (row.get('key') in _ZONES.values() and row.get('state') in _PHASES and type(end) in (float, int)
                and now < end < math.inf and not row.get('expired')):
            result[row['key']] = {'state': row['state'], 'expires': end}
    return result


def gathering(item, cycles):
    category = item['category']
    fish = category == 'Fish'
    guide = guide_for('Fish' if fish else 'Resources', item['name_en'])
    if not guide or category not in ('Fish', 'Resources', 'Gems', 'Ores'):
        return None
    zone, phase = guide['zone'], guide['phase']
    details = [guide['habitat']]
    if fish:
        details.append('Без специальной наживки' if guide['bait'] == 'Не требуется' else
                       _BAIT.get(guide['bait'], guide['bait']))
    else:
        details.append('Редкость — ' + guide['rarity'].lower())
    equipment = guide['equipment']
    for original, translation in _TOOLS.items():
        equipment = equipment.replace(original, translation)
    return dict(kind='farm', location=zone, mode='Рыбалка' if fish else 'Добыча минералов',
                mission='zone:' + zone, phase=phase if phase in _PHASES else '',
                cycle=cycles.get(_ZONES.get(zone)), conditions=[phase, equipment],
                source='Warframe Wiki · ' + ('Рыбалка' if fish else 'Горное дело'),
                url=guide['guide_source'], detail=' · '.join(details),
                rotation='', chance=None, expires=None)


def drop_source(drop):
    """WFCD chance is already a percentage. Compact locations lose this field."""
    raw = drop.get('location')
    if not isinstance(raw, str) or not (raw := raw.strip()) or _RELIC.match(raw):
        return None
    rotation = _ROTATION.search(raw)
    site = raw[:rotation.start()] if rotation else raw
    node = _NODE.fullmatch(site)
    conditions, mission = [], ''
    if node:
        planet, name, mode = node.groups()
        location = source_ru(planet) + ' · ' + name
        # A common planet, boss or single reward table does not establish a shared run.
        if mode.casefold() in _REPEATABLE and rotation:
            mission = 'node:' + site.casefold()
        mode = MISSION_RU.get(mode.casefold(), source_ru(mode))
    else:
        location, _, access = source_ru(site).partition(' · ')
        if access:
            conditions.append(access)
        mode = 'Источник получения'
    if not conditions:
        conditions.append('Условия доступа неизвестны')
    if node and not rotation:
        conditions.append('Ротация неизвестна')
    chance = drop.get('chance')
    if type(chance) not in (int, float) or not 0 <= chance <= 100:
        chance = None
    return dict(kind='farm', location=location, mode=mode, mission=mission,
                rotation=rotation[1].upper() if rotation else '', chance=chance,
                conditions=conditions, detail='',
                source='WFCD · таблица наград' if 'chance' in drop else 'WFCD · энциклопедия',
                expires=None)


def farm_sources(item, row, cycles):
    if guide := gathering(item, cycles):
        return [guide]  # Fish trophy blueprints are not the fish.
    drops = row.get('drops')
    if not isinstance(drops, list) or not drops:
        drops = [{'location': loc} for loc in row.get('locations') or ()]
    result = []
    for drop in drops:
        if not isinstance(drop, dict):
            continue
        # A raw row can contain a related recipe instead of the selected reward.
        reward = drop.get('type')
        if isinstance(reward, str) and reward:
            title = re.sub(r'^\d+X\s+', '', reward, flags=re.I)
            if title.casefold() != item['name_en'].casefold():
                continue
        location = drop.get('location')
        if isinstance(location, str) and _RELIC.match(location):
            if item['category'] == 'Fish':
                continue
            # A compact entry establishes only a lead, not stock, refinement,
            # or a live fissure. Never schedule an opening on that evidence.
            match = re.fullmatch(r'(Lith|Meso|Neo|Axi|Requiem) (\w+) Relic(?: \((\w+)\))?', location)
            grade, origin = None, 'WFCD · энциклопедия'
            chance = drop.get('chance')
            if match:
                location = 'Реликвия ' + relic_name_ru(match[1], match[2])
                grade = STATE_RU.get(match[3])
            if location in ('Реликвия Реквием Этерна', 'Реликвия Реквием Eterna'):
                # WFCD reverse lookups may still list a bogus Intact row at 9.5%.
                table = requiem_contents('Eterna', 'Unrefinable')
                reward = next((r for r in table['rewards'] if r['name_en'] == item['name_en']), None)
                if not reward:
                    continue
                location = 'Реликвия ' + table['name_ru']
                grade, chance, origin = table['state_ru'], reward['chance'], table['source']
            if not grade or type(chance) not in (int, float) or not 0 <= chance <= 100:
                chance = None
            source = dict(kind='relic', location=location, mode='Вскрытие реликвии', mission='',
                          conditions=[grade or 'Улучшение неизвестно', 'Запас и разрыв не подтверждены'],
                          rotation='', chance=chance, detail='', source=origin,
                          expires=None, available=None, hint=True)
        else:
            source = drop_source(drop)
        if source and item['category'] == 'Components' and 'type' not in drop:
            source['detail'] = 'В справочнике указана деталь или её чертёж. Тип награды не уточнён.'
        if source and source not in result:
            result.append(source)
    return result
