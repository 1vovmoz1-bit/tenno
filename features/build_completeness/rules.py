"""Build constraints derived from WFCD, never from renderer labels or WFM listings."""
import json
from pathlib import Path
import re

from item_metadata import _normalized_ref

POLARITIES = {'madurai', 'vazarin', 'naramon', 'zenurik', 'unairu', 'penjaga', 'umbra'}
SPECIAL = {'aura', 'stance'}
PRODUCTS = {'Pets': ('KubrowPets', {'Pets'}), 'Sentinels': ('Sentinels', {'Sentinel'}),
            'Warframes': ('Suits', {'Warframe'}), 'Melee': ('Melee', {'Melee'}),
            'Primary': ('LongGuns', {'Rifle', 'Shotgun', 'Sniper', 'Bow', 'Launcher'}),
            'Secondary': ('Pistols', {'Pistol', 'Dual Pistols', 'Throwing'})}
# Only IDs in the independent export can supply build rules. No name-based
# inference of level caps, stance or trigger restrictions.
_INDEX = json.loads(Path(__file__).with_name('compatibility.json').read_text(encoding='utf-8'))
_GROUP = {'COMPANION': 'Companions', 'AURA': 'Warframes', 'WARFRAME': 'Warframes', 'PRIMARY': 'Primary',
          'SECONDARY': 'Secondary', 'MELEE': 'Melee', 'STANCE': 'Melee'}
# PvP asset paths include some official PvE conversions (notably Update 27.4).
PVE_CONVERSIONS = {
    'rumbled', 'power of three', 'deceptive bond', 'singularity', 'recharge barrier', 'purging slash',
    'ambush optics', 'brain storm', 'directed convergence', 'focused acceleration', 'shrapnel rounds',
    'skull shots', 'double tap', "mesa's waltz", 'prism guard', 'eject magazine', 'tactical reload',
    'lock and load', 'hysterical fixation',
}
FAMILIES = {
    'loyal retriever': 'retriever', 'prosperous retriever': 'retriever', 'resourceful retriever': 'retriever',
    'link vitality': 'enhanced vitality', 'link fiber': 'metal fiber', 'link redirection': 'calculated redirection',
    'split flights': 'split chamber', 'galvanized reflex': 'reflex coil',
    'umbral fiber': 'steel fiber', 'precision intensify': 'intensify',
    'sacrificial pressure': 'pressure point', 'sacrificial steel': 'true steel',
    'galvanized chamber': 'split chamber', 'galvanized diffusion': 'barrel diffusion',
    'galvanized hell': "hell's chamber", 'galvanized aptitude': 'rifle aptitude',
    'galvanized savvy': 'shotgun savvy', 'galvanized shot': 'sure shot',
    'galvanized scope': 'argon scope', 'galvanized crosshairs': 'hydraulic crosshairs',
    'galvanized acceleration': 'fatal acceleration', 'galvanized steel': 'true steel',
    'galvanized elementalist': 'melee elementalist', 'berserker fury': 'fury',
    'critical delay': 'point strike', 'creeping bullseye': 'pistol gambit',
    'critical deceleration': 'blunderbuss', 'amalgam argonak metal auger': 'metal auger',
    'amalgam ripkas true steel': 'true steel', 'amalgam furax body count': 'body count',
    'amalgam javlok magazine warp': 'magazine warp', 'amalgam daikyu target acquired': 'target acquired',
}


def equipment_rules(row):
    category, kind = row.get('category'), row.get('type')
    product, kinds = PRODUCTS.get(category, (None, ()))
    record = _INDEX['equipment'].get(_normalized_ref(row.get('uniqueName') or ''))
    if (not record or record[0] != product or kind not in kinds or row.get('productCategory') != product or not row.get('name')
            or category == 'Secondary' and row.get('slot') != 0):
        return {}
    name = row['name'].casefold()
    base = re.sub(r' (prime|umbra|wraith|vandal)$', '', name)
    accepts = {name, base, re.sub(r'^(kuva |tenet |coda |prisma |mk1-)', '', base)}
    tags = record[2]
    sockets = ['exilus']
    if category in ('Pets', 'Sentinels'):
        accepts.add('companion')
        sockets = ['normal', 'normal']
        if category == 'Sentinels':
            accepts.update(('robotic', 'sentinel'))
        else:
            accepts.add('beast')
            species = 'helminth' if name == 'helminth charger' else name.split()[-1]
            if species in ('kavat', 'kubrow', 'predasite', 'vulpaphyla', 'helminth'):
                accepts.add(species)
                tags = [*tags, species.upper() + '_MOD']
        category = 'Companions'
    elif category == 'Warframes':
        accepts.update(('warframe', 'aura'))
        sockets.insert(0, 'aura')
        # Jade's passive The Anointed, Update 36.
        if _normalized_ref(row['uniqueName']) == '/lotus/powersuits/choir/choir':
            sockets.insert(0, 'aura')
    elif category == 'Primary':
        accepts.update(('primary', kind.casefold()))
        if kind != 'Shotgun':
            accepts.add('rifle')
        if kind == 'Rifle':
            accepts.add('assault rifle')
    elif category == 'Secondary':
        accepts.add('pistol')
        if kind == 'Throwing':
            accepts.add('thrown')
        if name == 'grimoire':
            accepts.add('tome')
    else:
        accepts.add('melee')
        sockets.insert(0, 'stance')
        if 'DAGGERS_STANCE' in tags:
            accepts.add('daggers')
        if 'GLAIVES_STANCE' in tags:
            accepts.add('thrown melee')
    return dict(accepts=sorted(accepts), sockets=sockets, tags=tags, group=category, max_capacity=2*record[1])


def mod_rules(row):
    kind, compat = row.get('type'), row.get('compatName')
    if kind not in ('Companion Mod', 'Warframe Mod', 'Primary Mod', 'Secondary Mod', 'Shotgun Mod', 'Melee Mod', 'Stance Mod'):
        return {}
    if not compat or not row.get('name') or row.get('excludeFromCodex') or compat in ('Parazon', 'Unique'):
        return {}
    ref = _normalized_ref(row.get('uniqueName') or '')
    record = _INDEX['mods'].get(ref)
    if not record:
        return {}
    group, requires, excludes = record
    fits = compat.casefold().removesuffix(' (no aoe)')
    if (group == 'COMPANION') != (kind == 'Companion Mod'):
        return {}
    if group == 'STANCE' and not requires:
        return {}
    if group in ('STANCE', 'MELEE') and any(t.endswith('_STANCE') for t in requires):
        fits = 'melee'
    if 'SNIPER_AMMO' in requires:
        fits = 'primary'
    name = row['name'].casefold()
    if 'pvp' in ref and name not in PVE_CONVERSIONS:
        return {}
    family = FAMILIES.get(name, re.sub(r'^(primed|archon|umbral|amalgam) ', '', name))
    if fits == 'tome':
        # Whispers in the Walls allows one Canticle and one Invocation.
        family = name.split()[-1]
        if family not in ('canticle', 'invocation'):
            return {}
    if group == 'WARFRAME' and re.search(r'augment(two|three)?card$', ref):
        family = re.sub(r'augment(two|three)?card$', 'augment', ref.replace('pvpaugment', 'augment'))
    socket = ('aura' if group == 'AURA' else 'stance' if group == 'STANCE' else
              'utility' if row.get('isUtility') or row.get('isExilus') else 'normal')
    return dict(fits=fits, family=family, socket=socket, group=_GROUP[group],
                requires=requires, excludes=excludes)


def compatible(item, mod, socket):
    if (not mod.get('fits') or not mod.get('family') or not item.get('group')
            or mod.get('group') != item['group'] or mod['fits'] not in item.get('accepts', ())
            or not isinstance(item.get('tags'), list) or not isinstance(mod.get('requires'), list)
            or not isinstance(mod.get('excludes'), list)):
        return False
    if mod['requires'] and not set(mod['requires']).intersection(item['tags']):
        return False
    if set(mod['excludes']).intersection(item['tags']):
        return False
    return mod['socket'] == socket or mod['socket'] == 'utility' and socket in ('normal', 'exilus')


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _shape(row, fields):
    return isinstance(row, dict) and set(row) == set(fields.split())


def validate(build, items):
    """Validate the complete JSON value against a fresh trusted projection."""
    catalog = {_normalized_ref(x['id']): x for x in items}

    def lookup(ref, kind):
        _require(isinstance(ref, str) and re.fullmatch(r'/Lotus/[^\s\x00-\x1f]{1,592}', ref),
                 'Недопустимый идентификатор предмета.')
        item = catalog.get(_normalized_ref(ref))
        _require(item and item['kind'] == kind, 'Неизвестный предмет или перепутаны мод и снаряжение.')
        return item

    _require(_shape(build, 'name equipment') and isinstance(build['name'], str)
             and build['name'].strip() and len(build['name']) <= 80 and not re.search(r'[\x00-\x1f]', build['name'])
             and isinstance(build['equipment'], list) and 1 <= len(build['equipment']) <= 16,
             'Проверь название и состав билда.')
    seen = set()
    for gear in build['equipment']:
        _require(_shape(gear, 'id capacity slots'), 'Проверь поля снаряжения.')
        item = lookup(gear['id'], 'equipment')
        _require(item.get('accepts') and item['id'] not in seen, 'Повтор или неподдерживаемый тип снаряжения.')
        seen.add(item['id'])
        capacity = gear['capacity']
        _require(type(capacity) is int and 0 <= capacity <= item['max_capacity'], 'Проверь исходную ёмкость.')
        sockets = ['normal'] * 8 + item['sockets']
        _require(isinstance(gear['slots'], list) and len(gear['slots']) <= len(sockets), 'Лишние слоты.')
        used, bonus, families = 0, 0, set()
        for slot, socket in zip(gear['slots'], sockets):
            _require(_shape(slot, 'id rank polarity') and type(slot['rank']) is int, 'Проверь поля слота.')
            rank, polarity = slot['rank'], slot['polarity']
            _require(polarity is None or isinstance(polarity, str) and polarity in POLARITIES | {'none', 'universal'},
                     'Проверь полярность слота.')
            if slot['id'] == '':
                _require(rank == 0, 'У пустого слота не может быть ранга.')
                continue
            mod = lookup(slot['id'], 'mod')
            _require(compatible(item, mod, socket), 'Мод несовместим с предметом или слотом.')
            _require(mod['family'] not in families, 'Повторяющиеся или конфликтующие моды.')
            families.add(mod['family'])
            _require(type(mod['max_rank']) is int and 0 <= rank <= mod['max_rank'] <= 15, 'Проверь ранг мода.')
            p, base = mod['polarity'], mod['base_drain']
            _require(polarity and (p in POLARITIES or socket == p == 'aura') and type(base) is int
                     and (base < 0) == (socket in SPECIAL), 'Неизвестна полярность или стоимость мода.')
            match = p in (polarity, 'aura') or polarity == 'universal' and p != 'umbra'
            n = abs(base) + rank
            if socket in SPECIAL:
                bonus += 2*n if match else n if polarity == 'none' else (4*n+2)//5
            else:
                used += (n+1)//2 if match else n if polarity == 'none' else (5*n+2)//4
        _require(used <= capacity + bonus, 'Превышена ёмкость снаряжения.')
    return {'valid': True}
