"""Read-only public Warframe worldstate for the events dashboard.

No WFM account, login token or Steam session is required.  Event expiry is
server-provided UTC; clock updates are local.  Notifications are deliberately
armed only after a successful first snapshot, never on an offline/stale cache.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import threading
import ssl
import socket
import time
import urllib.request
import urllib.error
from concurrent.futures import ThreadPoolExecutor, as_completed
from worldstate_diagnostics import log_world
from diagnostics import log_folder

WORLDSTATE_URL = 'https://api.warframestat.us/pc'
# Official Digital Extremes worldstate, independent of the WFCD parser.
# These return a DIFFERENT, raw schema; never treat them as /pc JSON.
OFFICIAL_WORLDSTATE_URLS = (
    'https://api.warframe.com/cdn/worldState.php',
    'https://content.warframe.com/dynamic/worldState.php',
)
OFFICIAL_MAX_RESPONSE_BYTES = 12_000_000

REFRESH_SECONDS = 60
# WFCD documents independent field endpoints. When the full worldstate returns
# HTTP 404, a working cycle endpoint can still provide useful verified data.
WORLDSTATE_FIELDS = ('earthCycle', 'cetusCycle', 'vallisCycle', 'cambionCycle',
                     'fissures', 'voidTrader', 'vaultTrader')
CYCLE_FIELDS = ('earthCycle', 'cetusCycle', 'vallisCycle', 'cambionCycle')


class WorldstateUnavailable(RuntimeError):
    """The public worldstate service cannot supply a verified snapshot."""



@dataclass(frozen=True)
class Event:
    key: str
    name: str
    state: str
    expiry: float | None
    identity: str
    kind: str = 'cycle'
    subtitle: str = ''
    # Explicit fissure fields: the Electron table must not parse `subtitle`.
    tier: str = ''
    mission: str = ''
    node: str = ''
    # Exact WFCD isHard / official Hard flag; None means API did not say.
    is_hard: bool | None = None


def utc_timestamp(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value / 1000 if value > 10**11 else value)
    if isinstance(value, dict) and '$date' in value:
        return utc_timestamp(value['$date'])
    if isinstance(value, dict) and '$numberLong' in value:
        return utc_timestamp(value['$numberLong'])
    if isinstance(value, str) and value.isdigit() and len(value) >= 10:
        return utc_timestamp(int(value))
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed=datetime.fromisoformat(value.strip().replace('Z','+00:00'))
        if parsed.tzinfo is None:
            parsed=parsed.replace(tzinfo=timezone.utc)
        return parsed.timestamp()
    except ValueError:
        return None


def remaining(expiry, now=None):
    if expiry is None:
        return 'нет данных'
    seconds = max(0, int(expiry - (time.time() if now is None else now)))
    if seconds <= 0:
        return 'время истекло · ожидание сервера'
    days, seconds = divmod(seconds, 86400)
    hours, seconds = divmod(seconds, 3600)
    minutes, seconds = divmod(seconds, 60)
    if days:
        return f'{days} д {hours} ч {minutes} мин'
    if hours:
        return f'{hours} ч {minutes} мин'
    if minutes:
        return f'{minutes} мин {seconds:02d} с'
    return f'{seconds} с'


MISSION_RU = {
    'extermination': 'Зачистка', 'exterminate': 'Зачистка',
    'capture': 'Захват', 'rescue': 'Спасение', 'survival': 'Выживание',
    'defense': 'Оборона', 'mobile defense': 'Мобильная оборона',
    'interception': 'Перехват', 'excavation': 'Раскопки',
    'sabotage': 'Диверсия', 'spy': 'Шпионаж', 'assassination': 'Убийство',
    'disruption': 'Сбой', 'hijack': 'Угон', 'defection': 'Дезертирство',
    'void armageddon': 'Армагеддон Бездны', 'void cascade': 'Каскад Бездны',
    'void flood': 'Поток Бездны', 'alchemy': 'Алхимия',
    'mirror defense': 'Зеркальная оборона', 'ascension': 'Восхождение',
    'assault': 'Штурм', 'hive': 'Улей', 'skirmish': 'Стычка', 'volatile': 'Налёт',
    'convoy_defense': 'Конвой', 'convoy defense': 'Конвой', 'convoy': 'Конвой',
}
TIER_RU = {'lith': 'Лит', 'meso': 'Мезо', 'neo': 'Нео', 'axi': 'Акси', 'requiem': 'Реквием', 'omnia': 'Омния'}
PLANET_RU = {'Earth':'Земля','Venus':'Венера','Mercury':'Меркурий','Mars':'Марс','Phobos':'Фобос',
             'Ceres':'Церера','Jupiter':'Юпитер','Europa':'Европа','Saturn':'Сатурн',
             'Uranus':'Уран','Neptune':'Нептун','Pluto':'Плутон','Sedna':'Седна',
             'Eris':'Эрида','Lua':'Луа','Void':'Бездна','Deimos':'Деймос','Zariman':'Зариман',
             'Fornax':'Форнакс', 'Perita':'Перита', 'Veil':'Вуаль'}


# WFCD uses `SolNode###` and `MT_*` internally. They are NOT display names.
# The compact built-in map covers the nodes observed in the app and our tests;
# the complete Russian catalogue is cached on demand for newly appearing nodes.
# Source: https://github.com/WFCD/warframe-worldstate-data (MIT).
_NODE_OVERRIDES = {
    'SolNode3': 'Cordelia (Уран)',
    'SolNode36': 'Martialis (Марс)',
    'SolNode42': 'Helene (Сатурн)',
    'SolNode50': 'Numa (Сатурн)',
    'SolNode57': 'Sao (Нептун)',
    'SolNode81': 'Palus (Плутон)',
    'SolNode230': 'Everview Arc (Зариман)',
    'SolNode231': 'Halako Perimeter (Зариман)',
    'SolNode232': 'Tuvul Commons (Зариман)',
    'SolNode233': 'Oro Works (Зариман)',
    'SolNode235': 'The Greenway (Зариман)',
    'SolNode400': 'Teshub (Бездна)',
    'SolNode401': 'Hepit (Бездна)',
    'SolNode717': 'Persto (Деймос)',
    'SolNode718': 'Cambire (Деймос)',
    'SolNode719': 'Munio (Деймос)',
    'SolNode720': 'Testudo (Деймос)',
    'SolNode721': 'Armatus (Деймос)',
    'SolNode741': 'Koro (Крепость Кувы)',
    'SolNode742': 'Nabuk (Крепость Кувы)',
    'SolNode743': 'Rotuma (Крепость Кувы)',
    'SolNode744': 'Taveuni (Крепость Кувы)',
    'SolNode745': 'Tamu (Крепость Кувы)',
    'SolNode746': 'Dakata (Крепость Кувы)',
    'SolNode747': 'Pago (Крепость Кувы)',
    'SolNode748': 'Garus (Крепость Кувы)',
}
# DE PublicExport/ExportRegions_ru, 2026-12-30. WFCD's Russian catalog
# currently omits Tau, but let a later localized catalog take precedence.
_TAU_NODES = {
    'TauNode102': 'Убийство (Форнакс)', 'TauNode104': 'Каскад Бездны (Форнакс)',
    'TauNode112': 'Погром (Форнакс)', 'TauNode120': 'Рэкет (Форнакс)',
    'TauNode122': 'Шпионаж (Форнакс)', 'TauNode124': 'Выживание (Форнакс)',
    'TauNode151': 'Olivine (Перита)', 'TauNode152': 'Ooid (Перита)',
    'TauNode153': 'Garnet (Перита)', 'TauNode154': 'Silica (Перита)',
    'TauNode155': 'Coral (Перита)', 'TauNode156': 'Basalt (Перита)',
}
_NODE_ID = re.compile(r'(?:(?:Sol|Tau|Settlement|CrewBattle)Node\d{1,5}|[A-Za-z]{3,20}HUB)')
_NODE_CATALOG_URL = ('https://raw.githubusercontent.com/WFCD/'
                     'warframe-worldstate-data/master/data/ru/solNodes.json')
_NODE_CACHE_MAX_BYTES = 280_000
_NODE_CATALOG = None
_NODE_CATALOG_LOCK = threading.Lock()
_NODE_NEXT_DOWNLOAD = 0.0


def _node_cache_path():
    return log_folder().parent / 'cache' / 'sol_nodes_ru.json'


def _validated_node_catalog(obj, *, field='value'):
    """Keep only exact node IDs and display names, never arbitrary JSON/HTML."""
    if not isinstance(obj, dict):
        return {}
    result = {}
    for node, data in obj.items():
        if not isinstance(node, str) or not _NODE_ID.fullmatch(node):
            continue
        # Older releases cached a flat ID -> name map.
        value = data.get(field) if isinstance(data, dict) else data if field == 'value' else None
        if not isinstance(value, str) or not (2 <= len(value) <= 130):
            continue
        if value == node or '\n' in value or '\r' in value:
            continue
        result[node] = value
    return result


def _catalog_records(obj):
    names = _validated_node_catalog(obj)
    missions = _validated_node_catalog(obj, field='type')
    return {node: {'value': name, 'type': missions.get(node)} for node, name in names.items()}


def _catalog_nodes():
    """Download at most once per six hours on failure, cache across restarts.

    Never block each fissure or refresh; once a valid map exists it is used
    offline. Fetching is required only if an ID isn't in our bundled examples.
    """
    global _NODE_CATALOG, _NODE_NEXT_DOWNLOAD
    if _NODE_CATALOG is not None and time.time() < _NODE_NEXT_DOWNLOAD:
        return _NODE_CATALOG
    with _NODE_CATALOG_LOCK:
        now = time.time()
        if _NODE_CATALOG is not None and now < _NODE_NEXT_DOWNLOAD:
            return _NODE_CATALOG
        path = _node_cache_path()
        if _NODE_CATALOG is None:
            try:
                if path.stat().st_size <= _NODE_CACHE_MAX_BYTES:
                    _NODE_CATALOG = _catalog_records(json.loads(path.read_text('utf-8')))
            except (OSError, UnicodeError, ValueError, TypeError):
                pass
        if _NODE_CATALOG is None:
            _NODE_CATALOG = {}
        try:
            current = path.stat().st_mtime
        except OSError:
            current = 0
        if any(node.startswith('CrewBattleNode') for node in _NODE_CATALOG) and now-current < 7*86400:
            _NODE_NEXT_DOWNLOAD = now + 24*3600
            return _NODE_CATALOG
        # No cookies, auth or WFM endpoint. A small, strictly capped public
        # static dictionary. Network failure never breaks live worldstate.
        _NODE_NEXT_DOWNLOAD = now + 6*3600
        try:
            req = urllib.request.Request(_NODE_CATALOG_URL, headers={
                'User-Agent': 'TENNO-TRADE-events/1.3', 'Accept': 'application/json'
            })
            with urllib.request.urlopen(req, timeout=2) as res:
                raw = res.read(_NODE_CACHE_MAX_BYTES+1)
            if len(raw) > _NODE_CACHE_MAX_BYTES:
                raise ValueError('oversized catalog')
            parsed = _catalog_records(json.loads(raw.decode('utf-8-sig')))
            if len(parsed) < 100:
                raise ValueError('incomplete node catalog')
            _NODE_CATALOG = parsed
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                temp = path.with_suffix('.tmp')
                temp.write_text(json.dumps(parsed, ensure_ascii=False), encoding='utf-8')
                temp.replace(path)
            except OSError:
                pass
            _NODE_NEXT_DOWNLOAD = now + 7*86400
            log_world('node_catalog', source='wfcd_public', result='ready', count=len(parsed))
        except (OSError, ValueError, UnicodeError, json.JSONDecodeError):
            log_world('node_catalog', source='wfcd_public', result='unavailable')
        return _NODE_CATALOG


def _word(text, dictionary):
    return dictionary.get(str(text).strip().lower(), str(text).strip())


def _node(text):
    raw = str(text or '').strip()
    if not raw:
        return 'Неизвестная локация'
    if _NODE_ID.fullmatch(raw):
        known = _NODE_OVERRIDES.get(raw) or _catalog_nodes().get(raw) or _TAU_NODES.get(raw)
        if isinstance(known, dict):
            known = known.get('value')
        if not known:
            log_world('unmapped_node', field=raw, result='catalog_miss')
            return 'Локация не определена'
        raw = known
    if raw in PLANET_RU:
        return PLANET_RU[raw]
    for en, ru in {**PLANET_RU, 'Kuva Fortress': 'Крепость Кувы',
                   'Duviri': 'Дувири', 'Sanctum Anatomica': 'Святилище Анатомики'}.items():
        raw = raw.replace('('+en+')', '('+ru+')').replace(', '+en, ', '+ru)
    return raw


def _mission_name(value):
    raw = str(value or '').strip()
    if raw in _RAW_MISSIONS:
        return _RAW_MISSIONS[raw]
    if raw.startswith('MT_'):
        return 'Неизвестная миссия'
    return _word(raw or '—', MISSION_RU)


def normalize(payload, *, now=None):
    """Produce stable Russian events from WFCD worldstate; missing fields stay unknown."""
    if not isinstance(payload, dict):
        raise ValueError('Некорректный формат worldstate')
    cycles=[]
    config=[
        ('earth','earthCycle','Земля','isDay',('День','Ночь')),
        ('cetus','cetusCycle','Цетус','isDay',('День','Ночь')),
        ('vallis','vallisCycle','Долина Сфер','isWarm',('Тепло','Холод')),
        ('cambion','cambionCycle','Камбионский дрейф','active',('Фэсс','Вом')),
    ]
    for key,api_key,name,indicator,states in config:
        data=payload.get(api_key)
        if not isinstance(data, dict):
            continue
        active=data.get(indicator)
        if key == 'cambion':
            # WFCD currently provides the actual Fass/Vome phase in `state`.
            # `active` is not reliable as a phase: some clients/API versions
            # expose it as a boolean.  Never guess the phase from a boolean.
            phases={'fass':'Фэсс','vome':'Вом'}
            state='Нет данных'
            for field in ('state','active'):
                raw=data.get(field)
                if isinstance(raw,str) and raw.strip().lower() in phases:
                    state=phases[raw.strip().lower()]
                    break
        elif isinstance(active,bool):
            state=states[0] if active else states[1]
        elif key == 'vallis' and str(data.get('state','')).strip().lower() in ('warm','cold'):
            state={'warm':'Тепло','cold':'Холод'}[data['state'].strip().lower()]
        elif key in ('earth','cetus') and str(data.get('state','')).strip().lower() in ('day','night'):
            state={'day':'День','night':'Ночь'}[data['state'].strip().lower()]
        else:
            state='Нет данных'
        expiry=utc_timestamp(data.get('expiry'))
        cycles.append(Event(key,name,state,expiry,f'{key}:{state}:{expiry}',
                            subtitle='Расчёт по игровому расписанию' if data.get('_derived') else ''))
    # The Cambion Drift is synchronized to the Cetus day/night cycle:
    # Fass during Cetus day, Vome during Cetus night. A broken/partial
    # cambionCycle response must not hide a *verified* synced Cetus phase.
    # Only reuse the Cetus deadline when Cambion has no deadline or both
    # server deadlines agree closely; never overwrite a known Cambion phase.
    cetus=next((event for event in cycles if event.key=='cetus'), None)
    cambion_index=next((idx for idx,event in enumerate(cycles) if event.key=='cambion'), None)
    if cetus and cetus.state in ('День','Ночь') and cetus.expiry is not None:
        derived_phase='Фэсс' if cetus.state=='День' else 'Вом'
        cambion=cycles[cambion_index] if cambion_index is not None else None
        if cambion is None or (cambion.state=='Нет данных' and
                (cambion.expiry is None or abs(cambion.expiry-cetus.expiry)<=60)):
            expiry=cambion.expiry if cambion and cambion.expiry is not None else cetus.expiry
            synced=Event('cambion','Камбионский дрейф',derived_phase,expiry,
                         f'cambion:sync:{derived_phase}:{expiry}',
                         subtitle='Фаза по синхронному циклу Цетуса')
            if cambion_index is None:
                cycles.append(synced)
            else:
                cycles[cambion_index]=synced
    trader=payload.get('voidTrader')
    if isinstance(trader,dict):
        active=trader.get('active') is True
        state='Баро прибыл' if active else 'До прибытия Баро'
        expiry=utc_timestamp(trader.get('expiry') if active else trader.get('activation'))
        cycles.append(Event('baro','Баро Ки’Тир',state,expiry,f'baro:{active}:{expiry}',kind='trader',subtitle=_node(trader.get('location',''))))
    vault=payload.get('vaultTrader')
    if isinstance(vault,dict):
        expiry=utc_timestamp(vault.get('expiry') or vault.get('endTime'))
        name='Прайм-возрождение'
        info=str(vault.get('character') or vault.get('name') or 'Доступно на Варзии')
        cycles.append(Event('resurgence',name,info,expiry,f'resurgence:{info}:{expiry}',kind='trader'))
    fissures=[]
    for raw in (payload.get('fissures') if isinstance(payload.get('fissures'),list) else []):
        if not isinstance(raw,dict) or raw.get('expired') is True:
            continue
        expiry=utc_timestamp(raw.get('expiry'))
        if now is not None:
            activation=utc_timestamp(raw.get('activation'))
            if expiry is None or expiry<=now or (activation is not None and activation>now):
                continue
        node=_node(raw.get('node'))
        tier=_word(raw.get('tier') or '—', TIER_RU)
        mission=_mission_name(raw.get('missionType'))
        if raw.get('isStorm') is True:
            if mission=='—' and str(raw.get('node')).startswith('CrewBattleNode'):
                data=_catalog_nodes().get(raw['node']) or {}
                mission=data.get('type') or 'Неизвестная миссия'
            mission='Буря Бездны · '+mission
        subtitle=f'{mission} · {node}'
        is_hard=raw.get('isHard') if type(raw.get('isHard')) is bool else None
        if is_hard is True:
            subtitle='Стальной путь · '+subtitle
        ident=str(raw.get('id') or f'{node}|{tier}|{expiry}')
        fissures.append(Event('fissure',tier,mission,expiry,ident,kind='fissure',subtitle=subtitle,
                              tier=tier,mission=mission,node=node,is_hard=is_hard))
    # Most-used relic types always appear first, regardless of expiry.
    # Expiry still determines the order within each tier.
    priority={'Реквием':0,'Омния':1,'Лит':2,'Мезо':3,'Нео':4,'Акси':5}
    fissures.sort(key=lambda item: (priority.get(item.tier,6),
                                    item.expiry is None,item.expiry or 0,
                                    item.mission,item.node,item.identity))
    return cycles, fissures


def _read_world_json(url, opening, timeout):
    # The only permitted endpoints are the fixed, public WFCD field URLs.
    endpoint='root' if url==WORLDSTATE_URL else url.rsplit('/',1)[-1]
    if endpoint not in (*WORLDSTATE_FIELDS, 'root'):
        raise ValueError('Недопустимый адрес worldstate')
    started=time.monotonic()
    req=urllib.request.Request(url, headers={
        'User-Agent':'TENNO-TRADE-events/1.1', 'Accept':'application/json',
        'Accept-Language':'en', 'Cache-Control':'no-cache', 'Pragma':'no-cache',
    })
    try:
        with opening(req, timeout=timeout) as response:
            status=getattr(response,'status',None) or getattr(response,'code',None) or 200
            raw=response.read(2_000_001)
        if len(raw)>2_000_000:
            raise ValueError('Слишком большой ответ worldstate')
        data=json.loads(raw.decode('utf-8-sig'))
        log_world('http_response', endpoint=endpoint, http_status=status,
                  elapsed_ms=round((time.monotonic()-started)*1000),
                  body_bytes=len(raw), result='ok')
        return data
    except Exception as error:
        # Deliberately omit exception messages and response bodies: even a proxy
        # or an upstream error can contain authentication material.
        log_world('http_error', endpoint=endpoint,
                  http_status=getattr(error,'code',None), error_type=type(error).__name__,
                  elapsed_ms=round((time.monotonic()-started)*1000),
                  result=_diagnostic_reason(error))
        raise


# Official raw data is not the already-normalized WFCD schema. Only verified
# fields or schedules anchored to a FRESH official snapshot are represented.
# Approximate schedules are labeled in the event subtitle and diagnostics.
_RAW_FISSURE_TIERS = {'VoidT1': 'Lith', 'VoidT2': 'Meso', 'VoidT3': 'Neo',
                      'VoidT4': 'Axi', 'VoidT5': 'Requiem', 'VoidT6': 'Omnia'}
_RAW_MISSIONS = {'MT_EXTERMINATION': 'Зачистка', 'MT_CAPTURE': 'Захват',
                 'MT_RESCUE': 'Спасение', 'MT_SURVIVAL': 'Выживание',
                 'MT_DEFENSE': 'Оборона', 'MT_MOBILE_DEFENSE': 'Мобильная оборона',
                 'MT_INTERCEPTION': 'Перехват', 'MT_EXCAVATE': 'Раскопки',
                 'MT_SABOTAGE': 'Диверсия', 'MT_SPY': 'Шпионаж',
                 'MT_ASSASSINATION': 'Убийство', 'MT_DISRUPTION': 'Сбой',
                 'MT_CORRUPTION': 'Поток Бездны',
                 'MT_VOID_CASCADE': 'Каскад Бездны',
                 'MT_VOID_ARMAGEDDON': 'Армагеддон Бездны',
                 'MT_ASSAULT': 'Штурм', 'MT_ALCHEMY': 'Алхимия',
                 'MT_CONVOY_DEFENSE': 'Конвой',
                 'MT_ASCENSION': 'Восхождение', 'MT_PURIFY': 'Утилизация заражённых',
                 'MT_HIVE': 'Улей', 'MT_INTEL': 'Шпионаж',
                 'MT_TERRITORY': 'Перехват', 'MT_EVACUATION': 'Дезертирство',
                 'MT_RETRIEVAL': 'Угон', 'MT_ARTIFACT': 'Сбой',
                 'MT_ARENA': 'Ратуум', 'MT_LANDSCAPE': 'Свободное перемещение',
                 'MT_ENDLESS_CAPTURE': 'Охота на легаситов',
                 'MT_DEFAULT': 'Неизвестная миссия'}


def _read_official_json(url, opening, timeout):
    # Strict allowlist; never log raw headers, query strings or HTTP bodies.
    if url not in OFFICIAL_WORLDSTATE_URLS:
        raise ValueError('Недопустимый официальный адрес worldstate')
    started=time.monotonic()
    req=urllib.request.Request(url, headers={
        'User-Agent': 'TENNO-TRADE-events/1.2', 'Accept': 'application/json',
        'Cache-Control': 'no-cache', 'Pragma': 'no-cache',
    })
    try:
        with opening(req, timeout=timeout) as response:
            status=getattr(response, 'status', None) or getattr(response, 'code', None) or 200
            raw=response.read(OFFICIAL_MAX_RESPONSE_BYTES + 1)
        if len(raw)>OFFICIAL_MAX_RESPONSE_BYTES:
            raise ValueError('Слишком большой официальный ответ')
        data=json.loads(raw.decode('utf-8-sig'))
        log_world('official_http_response', source='official_raw', http_status=status,
                  elapsed_ms=round((time.monotonic()-started)*1000),
                  body_bytes=len(raw), result='ok')
        return data
    except Exception as error:
        log_world('official_http_error', source='official_raw',
                  http_status=getattr(error,'code',None), error_type=type(error).__name__,
                  elapsed_ms=round((time.monotonic()-started)*1000),
                  result=_diagnostic_reason(error))
        raise


def _official_to_wfcd(raw, now):
    """Adapt a fresh *official* raw payload; do not invent live server values."""
    if not isinstance(raw, dict) or not any(k in raw for k in
            ('SyndicateMissions','ActiveMissions','VoidStorms','VoidTraders','PrimeVaultTraders')):
        raise ValueError('Официальный worldstate имеет неожиданный формат')
    server_time=utc_timestamp(raw.get('Time'))
    # A cached/stale raw JSON is NOT evidence of current events.
    if server_time is None or abs(now-server_time)>900:
        raise ValueError('Официальный worldstate устарел или не имеет отметки времени')
    payload={}
    for mission in raw.get('SyndicateMissions') or []:
        if not isinstance(mission,dict) or mission.get('Tag')!='CetusSyndicate':
            continue
        anchor=utc_timestamp(mission.get('Activation'))
        if anchor is None or anchor>now+300 or now-anchor>86400:
            continue
        # WFCD CetusCycle uses the end of Ostron bounties, rounded down
        # to a UTC minute. Activation can lag the actual dawn by seconds.
        end=utc_timestamp(mission.get('Expiry'))
        if end is not None and abs((end-anchor)-9000)<=300:
            anchor=(end//60)*60-9000
        offset=(now-anchor)%9000
        is_day=offset<6000
        expiry=now+(6000-offset if is_day else 9000-offset)
        payload['cetusCycle']={'isDay':is_day,'expiry':expiry,'_derived':True}
        log_world('official_cycle', field='cetusCycle', source='syndicate_anchor',
                  result='derived', expiry_remaining_s=round(expiry-now))
        break

    # Deterministic schedules, not extra information invented from the HTTP body.
    # They are only enabled after a fresh official server timestamp was verified.
    segment=int(now//14400)
    earth_expiry=(segment+1)*14400
    payload['earthCycle']={'isDay':segment%2==0, 'expiry':earth_expiry, '_derived':True}
    log_world('official_cycle',field='earthCycle',source='utc_schedule',
              result='derived',expiry_remaining_s=round(earth_expiry-now))
    # WFCD warframe-worldstate-parser/lib/models/VallisCycle.ts (lStart).
    vallis_anchor=utc_timestamp('2026-02-04T19:46:48Z')
    offset=(now-vallis_anchor)%1600
    warm=offset<400
    vallis_expiry=now+(400-offset if warm else 1600-offset)
    payload['vallisCycle']={'isWarm':warm,'expiry':vallis_expiry,'_derived':True}
    log_world('official_cycle',field='vallisCycle',source='calibrated_schedule',
              result='derived',expiry_remaining_s=round(vallis_expiry-now))
    # Cambion is derived by normalize() from Cetus only when Cetus exists;
    # never create its phase or timestamp independently of a valid Cetus anchor.

    fissures=[]
    missions=[(mission, False) for mission in raw.get('ActiveMissions') or []]
    missions.extend((storm, True) for storm in raw.get('VoidStorms') or [])
    for mission, is_storm in missions:
        if not isinstance(mission,dict):
            continue
        tier=_RAW_FISSURE_TIERS.get(mission.get('ActiveMissionTier' if is_storm else 'Modifier'))
        expiry=utc_timestamp(mission.get('Expiry'))
        activation=utc_timestamp(mission.get('Activation'))
        if not tier or expiry is None or not now<expiry or (activation is not None and activation>now):
            continue
        raw_node=mission.get('Node')
        raw_mission=mission.get('MissionType')
        node=raw_node if isinstance(raw_node,str) and raw_node else 'Неизвестная локация'
        mission_name=raw_mission if isinstance(raw_mission,str) else (None if is_storm else 'Неизвестная миссия')
        identifier=mission.get('_id')
        oid=identifier.get('$oid') if isinstance(identifier,dict) else None
        fissures.append({
            'id': oid or f'{node}|{tier}|{expiry}',
            'tier':tier, 'missionType':mission_name, 'node':node, 'isStorm':is_storm,
            'expiry':expiry, 'isHard':(mission.get('Hard')
                                      if type(mission.get('Hard')) is bool else None),
        })
    payload['fissures']=fissures
    log_world('official_fissures', result='parsed',count=len(fissures))

    traders=raw.get('VoidTraders')
    if isinstance(traders,list) and traders:
        t=traders[0]
        if isinstance(t,dict):
            activation=utc_timestamp(t.get('Activation'))
            expiry=utc_timestamp(t.get('Expiry'))
            if expiry is not None and expiry>now:
                payload['voidTrader']={'active': activation is not None and activation<=now,
                                       'activation':activation,'expiry':expiry,
                                       'location':str(t.get('Node',''))}
    for vault in raw.get('PrimeVaultTraders') or []:
        if not isinstance(vault,dict):
            continue
        activation=utc_timestamp(vault.get('Activation'))
        expiry=utc_timestamp(vault.get('Expiry'))
        if activation is not None and expiry is not None and activation<=now<expiry:
            payload['vaultTrader']={'expiry':expiry}
            break
    return payload


def _fetch_official_fallback(opening, timeout, now):
    for number, url in enumerate(OFFICIAL_WORLDSTATE_URLS, 1):
        log_world('official_fetch_start',source='official_raw',mirror=number)
        try:
            raw=_read_official_json(url,opening,timeout)
            payload=_official_to_wfcd(raw,now)
            cycles, fissures=normalize(payload)
            if not any(e.expiry is not None and e.expiry>now for e in cycles) and not fissures:
                raise ValueError('Официальный ответ не содержит действующих событий')
            log_world('official_fallback_success',source='official_raw', mirror=number,
                      cycle_count=len(cycles),fissure_count=len(fissures))
            return payload
        except (urllib.error.HTTPError, urllib.error.URLError, OSError,
                ValueError, json.JSONDecodeError) as exc:
            log_world('official_fallback_failed',source='official_raw',mirror=number,
                      reason=_diagnostic_reason(exc), error_type=type(exc).__name__)
    return None


def _diagnostic_reason(error):
    """Constant-only classification; never store untrusted exception strings."""
    if isinstance(error, urllib.error.HTTPError):
        return 'http_error'
    underlying=getattr(error, 'reason', error)
    if isinstance(underlying, ssl.SSLError):
        return 'tls_error'
    if isinstance(underlying, socket.gaierror):
        return 'dns_error'
    if isinstance(underlying, (TimeoutError, socket.timeout)):
        return 'timeout'
    if isinstance(underlying, ConnectionRefusedError):
        return 'connection_refused'
    if isinstance(underlying, ConnectionResetError):
        return 'connection_reset'
    if isinstance(error, UnicodeError):
        return 'encoding_error'
    if isinstance(error, json.JSONDecodeError):
        return 'json_error'
    if isinstance(error, ValueError):
        return 'invalid_payload'
    if isinstance(error, (urllib.error.URLError, OSError)):
        return 'network_error'
    return 'unexpected_error'


def _failure_summary(error):
    if isinstance(error, urllib.error.HTTPError):
        return f'HTTP {error.code}'
    if isinstance(error, (TimeoutError, ConnectionError, urllib.error.URLError, OSError)):
        return 'нет соединения'
    return 'некорректный ответ'


def _missing_world_data(result, now, *, include_fissures):
    cycles, fissures = result
    valid = {e.key for e in cycles if e.expiry and e.expiry > now and e.state != 'Нет данных'}
    missing = {'earth', 'cetus', 'vallis', 'cambion'} - valid
    if include_fissures and not fissures:
        missing.add('fissures')
    return missing


def _restore_world_data(result, official, missing, now):
    """Only repair outstanding fields. Keep independently verified WFCD deadlines."""
    cycles, fissures = normalize(official, now=now)
    by_key = {e.key: e for e in result[0]}
    for event in cycles:
        if event.key in missing and event.expiry and event.expiry > now and event.state != 'Нет данных':
            by_key[event.key] = event
    return list(by_key.values()), fissures if 'fissures' in missing else result[1]


def fetch_worldstate(*, timeout=9, opener=None, now=None, refresh_expired=None, refresh_missing_fissures=None):
    """Fetch live worldstate with a per-field fallback; never manufacture phases.

    Main /pc sometimes returns HTTP 404 when WFCD has no live worldstate.
    The separately documented /pc/{field} endpoints may still work. If the
    returned full snapshot contains expired or missing cycle fields, fetch
    those fields again; stale cycle timestamps must not become live clocks.

    Optional opener/now/refresh_expired make all paths testable without internet.
    """
    opening=opener or urllib.request.urlopen
    live_clock=now is None
    now=time.time() if now is None else now
    started=time.monotonic()
    tried_official=False
    log_world('fetch_start', source='public_wfcd', endpoint='root')
    if refresh_missing_fissures is None:
        refresh_missing_fissures=opener is None
    if refresh_expired is None:
        # Preserve fake-opener compatibility and avoid unexpected extra calls
        # in offline tests. Production always checks stale cycle fields.
        refresh_expired=opener is None
    try:
        payload=_read_world_json(WORLDSTATE_URL, opening, timeout)
        if not isinstance(payload,dict):
            raise ValueError('Некорректный формат worldstate')
    except (urllib.error.HTTPError, urllib.error.URLError, OSError, ValueError, json.JSONDecodeError) as primary_error:
        log_world('fallback_start', reason=_diagnostic_reason(primary_error),
                  error_type=type(primary_error).__name__)
        payload={}
        # Fetch independent endpoints concurrently: one unreachable service
        # cannot serialize seven timeout-length pauses on startup.
        errors=[]
        def get_field(field):
            data=_read_world_json(WORLDSTATE_URL+'/'+field, opening, timeout)
            if field=='fissures':
                if not isinstance(data,list):raise ValueError('Неверный список разломов')
            elif not isinstance(data,dict):
                raise ValueError('Неверный формат цикла')
            return data
        with ThreadPoolExecutor(max_workers=len(WORLDSTATE_FIELDS)) as pool:
            futures={pool.submit(get_field, field):field for field in WORLDSTATE_FIELDS}
            for future in as_completed(futures):
                field=futures[future]
                try:
                    payload[field]=future.result()
                    log_world('fallback_field', field=field, result='received')
                except (urllib.error.HTTPError, urllib.error.URLError, OSError, ValueError, json.JSONDecodeError) as exc:
                    errors.append((field,_failure_summary(exc)))
                    log_world('fallback_field', field=field, result='failed',
                              reason=_diagnostic_reason(exc), error_type=type(exc).__name__)
        if not payload:
            log_world('official_fallback_requested',reason='wfcd_all_unavailable')
            tried_official=True
            payload=_fetch_official_fallback(opening,timeout,now) or {}
        if not payload:
            reason=_failure_summary(primary_error)
            log_world('fetch_failed', reason=reason, missing='all',
                      elapsed_ms=round((time.monotonic()-started)*1000))
            raise WorldstateUnavailable(
                f'Мировые события Warframe временно недоступны ({reason}). '
                'Ни WarframeStatus, ни официальный источник не ответили корректно.'
            ) from primary_error
    else:
        if refresh_expired:
            # The root endpoint often contains only a subset of live data.
            # Refresh all missing/stale cycle fields IN PARALLEL instead of
            # waiting up to four timeouts in a row. Recover missing fissures
            # independently even when /pc itself responded with HTTP 200.
            fields=[]
            for field in CYCLE_FIELDS:
                raw=payload.get(field)
                expiry=utc_timestamp(raw.get('expiry')) if isinstance(raw,dict) else None
                invalid_phase=False
                if isinstance(raw,dict):
                    normalized=normalize({field:raw})[0]
                    invalid_phase=not normalized or normalized[0].state=='Нет данных'
                if expiry is None or expiry<=now or invalid_phase:
                    fields.append(field)
            if refresh_missing_fissures and not isinstance(payload.get('fissures'),list):
                fields.append('fissures')
            if fields:
                log_world('repair_requested', missing=','.join(fields))
                def get_repair(field):
                    return field,_read_world_json(WORLDSTATE_URL+'/'+field,opening,timeout)
                with ThreadPoolExecutor(max_workers=min(len(fields),len(WORLDSTATE_FIELDS))) as pool:
                    repairs={pool.submit(get_repair, field):field for field in fields}
                    for future in as_completed(repairs):
                        field=repairs[future]
                        try:
                            _,fresh=future.result()
                            if field=='fissures':
                                if isinstance(fresh,list):
                                    payload[field]=fresh
                                    log_world('repair_result', field=field, result='accepted', count=len(fresh))
                                else:
                                    log_world('repair_result', field=field, result='wrong_type')
                            elif isinstance(fresh,dict):
                                fresh_expiry=utc_timestamp(fresh.get('expiry'))
                                # Never replace a verified phase with expired
                                # or malformed server data.
                                if fresh_expiry is not None and fresh_expiry>now:
                                    payload[field]=fresh
                                    log_world('repair_result', field=field, result='accepted',
                                              expiry_remaining_s=round(fresh_expiry-now))
                                else:
                                    log_world('repair_result', field=field, result='expired_or_missing_expiry')
                        except (urllib.error.HTTPError, urllib.error.URLError,
                                OSError, ValueError, json.JSONDecodeError) as exc:
                            log_world('repair_result', field=field, result='failed',
                                      reason=_diagnostic_reason(exc), error_type=type(exc).__name__)
    if live_clock:
        now=time.time()
    result=normalize(payload, now=now if refresh_expired else None)
    # WFCD can serve stale data on both /pc and /pc/{field} after a
    # transition. A successful response for one location must not block
    # recovery of the others from a separately validated official source.
    if refresh_expired and not tried_official:
        missing=_missing_world_data(result,now,include_fissures=refresh_missing_fissures)
        if missing:
            log_world('official_fallback_requested',reason='wfcd_partial',missing=','.join(sorted(missing)))
            official=_fetch_official_fallback(opening,timeout,now)
            if official:
                result=_restore_world_data(result,official,missing,now)
    known={e.key:e for e in result[0]}
    for key,field in (('earth','earthCycle'),('cetus','cetusCycle'),
                      ('vallis','vallisCycle'),('cambion','cambionCycle')):
        event=known.get(key)
        log_world('cycle_result', field=field, state=event.state if event else 'missing',
                  expiry_remaining_s=round(event.expiry-now) if event and event.expiry else None,
                  result='verified' if event and event.expiry and event.expiry>now and
                    event.state!='Нет данных' else 'unavailable')
    log_world('fetch_summary', cycle_count=len(result[0]), fissure_count=len(result[1]),
              elapsed_ms=round((time.monotonic()-started)*1000))
    if not result[0] and not result[1]:
        log_world('fetch_failed', reason='empty_payload')
        raise WorldstateUnavailable('Сервер не предоставил циклы или события Warframe')
    return result


class ChangeWatcher:
    """Decide when to notify; never notify on initial load or refresh failures."""
    def __init__(self):
        self._previous=None
        self._fissures=set()
        self._warned=set()

    def upcoming(self, cycles, enabled, before_minutes=5, now=None):
        """Run each second to catch short reminders between HTTP updates."""
        if self._previous is None:
            return []
        now=time.time() if now is None else now
        alerts=[]
        for event in cycles:
            if not enabled.get(event.key,False) or event.expiry is None:
                continue
            uid=(event.key,event.identity,'before')
            seconds=event.expiry-now
            if 0 < seconds <= before_minutes*60 and uid not in self._warned:
                self._warned.add(uid)
                alerts.append((event.name,f'Смена события через {remaining(event.expiry,now)}'))
        return alerts

    def update(self, cycles, fissures, enabled, before_minutes=5, now=None):
        now=time.time() if now is None else now
        current={x.key:x for x in cycles}
        current_fissures={x.identity for x in fissures}
        alerts=[]
        if self._previous is not None:
            for key,event in current.items():
                old=self._previous.get(key)
                if enabled.get(key,False) and old and old.state!=event.state:
                    alerts.append((event.name, f'Событие изменилось: {event.state}'))
            if enabled.get('fissures',False):
                new=[f for f in fissures if f.identity not in self._fissures and (f.expiry is None or f.expiry > now)]
                if new:
                    alerts.append(('Новые разломы Бездны',f'Найдено новых разломов: {len(new)}. Например: {new[0].name} — {new[0].subtitle}'))
        alerts.extend(self.upcoming(cycles, enabled, before_minutes, now=now))
        self._previous=current
        self._fissures=current_fissures
        if len(self._warned)>1024:
            self._warned=set(list(self._warned)[-512:])
        return alerts
