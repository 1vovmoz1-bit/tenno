"""Local stock evidence for the planner and the four visible reward slots."""
from item_metadata import _normalized_ref
from prime_sets import _indexes


def reward_context(engine, slugs, *, equipment=False):
    with engine.lock:
        catalog, snapshot = engine.catalog, engine.snapshot
        items = tuple(engine.items)
        sets = getattr(engine, '_prime_sets', None)
    if not snapshot or not snapshot.verified_for_trading or not slugs:
        return {}
    records, roots = _indexes(catalog)
    counts, sections = getattr(snapshot, 'collection_quantities', {}), getattr(snapshot, 'collection_sections', ())
    stock = {}
    for item in items:
        if item.slug and item.market_id and item.quantity > 0:
            key = item.slug, item.market_id
            stock[key] = stock.get(key, 0) + item.quantity

    def quantity(row):
        ref = row.get('gameRef') or row.get('game_ref')
        if isinstance(ref, str) and ref.startswith('/Lotus/'):
            key = _normalized_ref(ref)
            if key in counts:
                return counts[key]
        return stock.get((row['slug'], row['id']))

    result = {row['slug']: {'owned': quantity(row), 'ref': _normalized_ref(row.get('gameRef') or '')} for row in records.values() if row['slug'] in slugs}
    parents = {}
    for root in roots.values() if sets else ():
        group = sets._known(root, records)
        if not group or not any(p['slug'] in result for p in group['parts']):
            continue
        parts = group['parts']
        amounts = []
        for part in parts:
            n = quantity(part)
            # Prime components live in MiscItems and Recipes. Only infer
            # absence when both complete sections and an exact ref exist.
            ref = part.get('game_ref') or ''
            if (n is None and ref.startswith('/Lotus/') and _normalized_ref(ref) not in counts
                    and {'MiscItems', 'Recipes'}.issubset(sections)):
                n = 0
            amounts.append(n)
        total = sum(p['quantity'] for p in parts)
        have = None if None in amounts else sum(min(n, p['quantity']) for n, p in zip(amounts, parts))
        for part, n in zip(parts, amounts):
            slug = part['slug']
            if slug not in result:
                continue
            if slug in parents:
                parents[slug] = None  # Ambiguous parent, no set advice.
                continue
            parents[slug] = dict(owned=n, need=part['quantity'], have=have, total=total,
                                 group=root['slug'], title=group.get('name_en') or '')
    for slug, parent in parents.items():
        if parent:
            result[slug].update(parent)
    if equipment and parents:
        from features.collection_crafting.projection import collection_snapshot
        by_name = {}
        for item in collection_snapshot(engine, local_only=True)['items']:
            if item['kind'] != 'item':
                continue
            name = (item.get('name_en') or item.get('name') or '').casefold()
            by_name[name] = item if name not in by_name else None
        for row in result.values():
            title = row.get('title', '').casefold()
            item = by_name.get(title[:-4]) if title.endswith(' set') else None
            if item:
                row.update(equipment=item['id'], built=item['owned'], mastery=item['mastery']['status'])
    with engine.lock:
        return result if engine.snapshot is snapshot and engine.catalog is catalog else {}
