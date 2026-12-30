"""Read-only adapters for local loot attribution. No refresh, polling or trading."""
from __future__ import annotations

import math
import time

from inventory_prices import PRICE_TTL as INVENTORY_TTL
from item_names import localized_names, public_title
from relic_contents import STATES, requiem_contents
from relic_planner_v2.bridge import _inventory_quote
from relic_prices import PRICE_TTL
from relic_scanner import normalize_name


def _price(engine, slug, entry, market=None):
    if not slug:
        return None
    cache = getattr(engine, 'relic_prices', None)
    if market is None and cache is not None:
        market = cache.snapshot(slug)
    now = time.time()
    for source, ttl in (('relic', PRICE_TTL), ('inventory', INVENTORY_TTL)):
        if source == 'relic':
            if not market or market.get('status') != 'fresh':
                continue
            row = market
        else:
            row = _inventory_quote(getattr(engine, 'price_cache', None), entry) or {}
        price, checked = row.get('sell'), row.get('checked')
        if (type(checked) in (float, int) and 0 <= now - checked < ttl
                and type(price) in (float, int) and math.isfinite(price) and price > 0):
            return price
    return None


def capture(engine, opening, rows, *, session_id):
    # Preserve screen indices, including gaps. Raw OCR and player labels stay out.
    slots = []
    for row in rows:
        slug = row.get('slug') or ''
        entry = engine.market_by_slug.get(slug, {})
        label = row['name'] if slug or row['nonmarket'] else ''
        names = localized_names(entry, {'name': label}, fallback='')
        names.pop('aliases')
        slots.append(dict(names, slug=slug, rarity=None, rare_chance=None,
                          price=_price(engine, slug, entry, row['market'])))
    return any(s['name'] for s in slots) and engine.sessions.capture(opening, slots, session_id=session_id)


def enrich(engine, slot, refinement):
    # A user-confirmed standard six-slot grade has one rare slot. Eterna
    # and unknown grades have no such expectation. Never infer grade from price.
    chance = None
    if refinement is not None:
        if refinement not in STATES:
            raise ValueError('Неизвестное улучшение реликвии')
        table = requiem_contents('I', refinement)
        chance = sum(r['chance'] for r in table['rewards'] if r['rarity'] == 'Редкая') / 100
    slug = slot.get('slug')
    entry = engine.market_by_slug.get(slug, {})
    # Preserve the historical opening quote. Cold OCR often completes before
    # its existing price worker, so fill only missing values on confirmation.
    price = slot.get('price')
    return dict(slot, rare_chance=chance, price=price if price is not None else _price(engine, slug, entry))


def _matches(engine, query, exact):
    needle = normalize_name(query)
    if not needle:
        return
    with engine.lock:
        items, catalog, metadata = list(engine.items), engine.catalog, engine.metadata
    for item in items:
        labels = (item.name, item.name_ru, item.name_en, *item.aliases)
        if any((needle == normalize_name(s) if exact else needle in normalize_name(s))
               for s in labels if s):
            yield item.slug if item.market_id else '', localized_names(item)
    if catalog:
        # Use the shared search index directly. MarketCatalog.search can fetch
        # on a cold start, which is not appropriate for a journal.
        for row, _, _, labels, detail in engine.market_catalog._indexed(catalog, metadata):
            if (needle in labels if exact else any(needle in s for s in labels)):
                yield row['slug'], localized_names(row, detail)


def search(engine, args):
    query = args.get('query')
    if set(args) != {'action', 'query'} or not isinstance(query, str) or len(query) > 160:
        raise ValueError('Некорректный поиск предмета')
    found = {}
    for slug, names in _matches(engine, query, False):
        name = names['name']
        found.setdefault(name, dict(name=name, slug=slug))
        if len(found) == 10:
            break
    return list(found.values())


def manual(engine, title):
    if not isinstance(title, str) or not public_title(title) or len(title) > 160 or not normalize_name(title):
        raise ValueError('Введи название предмета')
    matches = {}
    for slug, names in _matches(engine, title, True):
        matches.setdefault(slug, names)
    if len(matches) == 1:
        slug, names = next(iter(matches.items()))
    else:
        slug, names = '', localized_names({'name': title})
    names.pop('aliases')
    return enrich(engine, dict(names, slug=slug, rarity=None), None)
