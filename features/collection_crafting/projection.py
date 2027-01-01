"""Join the existing encyclopedia, locale and inventory by exact game asset ID."""
from collections import defaultdict

from catalog_equipment import COLLECTION_SECTIONS as _SECTIONS, collection_quantity
from catalog_sources_ru import PARTS
from item_database import cached_ingredient_art, catalog_image_key
from item_metadata import _is_blueprint, _normalized_ref
from .adapter import collection_items, _recipe


def sales_keys(snapshot, refs):
    """Translate a catalog ID to one unambiguous original inventory stack."""
    if not snapshot or not snapshot.verified_for_trading:
        return {}
    keys = {}
    for item in snapshot.items:
        if (item.source not in ('MiscItems', 'Recipes') or item.rank is not None
                or item.charges is not None or item.quantity <= 0):
            continue
        key = _normalized_ref(item.game_ref)
        if key in snapshot.collection_quantities and snapshot.collection_quantities[key] is None:
            continue
        keys[key] = None if key in keys else item.key
    return {ref: keys[_normalized_ref(ref)] for ref in refs
            if isinstance(ref, str) and ref.startswith('/Lotus/') and keys.get(_normalized_ref(ref))}


def _catalog(rows, metadata, cache_only, cancelled=None):
    from mod_localization import load_mod_russian

    # Prefer equipment records when those items are also ingredients. Only the
    # lookup key is normalized. Targets and recipe edges share the catalog ID.
    indexed, components = {}, {}
    for row in rows:
        if not row['ref'].startswith('/Lotus/'):
            continue  # Exclude offline guide-only placeholders.
        index = components if row['category'] == 'Components' else indexed
        index.setdefault(_normalized_ref(row['ref']), dict(row))
    parents = defaultdict(set)
    pending = list(indexed.items())
    for key, row in pending:
        recipe = row['recipe'] = _recipe(row.get('recipe'))
        if not recipe:
            continue
        for part in recipe['ingredients']:
            ref = part['id']
            if not ref.startswith('/Lotus/'):
                row['recipe'] = None
                break
            child = _normalized_ref(ref)
            parents[child].add(key)
            if child not in indexed:
                info = metadata.get(child, {})
                source = components.get(child, {})
                name = source.get('name') or info.get('name') or part.get('name') or ''
                if _is_blueprint(name, ref):
                    category = 'Recipes'
                    name = name or 'Blueprint'
                elif info.get('category') in ('Resources', 'Misc'):
                    category = 'Resources'
                elif info.get('category') in _SECTIONS:
                    category = info['category']
                else:
                    category = 'Components'
                # Missing metadata must not remove a requirement from the plan.
                indexed[child] = {**source, 'ref': source.get('ref', ref),
                                  'category': category, 'name': name or ref}
                pending.append((child, indexed[child]))
            part['id'] = indexed[child]['ref']
            if not catalog_image_key(indexed[child].get('image')) and part.get('image'):
                indexed[child]['image'] = part['image']
    # Older catalogs kept only weapon art. The metadata index may also have
    # selected a StoreItems wrapper without art over its exact asset record.
    missing = {}
    for key, row in indexed.items():
        if not catalog_image_key(row.get('image')):
            info = metadata.get(key, {})
            row['image'] = catalog_image_key(info.get('imageName'))
            if not row['image'] and key in parents:
                missing[key] = info.get('category')
    cached = cached_ingredient_art(missing)
    translations = load_mod_russian(indexed, cache_only=cache_only, cancelled=cancelled) if indexed else {}
    for key, row in indexed.items():
        if cached.get(key):
            row['image'], name, category = cached[key]
            if row['name'] == row['ref']:
                row['name'] = name
                if category in ('Misc', 'Resources'):
                    row['category'] = 'Resources'
        row['name_en'] = row.get('name_en') or row['name']
        ru = translations.get(key, {}).get('name_ru') or metadata.get(key, {}).get('name_ru')
        if ru:
            row['name_ru'] = ru
    # WFCD strips the parent from labels such as "Stock" and "Blueprint".
    for key, parent_keys in parents.items():
        row = indexed[key]
        if (len(parent_keys) != 1 or row['category'] not in ('Recipes', 'Components')
                or row['name'] not in PARTS):
            continue
        parent = indexed[next(iter(parent_keys))]
        label = PARTS[row['name']]
        row['name'] = row['name_en'] = parent['name_en'] + ' ' + row['name']
        if not row.get('name_ru') or row['name_ru'] == label:
            row['name_ru'] = (parent.get('name_ru') or parent['name_en']) + ' · ' + label
    return indexed


def collection_snapshot(engine, *, local_only=False, refresh=False, cancelled=None, farm_trade_flags=False):
    from item_database import load_database

    stale = []
    rows, failed = load_database(local_only=local_only, refresh=refresh, stale=stale,
                                 collection=True, cancelled=cancelled)
    if cancelled and cancelled.is_set():
        return {'cancelled': True}
    with engine.lock:
        metadata = getattr(engine, 'metadata', {})
    catalog = _catalog(rows, metadata, local_only or bool(failed or stale), cancelled)
    with engine.lock:
        snapshot = engine.snapshot
    quantities = {}
    if snapshot:
        for key, row in catalog.items():
            quantities[row['ref']] = collection_quantity(snapshot, row['category'], key)
    items = collection_items(catalog.values(), snapshot, quantities=quantities)
    if farm_trade_flags:
        # Positive evidence only. A missing flag never proves non-tradability.
        for item in items:
            if catalog[_normalized_ref(item['id'])].get('tradable') is True:
                item['tradable'] = True
    return {
        'items': items, 'failed': failed, 'stale': sorted(stale),
        'progress_known': bool(snapshot and snapshot.progress_known),
        'verified': bool(snapshot and snapshot.verified_for_trading),
        'synced': snapshot.synced_utc if snapshot else '',
        'fingerprint': snapshot.fingerprint if snapshot else '',
        'sales_keys': sales_keys(snapshot, quantities),
    }


def craft_details(engine, collection):
    """Reuse exact route identities. Only recipe inputs need extra IPC fields."""
    from features.farm_routes import project_routes
    from item_database import CACHE_DIR, _cached_category
    from relic_planner_v2.bridge import relic_snapshot

    items = collection['items']
    parts = {part['id'] for row in items if row.get('recipe') for part in row['recipe']['ingredients']}
    if not parts:
        return
    with engine.lock:
        catalog = engine.catalog
        world = getattr(engine, '_farm_world', None)
    # Relic valuations may be estimates. Only fresh single-unit seller quotes can fund purchases.
    relics = dict(relic_snapshot(engine), prices={})
    routes = project_routes(collection, rows=_cached_category(CACHE_DIR / 'Components.json') or (),
                            catalog=catalog, cache=engine.price_cache, world=world, relics=relics)
    index = {row['id']: row for row in routes['items'] if row['id'] in parts}
    for item in items:
        path = index.get(item['id'])
        if not path:
            continue
        price = path.get('price')
        if price and price.get('stale') is False:
            item['purchase'] = dict(unit=price['unit'], expires=price['expires'])
        sources = [s for s in path['sources'] if s.get('available') is not False and s.get('location')
                   and not s.get('hint') and (s.get('kind') == 'relic' or not s.get('detail'))
                   and s.get('chance') != 0]
        if sources:
            item['origins'] = [{k: s[k] for k in ('location', 'rotation', 'mission', 'chance', 'relic', 'expires')
                                if s.get(k) is not None and s[k] != ''} for s in sources]
