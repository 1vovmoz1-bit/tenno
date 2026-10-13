"""Read-only, on-demand official-drop-data mirror lookup for inventory relics.

No guessed rewards, no inventory-derived drop tables. Cache stores public rows only.
Source: WFCD/warframe-drop-data, generated from Digital Extremes' drop table.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

CACHE_DIR = Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'TennoTrade' / 'relic_rewards'
BASE = 'https://drops.warframestat.us/data/relics'
TTL = 7 * 86400
TIERS = {'lith': 'Lith', 'meso': 'Meso', 'neo': 'Neo', 'axi': 'Axi', 'requiem': 'Requiem'}
STATES = ('Intact', 'Exceptional', 'Flawless', 'Radiant')
STATE_BY_SUFFIX = {'bronze': 'Intact', 'silver': 'Exceptional', 'gold': 'Flawless', 'platinum': 'Radiant'}
STATE_RU = {'Intact': 'Нетронутая', 'Exceptional': 'Исключительная', 'Flawless': 'Безупречная', 'Radiant': 'Сияющая'}
RARITY_RU = {'common': 'Обычная', 'uncommon': 'Необычная', 'rare': 'Редкая'}


def identity(name: str, game_ref: str = '') -> dict | None:
    """Use the full relic tier+code, never fuzzy-match another relic."""
    words = re.search(r'\b(Lith|Meso|Neo|Axi|Requiem)\s+([A-Z]\d{1,4})\b', str(name), re.I)
    if words:
        tier = TIERS[words.group(1).casefold()]
        code = words.group(2).upper()
    else:
        ref = str(game_ref).split('/')[-1]
        words = re.match(r'^(Lith|Meso|Neo|Axi|Requiem)([A-Z]\d{1,4})(?:Bronze|Silver|Gold|Platinum)?$', ref, re.I)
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
                       opener=None, now=None) -> dict:
    ident = identity(name, game_ref)
    if ident is None:
        raise ValueError('Не удалось точно определить серию реликвии')
    key = f'{ident["tier"]}_{ident["code"]}'
    path = directory / (key + '.json')
    now = time.time() if now is None else now
    cached = None
    try:
        cached = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(cached, dict):cached = None
    except (OSError, ValueError, UnicodeError):
        pass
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
            if payload.get('tier') and str(payload['tier']).casefold()!=ident['tier'].casefold():
                raise ValueError('Несовпадение серии реликвии')
            if payload.get('relicName') and str(payload['relicName']).casefold()!=ident['code'].casefold():
                raise ValueError('Несовпадение номера реликвии')
            if not isinstance(payload.get('rewards'),(list,dict)):
                raise ValueError('В ответе нет таблицы наград')
            directory.mkdir(parents=True,exist_ok=True)
            tmp = path.with_suffix('.tmp')
            try:
                tmp.write_text(json.dumps(payload,ensure_ascii=False),encoding='utf-8')
                os.replace(tmp,path)
            finally:
                tmp.unlink(missing_ok=True)
            cached = payload
        except (OSError, TimeoutError, ValueError, UnicodeError):
            if cached is None:
                raise ValueError('Таблица наград сейчас недоступна') from None
    result = parse_response(cached,state=ident['state'])
    return {'tier':ident['tier'], 'code':ident['code'], 'name':f'{ident["tier"]} {ident["code"]}',
            **result, 'source':'WFCD · данные выпадения Warframe'}
