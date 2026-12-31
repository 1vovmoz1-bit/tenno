"""Offline build catalog. Only exact game identities may supply stock or prices."""
from __future__ import annotations

import json
import re
import secrets
import time
from collections import defaultdict, deque
from itertools import zip_longest
from threading import Timer

from .rules import PRODUCTS, equipment_rules, mod_rules, validate
from categories import item_category
from core import EQUIPMENT_SECTIONS, Item
from features.collection_crafting.projection import _SECTIONS
from inventory_media import build_parent_art_index, mod_display_metadata
from inventory_prices import PRICE_TTL
from item_database import CACHE_DIR, _cached_category, catalog_image_key
from item_metadata import DATA_DIR, MAX_DATA, _normalized_ref
from item_names import localized_names
from mod_localization import load_mod_russian

_EQUIPMENT = {k: v for k, v in _SECTIONS.items() if v in EQUIPMENT_SECTIONS}
_EQUIPMENT['Pets'] = 'KubrowPets'
_EQUIPMENT['Sentinels'] = 'Sentinels'
_MODS = ('RawUpgrades', 'Upgrades')
PAGE_CHARS = 140_000


def _integer(value, maximum):
    return value if type(value) is int and 0 <= value <= maximum else None


def _is_mod(item):
    return item.source in _MODS and item_category(item) == 'mods'


def sales_keys(snapshot, refs):
    """Reserve only unique, free stacks. An equipped copy is not a sales key."""
    if not snapshot or not snapshot.verified_for_trading:
        return {}
    refs = tuple(refs)
    result = {}
    keys = defaultdict(dict)
    for item in snapshot.items:
        if (not _is_mod(item) or item.charges is not None or not _integer(item.quantity, 10**9)
                or _integer(item.rank, 15) is None or item.variant_unhandled or not item.key):
            continue
        ranks = keys[_normalized_ref(item.game_ref)]
        rank = str(item.rank)
        ranks[rank] = None if rank in ranks else item.key
    for ref in refs:
        if isinstance(ref, str) and ref.startswith('/Lotus/'):
            ranks = keys.get(_normalized_ref(ref), {})
            unique = {rank: key for rank, key in ranks.items() if key}
            if unique:
                result[ref] = unique
    return result


def _stacks(snapshot, key, section, copies, limit):
    """Return observed stacks and whether they establish an upper bound."""
    if not snapshot:
        return None, False
    if section:
        # XPInfo includes sold gear. Only actual account sections establish stock.
        count = snapshot.collection_quantities.get(key, 0 if section in snapshot.collection_sections else None)
        if _integer(count, 10**9) is None:
            return None, False
        return ([dict(rank=None, quantity=count)] if count else []), section in snapshot.collection_sections
    if not copies and not snapshot.verified_for_trading:
        return None, False
    amounts = defaultdict(int)
    for item in copies:
        if (_integer(item.quantity, 10**9) is None or _integer(item.equipped_quantity, 10**9) is None
                or item.unverified_quantity):
            return None, False
        rank = _integer(item.rank, limit if limit is not None else 15)
        amounts[rank] += item.quantity + item.equipped_quantity
    return [dict(rank=rank, quantity=n) for rank, n in amounts.items() if n], snapshot.verified_for_trading


def _local_rows():
    # resolve_metadata drops original-case uniqueName. Read local compact rows
    # directly, even on first launch without a synchronized inventory.
    for category in ('Mods', *_EQUIPMENT):
        if category != 'Mods':
            yield from _cached_category(CACHE_DIR / (category + '.json')) or ()
        path = DATA_DIR / (category + '.json')
        try:
            if path.stat().st_size > MAX_DATA:
                continue
            rows = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, UnicodeError, ValueError):
            continue
        if isinstance(rows, list):
            for row in rows:
                if isinstance(row, dict) and row.get('category') == category:
                    yield row


def _rank_lines(levels, count):
    """WFCD uses {stats: [...]} per rank, compact caches use the list directly."""
    result = []
    if isinstance(levels, list):
        for level in levels[:count]:
            lines = level.get('stats') if isinstance(level, dict) else level
            result.append([line.strip() for line in lines if isinstance(line, str) and line.strip()]
                          if isinstance(lines, list) else [])
    return result


def _mod_details(row, translation, limit):
    """Preserve gaps and send English only for fields unavailable in Russian."""
    translation = translation if isinstance(translation, dict) else {}
    details = {}
    for language, text in (('ru', translation.get('description_ru')),
                           ('ru', row.get('description_ru')), ('en', row.get('description'))):
        if isinstance(text, str) and text.strip():
            details['description_' + language] = text.strip()
            break
    count = 16 if limit is None else limit + 1
    localized = _rank_lines(translation.get('stats_ru'), count)
    cached = _rank_lines(row.get('stats_ru'), count)
    ru = [a or b for a, b in zip_longest(localized, cached, fillvalue=[])]
    en = _rank_lines(row.get('levelStats'), count)
    for rank in range(min(len(ru), len(en))):
        if ru[rank]:
            en[rank] = []
    if any(ru):
        details['stats_ru'] = ru
    if any(en):
        details['stats_en'] = en
    return details


def _prices(cache, market, ref, is_mod, limit, now):
    if (cache is None or not market.get('id') or not market.get('slug')
            or market.get('tradable') is False or market.get('setRoot')
            or market.get('subtypes') or market.get('maxCharges')):
        return []
    probe = Item('', '', ref, 0, slug=market['slug'], market_id=market['id'])
    prices = []
    ranks = range(1 + (limit if limit is not None else 15)) if is_mod else (None,)
    for rank in ranks:
        probe.rank = rank
        quote = cache.get(probe)
        if not quote or quote.get('scope', 'online') != 'online':
            continue
        at, price = quote.get('timestamp'), quote.get('sell')
        batch = quote.get('sell_per_trade', 1)
        if (type(batch) is int and batch == 1 and type(at) in (float, int) and 0 < at <= now
                and type(price) in (float, int) and 0 < price < float('inf')):
            prices.append(dict(rank=rank, platinum=price, at=at, stale=at + PRICE_TTL <= now))
    return prices


def build_snapshot(engine, *, selected=None, farm=False):
    """Keep global artwork ambiguity checks, then project only requested assets."""
    wanted = None if selected is None else {_normalized_ref(ref) for ref in selected}
    with engine.lock:
        snapshot = engine.snapshot
        metadata = dict(engine.metadata)
        catalog = list(engine.catalog)
    rows, refs, markets = {}, {}, {}
    copies = defaultdict(list)

    def include(ref, row, *, fallback=False):
        if not isinstance(ref, str) or not ref.startswith('/Lotus/'):
            return
        key = _normalized_ref(ref)
        # Public IDs use the asset path even when WFM's store wrapper is
        # the only available source. Keep case; _normalized_ref is lookup-only.
        wrapper = '/Lotus/StoreItems/'
        asset = '/Lotus/' + ref[len(wrapper):] if ref[:len(wrapper)].lower() == wrapper.lower() else ref
        refs.setdefault(key, asset)
        current = rows.setdefault(key, {})
        current.update({k: v for k, v in row.items() if v is not None
                        and (not fallback or current.get(k) in (None, '', []))})

    for row in _local_rows():
        include(row.get('ref') or row.get('uniqueName'), row)
    for market in catalog:
        ref = market.get('gameRef')
        if not isinstance(ref, str) or not ref.startswith('/Lotus/'):
            continue
        key = _normalized_ref(ref)
        markets[key] = {} if key in markets else market
        if 'mod' in (market.get('tags') or ()):
            include(ref, {'category': 'Mods'})
    for item in snapshot.items if snapshot else ():
        if _is_mod(item):
            include(item.game_ref, {'category': 'Mods'})
            copies[_normalized_ref(item.game_ref)].append(item)
    for key, row in metadata.items():
        category = row.get('category')
        if category == 'Mods' or category in _EQUIPMENT:
            ref = row.get('uniqueName') or ('/Lotus/' + key[7:] if key.startswith('/lotus/') else key)
            # prepare_catalog may have upgraded Mods.json since the last inventory sync.
            include(ref, row, fallback=category == 'Mods')

    art = build_parent_art_index(rows)
    if wanted is not None:
        rows = {key: row for key, row in rows.items() if key in wanted}
    translations = load_mod_russian(rows, cache_only=True) if rows else {}
    now = time.time()
    items, equipped = [], {}
    for key, row in rows.items():
        ref = refs[key]
        market = markets.get(key, {})
        category = row['category']
        mod = category == 'Mods'
        if mod:
            probe = Item('', 'RawUpgrades', ref, 0, market_id=market.get('id', ''))
            if not _is_mod(probe) or ('random' in key and 'mod' in key):
                continue  # Charges and individual Rivens are not fusion ranks.
            visual = mod_display_metadata(probe, market, art)
            row.update({k: v for k, v in visual.items() if not row.get(k)})
        if category == 'Pets' or market.get('setRoot') or str(market.get('slug', '')).endswith('_set'):
            market = {}  # Imprints and bundles can share a gameRef with assembled equipment.
        names = localized_names(translations.get(key), {'name_en': row.get('name')}, row, market, *copies[key], fallback='')
        if not names['name']:
            continue
        limit = _integer(row.get('fusionLimit'), 15)
        if mod and limit is None:
            limit = _integer(market.get('maxRank'), 15)
        stacks, complete = _stacks(snapshot, key, _EQUIPMENT.get(category), copies[key], limit)
        entry = dict(
            id=ref, kind='mod' if mod else 'equipment', **names, category=category,
            max_rank=limit, type=row.get('type') or '', base_drain=_integer(row.get('baseDrain'), 100),
            rarity=str(row.get('rarity') or '').strip().lower(),
            polarity=str(row.get('polarity') or '').strip().lower(),
            image=catalog_image_key(row.get('image') or row.get('imageName')),
            stacks=stacks, stacks_complete=complete,
            prices=[] if farm else _prices(engine.price_cache, market, ref, mod, limit, now))
        if wanted is not None and entry['prices']:
            entry['market_id'] = market['id']  # same verified variant source as these prices
        if mod and type(row.get('baseDrain')) is int and -100 <= row['baseDrain'] < 0:
            entry['base_drain'] = row['baseDrain']
        row['uniqueName'] = ref
        entry.update(mod_rules(row) if mod else equipment_rules(row))
        if mod:
            if not farm:
                entry.update(_mod_details(row, translations.get(key), limit))
            for copy in copies[key]:
                if copy.equipped_quantity and copy.rank is not None:
                    ranks = equipped.setdefault(ref, {})
                    rank = str(copy.rank)
                    ranks[rank] = ranks.get(rank, 0) + copy.equipped_quantity
            entry['sources'] = []
            if row.get('drops') or row.get('locations'):
                from features.farm_routes.sources import farm_sources
                entry['sources'] = farm_sources(entry, row, {})
        items.append(entry)
    if farm:
        return {'items': items}
    return dict(fingerprint=snapshot.fingerprint if snapshot else '', price_ttl=PRICE_TTL,
                verified=bool(snapshot and snapshot.verified_for_trading),
                items=items, equipped=equipped, sales_keys=sales_keys(snapshot, (i['id'] for i in items)))


def _release(engine, token):
    with engine.lock:
        current = getattr(engine, '_build_pages', None)
        if current and current[0] == token:
            engine._build_pages = None
            current[2].cancel()


def check_build(engine, args):
    if not isinstance(args, dict) or set(args) != {'build'}:
        raise ValueError('Ожидался полный билд.')
    return validate(args['build'], build_snapshot(engine)['items'])


def prepare_catalog(engine, args):
    # Explicit build screen open, independent of player inventory and WFM auth.
    from item_metadata import _read_data
    if args:
        raise ValueError('Проверь параметры каталога.')
    missing, refs = [], []
    with engine._metadata_refresh_lock:
        for category in ('Mods', *PRODUCTS):
            try:
                rows = _read_data(category, directory=DATA_DIR, refresh=False, build_rules=True,
                                  upgrade_missing_descriptions=category == 'Mods')
                refs.extend(r['uniqueName'] for r in rows if isinstance(r, dict) and r.get('uniqueName'))
                field = 'compatName' if category == 'Mods' else 'productCategory'
                if not any(isinstance(r, dict) and field in r for r in rows):
                    missing.append(category)
            except (OSError, ValueError):
                missing.append(category)
                break  # Don't multiply network timeouts.
        if refs and not load_mod_russian(refs):
            missing.append('RU')
    return dict(missing=missing)


def read_page(engine, args):
    """One bounded, short-lived stream per engine, independent of farm routes."""
    if not isinstance(args, dict) or set(args) not in (set(), {'cursor'}, {'ids'}):
        raise ValueError('Ожидался запрос локального снимка.')
    if 'cursor' in args:
        token = args['cursor']
        with engine.lock:
            current = getattr(engine, '_build_pages', None)
            if not isinstance(token, str) or not current or current[0] != token:
                raise ValueError('Снимок билдов истёк. Обнови данные.')
            part = current[1].popleft()
            if current[1]:
                return dict(text=part, cursor=token)
            _release(engine, token)
            return dict(text=part, cursor=None)
    if 'ids' in args:
        ids = args['ids']
        if (not isinstance(ids, list) or not 1 <= len(ids) <= 64
                or any(not isinstance(ref, str) or not re.fullmatch(r'/Lotus/[^\s\x00-\x1f]{1,592}', ref)
                       for ref in ids)):
            raise ValueError('Проверь идентификаторы целей фарма.')
        data = build_snapshot(engine, selected=ids, farm=True)
    else:
        data = build_snapshot(engine)
    text = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
    token = None
    with engine.lock:
        previous = getattr(engine, '_build_pages', None)
        if previous:
            _release(engine, previous[0])
        if len(text) > PAGE_CHARS:
            token = secrets.token_hex(16)
            pages = deque(text[i:i + PAGE_CHARS] for i in range(PAGE_CHARS, len(text), PAGE_CHARS))
            timer = Timer(45, _release, args=(engine, token))
            timer.daemon = True
            engine._build_pages = (token, pages, timer)
            timer.start()
    return dict(text=text[:PAGE_CHARS], cursor=token)
