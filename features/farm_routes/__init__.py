"""Offline farm routes projection; all prices and drop data come from local caches."""
from __future__ import annotations

import time
from collections import defaultdict

from core import Item
from features.collection_crafting.projection import collection_snapshot
from inventory_prices import PRICE_TTL
from item_database import CACHE_DIR, _cached_category, catalog_image_key
from item_metadata import _normalized_ref
from item_names import localized_names
from relic_planner_v2.bridge import relic_snapshot
from resource_guide import FISH, MINERALS

from .relics import relic_sources
from .sources import current_cycles, farm_sources


def _reward_items(items, relics):
    """Keep actual blueprint drops distinct from already-crafted chassis etc."""
    titles = defaultdict(list)
    for item in items:
        titles[item['name_en'].casefold()].append(item)
    for table in relics.get('tables') or ():
        for reward in table.get('rewards') or ():
            label = reward.get('name_en') or reward.get('name') or ''
            key = label.casefold()
            if key in titles or not key.endswith(' blueprint'):
                continue
            parents = titles.get(key[:-len(' blueprint')], [])
            if len(parents) != 1 or parents[0]['category'] != 'Components':
                continue
            parent = parents[0]
            ru = reward.get('name_ru') or (parent['name_ru'] or parent['name_en']) + ' · Чертёж'
            item = dict(id='reward:' + key, name=ru, name_ru=ru, name_en=label, aliases=[],
                        category='Recipes', sources=[], price=None, owned=None, image=parent['image'])
            items.append(item)
            titles[key].append(item)


def _quotes(items, catalog, cache, now, relics):
    """Match exact, unique English names only. A set is not a built item."""
    by_name = defaultdict(list)
    for item in items:
        if item['name_en']:
            by_name[item['name_en'].casefold()].append(item)
    offers = defaultdict(dict)
    for entry in catalog:
        if not entry.get('slug') or not entry.get('id') or entry.get('tradable') is False:
            continue
        name = ((entry.get('i18n') or {}).get('en') or {}).get('name')
        if isinstance(name, str) and name.casefold() in by_name:
            offers[name.casefold()][entry['id']] = entry['slug']
    for name, candidates in offers.items():
        if len(candidates) != 1 or len(by_name[name]) != 1:
            continue
        market_id, slug = next(iter(candidates.items()))
        item = by_name[name][0]
        # Preserve the exact WFM identity used by this quote for read-only navigation.
        item['market_id'] = market_id
        cached = (relics.get('prices') or {}).get(slug)
        if cached and not cached.get('future'):
            amount, checked = cached.get('platinum'), cached.get('checked')
            ttl = relics.get('price_ttl')
            if (type(amount) in (float, int) and 0 < amount < float('inf')
                    and type(checked) in (float, int) and 0 < checked <= now
                    and type(ttl) in (float, int) and 0 < ttl < float('inf')):
                item['price'] = dict(unit=amount, source=cached.get('source') or 'Warframe Market',
                                     stale=cached.get('stale') is not False or checked + ttl <= now,
                                     expires=checked + ttl)
        if cache is None:
            continue
        quote = cache.get(Item('', '', '', 0, slug=slug, market_id=market_id))
        if not quote or quote.get('scope', 'online') != 'online':
            continue
        batch = quote.get('sell_per_trade', 1)
        unit, stamp = quote.get('sell'), quote.get('timestamp')
        if (type(batch) is not int or batch != 1 or type(unit) not in (int, float)
                or not 0 < unit < float('inf') or type(stamp) not in (float, int)
                or not 0 < stamp <= now):
            continue
        expiry = stamp + PRICE_TTL
        if (item['price'] is None or (item['price']['stale'] and expiry > now)
                or (item['price']['stale'] == (expiry <= now) and stamp >= cached['checked'])):
            item['price'] = dict(unit=unit, source='Warframe Market · продавцы онлайн',
                                 stale=expiry <= now, expires=expiry)


def project_routes(collection, *, rows=(), world=None, relics=None, catalog=(), cache=None, now=None):
    """Join collection_snapshot, item_database rows and optional cached snapshots.

    Rows may include uncompressed WFCD drops keyed by ref/uniqueName. Never parse
    the concatenated acquisition text: it mixes equipment with its ingredients.
    """
    now = time.time() if now is None else now
    world = world or {}
    cycles = current_cycles(world.get('cycles') or (), now)
    index = {}
    for row in rows:
        ref = row.get('ref') or row.get('uniqueName')
        if isinstance(ref, str) and ref:
            index[_normalized_ref(ref)] = row
    items, seen, known = [], set(), set()
    for entry in collection.get('items', ()):
        ref = entry['id']
        key = _normalized_ref(ref)
        if key in seen:
            continue
        seen.add(key)
        row = index.get(key, {})
        labels = localized_names(entry, row)
        count = entry.get('quantity')
        if type(count) is not int or not 0 <= count <= 2**53 - 1:
            count = None
        item = dict(id=ref, **labels, category=entry['category'], owned=count, price=None,
                    image=catalog_image_key(entry.get('image') or row.get('image') or row.get('imageName')))
        if entry.get('tradable') is True or row.get('tradable') is True:
            item['tradable'] = True
        if entry.get('recipe'):
            item['recipe'] = entry['recipe']
        item['sources'] = farm_sources(item, row, cycles)
        if item['sources'] and 'phase' in item['sources'][0]:
            if not item['name_ru']:
                item['name_ru'] = entry.get('search_alias') or ''
            known.add(item['name_en'].casefold())
        items.append(item)

    # The bundled guide also works on a first offline launch. Its synthetic
    # references must never be treated as confirmed inventory identities.
    for key, guide in {**FISH, **MINERALS}.items():
        if key in known:
            continue
        item = dict(id='guide:' + key, name=guide['name'], name_en=guide['name'],
                    name_ru=guide['search_alias'], category=guide['guide_category'],
                    aliases=[], image='', owned=None, price=None)
        item['sources'] = farm_sources(item, {}, cycles)
        items.append(item)

    _reward_items(items, relics or {})
    _quotes(items, catalog, cache, now, relics or {})
    openings = relic_sources(items, relics, world.get('fissures'), now=now)
    for item in items:
        live = openings.get(item['id'], ())
        if live and item['category'] != 'Fish':
            names = {s['relic'] for s in live}
            item['sources'] = [s for s in item['sources'] if not s.get('hint') or s['location'] not in names]
            item['sources'].extend(live)
        item['sources'].sort(key=lambda s: s.get('available') is False)
    warnings = []
    if collection.get('failed'):
        warnings.append('Каталог загружен частично')
    if collection.get('stale'):
        warnings.append('Часть каталога устарела')
    return {'items': items, 'warnings': warnings,
            'catalog_incomplete': bool(collection.get('failed') or collection.get('stale'))}


def farm_snapshot(engine, *, world=None, rows=None, now=None):
    """Call on demand with the last already-loaded Engine.world result."""
    collection = collection_snapshot(engine, local_only=True, farm_trade_flags=True)
    if rows is None:
        rows = _cached_category(CACHE_DIR / 'Components.json') or []
    with engine.lock:
        catalog = list(engine.catalog)
    return project_routes(collection, rows=rows, world=world, relics=relic_snapshot(engine),
                          catalog=catalog, cache=engine.price_cache, now=now)
