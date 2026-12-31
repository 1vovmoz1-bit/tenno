"""Read-only, on-demand official-drop-data mirror lookup for inventory relics.

No guessed rewards, no inventory-derived drop tables. Cache stores public rows only.
Sources: WFCD/warframe-drop-data, WFCD/warframe-items and DE Update 42.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

from item_metadata import _normalized_ref

CACHE_DIR = Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'TennoTrade' / 'relic_rewards'
BASE = 'https://drops.warframestat.us/data/relics'
TTL = 7 * 86400
TIERS = {'lith': 'Lith', 'meso': 'Meso', 'neo': 'Neo', 'axi': 'Axi', 'requiem': 'Requiem'}
STATES = ('Intact', 'Exceptional', 'Flawless', 'Radiant')
STATE_BY_SUFFIX = {'bronze': 'Intact', 'silver': 'Exceptional', 'gold': 'Flawless', 'platinum': 'Radiant'}
STATE_RU = {'Intact': 'Нетронутая', 'Exceptional': 'Исключительная', 'Flawless': 'Безупречная',
            'Radiant': 'Сияющая', 'Unrefinable': 'Не улучшается отголосками Бездны'}
RARITY_RU = {'common': 'Обычная', 'uncommon': 'Необычная', 'rare': 'Редкая'}
_TIER_RU = {'Lith': 'Лит', 'Meso': 'Мезо', 'Neo': 'Нео', 'Axi': 'Акси', 'Requiem': 'Реквием'}

# WFCD/warframe-items data/json/Relics.json and data/i18n/ru.json.
# The generic Immortal projection is not a playable relic. OmniA has no grade suffix.
_IMMORTAL = '/lotus/types/game/projections/t5voidprojectionimmortal'
_LEGACY_CODES = {'a': 'I', 'b': 'II', 'c': 'III', 'd': 'IV'}
_REQUIEM_REFS = {
    _IMMORTAL + letter + suffix: (code, state)
    for letter, code in _LEGACY_CODES.items() for suffix, state in STATE_BY_SUFFIX.items()
}
_REQUIEM_REFS[_IMMORTAL + 'omnia'] = ('Eterna', 'Unrefinable')
_MOD_PATH = '/Lotus/Upgrades/Mods/Immortal/Immortal'
_MODS = {
    'I': (('Lohk', 'Лок', _MOD_PATH + 'OneMod', 'lohk'), ('Xata', 'Ксета', _MOD_PATH + 'TwoMod', 'xata')),
    'II': (('Jahu', 'Джаху', _MOD_PATH + 'ThreeMod', 'jahu'), ('Vome', 'Воум', _MOD_PATH + 'FourMod', 'vome')),
    'III': (('Ris', 'Риз', _MOD_PATH + 'FiveMod', 'ris'), ('Fass', 'Фэз', _MOD_PATH + 'SixMod', 'fass')),
    'IV': (('Netra', 'Нетра', _MOD_PATH + 'SevenMod', 'netra'), ('Khra', 'Кхра', _MOD_PATH + 'EightMod', 'khra')),
}
_ADAPTER = ('Exilus Weapon Adapter Blueprint', 'Чертёж адаптера Эксилус для оружия',
            '/Lotus/Types/Recipes/Components/WeaponUtilityUnlockerBlueprint', None)
_OTHER_DROPS = (
    ('1200X Kuva', '1 200 Кувы', '/Lotus/Types/Items/MiscItems/Kuva', None),
    ('Ayatan Amber Star', 'Звезда Аятан: Янтарь', '/Lotus/Types/Items/FusionTreasures/OroFusexOrnamentB',
     'ayatan_amber_star'),
    ('Riven Sliver', 'Осколок разлома', '/Lotus/Types/Items/MiscItems/RivenFragment', None),
)
# Per-slot percentages from the 16 WFCD rows. Keep original rounding.
_LEGACY_CHANCES = {'Intact': (2, 11, 25.33), 'Exceptional': (4, 13, 23.33),
                   'Flawless': (6, 17, 20), 'Radiant': (10, 20, 16.67)}


def valid_code(tier, code):
    if tier == 'Requiem':
        return code == 'Eterna' or code in _LEGACY_CODES.values()
    return tier in _TIER_RU and isinstance(code, str) and bool(re.fullmatch(r'[A-Z][0-9]{1,4}', code))


def available_states(tier, code):
    if not valid_code(tier, code):
        return ()
    return ('Unrefinable',) if code == 'Eterna' else STATES


def relic_name_ru(tier, code):
    return f'{_TIER_RU[tier]} {"Этерна" if code == "Eterna" else code}'


def requiem_inventory_names(game_ref):
    """Local projection for fresh or cached inventory, without creating a WFM match."""
    ident = _REQUIEM_REFS.get(_normalized_ref(game_ref))
    if ident:
        code, state = ident
        ru = 'Реликвия ' + relic_name_ru('Requiem', code)
        if code == 'Eterna':
            return {'name_ru': ru, 'name_en': 'Requiem Eterna Relic'}
        return {'name_ru': f'{ru} ({STATE_RU[state]})', 'name_en': f'Requiem {code} {state}'}


def requiem_source(code):
    if code == 'Eterna':
        return 'Warframe · обновление 42 · Поглощение Кувы и Поток Кувы'
    return 'WFCD · награды · Warframe, обновление 42 · Палладино'


def _reward(item, chance, rarity):
    name, ru, ref, slug = item
    return {'name': name, 'name_en': name, 'name_ru': ru, 'game_ref': ref, 'market_slug': slug,
            'chance': chance, 'rarity': rarity}


def requiem_contents(code, state):
    """Use one verified table for the inventory and the offline planner."""
    states = available_states('Requiem', code)
    if not states:
        raise ValueError('Неизвестная реликвия Реквием')
    rewards = []
    if state in states:
        if code == 'Eterna':
            # https://www.warframe.com/en/patch-notes/pc/42-0-0 — eight equal
            # chances. Legacy WFCD generators emit 9.5% each (only 76% total).
            rewards = [_reward(mod, 12.5, 'Равный шанс') for pair in _MODS.values() for mod in pair]
        else:
            adapter, mods, other = _LEGACY_CHANCES[state]
            rewards = [_reward(_ADAPTER, adapter, 'Редкая')]
            rewards.extend(_reward(mod, mods, 'Необычная') for mod in _MODS[code])
            rewards.extend(_reward(item, other, 'Необычная') for item in _OTHER_DROPS)
    return {'tier': 'Requiem', 'code': code, 'name': f'Requiem {code}', 'name_en': f'Requiem {code}',
            'name_ru': relic_name_ru('Requiem', code), 'state': state,
            'state_ru': STATE_RU.get(state, 'Степень улучшения неизвестна'),
            'available_states': list(states), 'rewards': rewards, 'source': requiem_source(code)}


def requiem_market_entry(row, by_slug):
    """Only WFCD's exact WFM link may price these drops. Never OCR-match short names."""
    slug = row.get('market_slug')
    entry = by_slug.get(slug) if slug else None
    if not isinstance(entry, dict) or entry.get('slug') != slug:
        return None
    ref = entry.get('gameRef')
    if ref and (not isinstance(ref, str) or _normalized_ref(ref) != _normalized_ref(row['game_ref'])):
        return None
    return entry


def identity(name: str, game_ref: str = '') -> dict | None:
    """Use the full relic tier+code, never fuzzy-match another relic."""
    path = _normalized_ref(str(game_ref))
    if path.startswith(_IMMORTAL):
        found = _REQUIEM_REFS.get(path)
        return {'tier': 'Requiem', 'code': found[0], 'state': found[1]} if found else None
    requiem = re.search(r'\b(?:Requiem|Реквием)\s+(I{1,3}|IV|Eterna|Этерна)\b', str(name), re.I)
    words = re.search(r'\b(Lith|Meso|Neo|Axi)\s+([A-Z]\d{1,4})\b', str(name), re.I)
    # A translated name may lag an inventory sync. Only a missing game ref permits
    # a name-only Requiem match; no other item can inherit its local drop table.
    if requiem and not path:
        tier, code = 'Requiem', requiem[1].upper()
        if code in ('ETERNA', 'ЭТЕРНА'):
            return {'tier': tier, 'code': 'Eterna', 'state': 'Unrefinable'}
    elif words:
        tier = TIERS[words.group(1).casefold()]
        code = words.group(2).upper()
    else:
        ref = str(game_ref).split('/')[-1]
        words = re.match(r'^(Lith|Meso|Neo|Axi)([A-Z]\d{1,4})(?:Bronze|Silver|Gold|Platinum)?$', ref, re.I)
        if not words:
            return None
        tier, code = TIERS[words.group(1).casefold()], words.group(2).upper()
    grade = None
    ref = str(game_ref).split('/')[-1].casefold()
    for suffix, state in STATE_BY_SUFFIX.items():
        if ref.endswith(suffix):
            grade = state
            break
    if grade is None:
        for state in STATES:
            if re.search(r'\b' + state + r'\b', str(name), re.I):
                grade = state
                break
    if grade is None:
        for localized, state in [('нетронут', 'Intact'), ('исключительн', 'Exceptional'),
                                 ('безупречн', 'Flawless'), ('сияющ', 'Radiant')]:
            if localized in str(name).casefold():
                grade = state
                break
    return {'tier':tier, 'code':code, 'state':grade}


def _clean_rewards(value):
    if not isinstance(value, list):
        return []
    result = []
    for row in value[:18]:
        if not isinstance(row, dict):
            continue
        label = row.get('itemName')
        if not isinstance(label, str) or not 0 < len(label.strip()) <= 180:
            continue
        chance = row.get('chance')
        chance = round(float(chance), 2) if type(chance) in (float, int) and 0 <= chance <= 100 else None
        rarity = str(row.get('rarity') or '').casefold()
        result.append({'name':label.strip(), 'chance':chance,
                       'rarity':RARITY_RU.get(rarity,'Неизвестная')})
    return result


def matches_table_identity(data, tier: str, code: str) -> bool:
    # Live WFCD files use "name" (e.g. {"tier": "Lith", "name": "Z1"}).
    # Historic cache rows may omit these fields or use "relicName". Reject
    # every explicit mismatch, including a conflict between the two schemas.
    return isinstance(data, dict) and all(
        key not in data or (isinstance(data[key], str) and data[key].casefold() == value.casefold())
        for key, value in (("tier", tier), ("name", code), ("relicName", code))
    )


def parse_response(data: dict, *, state: str | None) -> dict:
    if not isinstance(data, dict):
        raise ValueError('Некорректные данные наград')
    payload = data.get('rewards')
    if isinstance(payload, dict):
        states = {key: _clean_rewards(payload.get(key)) for key in STATES if isinstance(payload.get(key), list)}
    elif isinstance(payload, list):
        detected = data.get('state')
        states = {str(detected): _clean_rewards(payload)} if detected in STATES else {}
    else:
        states = {}
    if state is not None:
        selected = states.get(state, [])
        if not selected:
            # Never show rewards for another refinement as if matching.
            return {'state':state, 'state_ru':STATE_RU.get(state, state), 'rewards':[], 'available_states':list(states)}
    else:
        selected = []
    return {'state':state, 'state_ru':STATE_RU.get(state, 'Степень улучшения неизвестна'),
            'rewards':selected, 'available_states':list(states)}


def get_relic_contents(name: str, game_ref: str = '', *, directory: Path = CACHE_DIR,
                       opener=None, now=None, on_change=None) -> dict:
    ident = identity(name, game_ref)
    if ident is None:
        raise ValueError('Не удалось точно определить серию реликвии')
    if ident['tier'] == 'Requiem':
        return requiem_contents(ident['code'], ident['state'])
    key = f'{ident["tier"]}_{ident["code"]}'
    path = directory / (key + '.json')
    now = time.time() if now is None else now
    cached = None
    try:
        cached = json.loads(path.read_text(encoding='utf-8'))
        if not matches_table_identity(cached, ident['tier'], ident['code']):
            cached = None
    except (OSError, ValueError, UnicodeError):
        pass
    changed = False
    if cached is None or not path.is_file() or (now-path.stat().st_mtime) >= TTL:
        url = f'{BASE}/{quote(ident["tier"])}/{quote(ident["code"])}.json'
        try:
            req = Request(url, headers={'User-Agent':'TENNO-TRADE/0.6', 'Accept':'application/json'})
            with (opener or urlopen)(req, timeout=9) as response:
                raw = response.read(1_000_001)
            if len(raw)>1_000_000:raise ValueError('Ответ таблицы наград слишком большой')
            payload = json.loads(raw)
            if not isinstance(payload,dict):raise ValueError('Неверный формат таблицы')
            # Guard against CDN mixes: don't accept another relic's rewards.
            if not matches_table_identity(payload, ident['tier'], ident['code']):
                raise ValueError('Несовпадение серии или номера реликвии')
            if not isinstance(payload.get('rewards'),(list,dict)):
                raise ValueError('В ответе нет таблицы наград')
            directory.mkdir(parents=True,exist_ok=True)
            tmp = path.with_suffix('.tmp')
            try:
                tmp.write_text(json.dumps(payload,ensure_ascii=False),encoding='utf-8')
                os.replace(tmp,path)
            finally:
                tmp.unlink(missing_ok=True)
            changed = payload != cached
            cached = payload
        except (OSError, TimeoutError, ValueError, UnicodeError):
            if cached is None:
                raise ValueError('Таблица наград сейчас недоступна') from None
    if changed and on_change is not None:
        on_change()
    result = parse_response(cached,state=ident['state'])
    return {'tier':ident['tier'], 'code':ident['code'], 'name':f'{ident["tier"]} {ident["code"]}',
            **result, 'source':'WFCD · данные выпадения Warframe'}
