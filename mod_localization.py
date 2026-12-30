"""Russian mod translations from WFCD's dedicated per-language locale data.

WarframeStatus /mods?language=ru can return an English-only catalog despite
HTTP 200. WFCD's canonical i18n/ru.json maps uniqueName -> translated fields;
verify exact IDs and Cyrillic text before using anything. This is read-only.
"""
from __future__ import annotations

import json
import os
import re
import time
import threading
from contextlib import nullcontext
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

URL = 'https://raw.githubusercontent.com/WFCD/warframe-items/master/data/json/i18n/ru.json'
FALLBACK_URL = 'https://cdn.jsdelivr.net/gh/WFCD/warframe-items@master/data/json/i18n/ru.json'
CACHE_FILE = Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'TennoTrade' / 'wfcd_data' / 'Mods.ru.json'
TTL = 30 * 86400
MAX_RESPONSE = 25_000_000
LOG_FILE = CACHE_FILE.parent.parent / 'logs' / 'mod_ru.log'
_LOG_LOCK = threading.Lock()
_DOWNLOAD_LOCK = threading.Lock()
_LOG_LIMIT = 300_000  # Bounded diagnostic history; no credentials or raw server bodies.


def mod_ru_log(stage, ref='', result='', detail='', *, file=None):
    """Record only public catalog IDs and request metadata, never account details.

    A logger failure must not affect scanning, authentication, or trading.
    """
    file = LOG_FILE if file is None else Path(file)
    def clean(value, length=160):
        return re.sub(r'[\r\n\t]+', ' ', str(value or ''))[:length]
    line = (f"{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')} UTC "
            f"[{clean(stage, 40)}] ref={clean(ref, 150) or '-'} "
            f"result={clean(result, 40) or '-'} {clean(detail)}\n")
    try:
        with _LOG_LOCK:
            file.parent.mkdir(parents=True, exist_ok=True)
            if file.is_file() and file.stat().st_size > _LOG_LIMIT:
                # Keep recent records only; at most one bounded diagnostic file.
                tail = file.read_bytes()[-_LOG_LIMIT // 2:]
                lines = tail.split(b'\n', 1)
                file.write_bytes(lines[1] if len(lines) > 1 else tail)
            with file.open('a', encoding='utf-8') as stream:
                stream.write(line)
    except OSError:
        pass


def read_mod_ru_log(limit=70, *, file=None):
    """Read a bounded, printable log for in-app copying."""
    try:
        lines = (LOG_FILE if file is None else Path(file)).read_text(encoding='utf-8', errors='replace').splitlines()
        return '\n'.join(lines[-min(120, max(1, int(limit))):]) or 'Записей пока нет. Открой мод повторно.'
    except OSError:
        return 'Записей пока нет. Открой мод повторно.'


def _ref(value):
    key = str(value or '').strip().casefold()
    if key.startswith('/lotus/storeitems/'):
        key = '/lotus/' + key[len('/lotus/storeitems/'):]
    return key


def _russian_text(value):
    return isinstance(value, str) and bool(re.search('[А-Яа-яЁё]', value))


def _extract_fields(record):
    description = record.get('description')
    description = description.strip()[:1100] if _russian_text(description) else ''
    stats = []
    levels = record.get('levelStats')
    if isinstance(levels, list):
        for level in levels[:15]:
            lines = level.get('stats') if isinstance(level, dict) else None
            stats.append([line.strip()[:250] for line in lines[:9]
                          if _russian_text(line)] if isinstance(lines, list) else [])
    name = record.get('name')
    name = name.strip()[:140] if _russian_text(name) else ''
    if not description and not any(stats):
        return None
    return {'description_ru': description, 'stats_ru': stats, 'name_ru': name}


def _locale_rows(payload):
    """Safely normalize WFCD's uniqueName -> Russian record locale map.

    A legacy {uniqueName: {ru: {...}}} wrapper is allowed in tests/cache, but
    item collections without Russian strings are never treated as translations.
    """
    if isinstance(payload, dict) and isinstance(payload.get('data'), dict):
        payload=payload['data']
    if isinstance(payload, dict):
        payload=payload.get('ru') if isinstance(payload.get('ru'), dict) else payload
        iterable=payload.items()
    elif isinstance(payload, list):
        iterable=((item.get('uniqueName'),item) for item in payload if isinstance(item,dict))
    else:
        return {}
    result={}
    for ref,row in iterable:
        if not isinstance(row,dict):
            continue
        key=_ref(ref)
        if not key.startswith('/lotus/'):
            continue
        translation=row.get('ru') if isinstance(row.get('ru'),dict) else row
        fields=_extract_fields(translation)
        if fields:
            result[key]=fields
    return result


def extract_russian_mods(payload, mod_refs):
    """Return verified Russian fields only for exact, normalized item IDs."""
    wanted={_ref(x) for x in mod_refs}
    return {key:value for key,value in _locale_rows(payload).items() if key in wanted}

def _read_response(request, opener, *, timeout, max_bytes=MAX_RESPONSE):
    with (opener or urlopen)(request, timeout=timeout) as response:
        raw = response.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise ValueError('Пакет русских модов превышает допустимый размер')
    return json.loads(raw.decode('utf-8-sig'))


def load_mod_russian(mod_refs, *, file=CACHE_FILE, opener=None, now=None, cache_only=False, cancelled=None):
    """Load the dedicated WFCD locale pack once and keep a reusable subset.

    Cache format 2 stores *all* translated records (not just one selected item),
    so an urgent single-mod lookup cannot poison the subsequent bulk lookup.
    The original full locale pack is never persisted and no personal data are
    read or written.
    """
    now=time.time() if now is None else now
    wanted={_ref(x) for x in mod_refs}
    file=Path(file)
    # A foreground guide lookup may read the atomically replaced file while a
    # background download is in progress.
    lock = nullcontext() if cache_only else _DOWNLOAD_LOCK
    with lock:
        existing={}
        cache_fresh=False
        try:
            cache=json.loads(file.read_text(encoding='utf-8'))
            if isinstance(cache,dict) and cache.get('_format')==2 and isinstance(cache.get('items'),dict):
                existing=cache['items']
                cache_fresh=now-file.stat().st_mtime<TTL
        except (OSError,ValueError,UnicodeError):
            pass
        matched={key:value for key,value in existing.items() if key in wanted}
        if cache_only:
            return matched
        if cache_fresh:
            mod_ru_log('catalog.cache',result='fresh',detail=f'wanted={len(wanted)} matched={len(matched)}')
            return matched
        for index,url in enumerate((URL,FALLBACK_URL)):
            if cancelled and cancelled.is_set():
                return matched
            try:
                req=Request(url,headers={'User-Agent':'TENNO-TRADE/0.6',
                                          'Accept':'application/json'})
                mod_ru_log('catalog.request',result='start',detail=f'source=WFCD_i18n_ru mirror={index+1} wanted={len(wanted)}')
                payload=_read_response(req,opener,timeout=25)
                mod_ru_log('catalog.response',result='ok',detail=f'type={type(payload).__name__} entries={len(payload) if isinstance(payload,(dict,list)) else 0}')
                localized=_locale_rows(payload)
                rows={key:val for key,val in localized.items() if key in wanted}
                mod_ru_log('catalog.match',result='found' if rows else 'empty',detail=f'matched={len(rows)} wanted={len(wanted)} translated_total={len(localized)}')
                if not localized:
                    raise ValueError('WFCD locale response has no Russian description or stats')
                file.parent.mkdir(parents=True,exist_ok=True)
                tmp=file.with_suffix('.tmp')
                try:
                    tmp.write_text(json.dumps({'_format':2,'items':localized},ensure_ascii=False,separators=(',',':')),encoding='utf-8')
                    os.replace(tmp,file)
                finally:
                    tmp.unlink(missing_ok=True)
                return rows
            except (HTTPError,URLError,OSError,TimeoutError,ValueError,UnicodeError) as exc:
                reason=f'HTTP {exc.code}' if isinstance(exc,HTTPError) else type(exc).__name__
                mod_ru_log('catalog.error',result=reason,detail=f'mirror={index+1} attempting_fallback={index==0}')
        return matched


def load_one_mod_russian(ref, english_name, *, opener=None, mod_refs=None, file=CACHE_FILE):
    """Urgent exact-ID lookup using the same verified locale source as bulk.

    `english_name` is intentionally not used for matching: a fuzzy name match
    risks displaying another mod's stats. `mod_refs` allows pre-populating the
    entire local mod cache on the first urgent lookup.
    """
    if not isinstance(ref,str) or not ref.casefold().startswith('/lotus/'):
        mod_ru_log('item.validation',result='invalid_ref',detail='Game reference is not a /Lotus/ path')
        return None
    key=_ref(ref)
    refs=list(mod_refs) if mod_refs is not None else [ref]
    if key not in {_ref(r) for r in refs}:
        refs.append(ref)
    mod_ru_log('item.request',key,'start',f'by=uniqueName source=WFCD_i18n_ru refs={len(refs)}')
    result=load_mod_russian(refs,file=file,opener=opener).get(key)
    mod_ru_log('item.response',key,'translated' if result else 'no_ru_fields',
               f'by=uniqueName source=WFCD_i18n_ru stats={bool(result and any(result.get("stats_ru") or []))}')
    return result
