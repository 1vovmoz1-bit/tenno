"""Exact-id equipment, rank and inventory evidence shared by read-only projections."""
from functools import lru_cache
import json
from pathlib import Path

from item_metadata import _normalized_ref


EQUIPMENT_SECTIONS = {
    'Warframes': 'Suits', 'Primary': 'LongGuns', 'Secondary': 'Pistols',
    'Melee': 'Melee', 'Arch-Gun': 'SpaceGuns', 'Arch-Melee': 'SpaceMelee',
    'Archwing': 'SpaceSuits', 'SentinelWeapons': 'SentinelWeapons',
}
COLLECTION_SECTIONS = {
    **EQUIPMENT_SECTIONS, 'Recipes': 'Recipes', 'Components': 'MiscItems',
    'Resources': 'MiscItems', 'Fish': 'MiscItems', 'Ores': 'MiscItems', 'Gems': 'MiscItems',
}


@lru_cache(maxsize=1)
def export_index():
    path = Path(__file__).parent / 'features' / 'build_completeness' / 'compatibility.json'
    return json.loads(path.read_text(encoding='utf-8'))


def _valid_cap(value):
    return value if type(value) is int and 30 <= value <= 40 else None


def _export_cap(category, ref):
    record = export_index()['equipment'].get(_normalized_ref(ref))
    return _valid_cap(record[1]) if record and record[0] == EQUIPMENT_SECTIONS.get(category) else None


def source_cap(category, item):
    # WFCD omits the standard cap and supplies maxLevelCap on rank-40 gear.
    for field in ('maxLevelCap', 'maxLevel'):
        if field in item:
            return _valid_cap(item[field]) or _export_cap(category, item['uniqueName'])
    return _export_cap(category, item['uniqueName']) or 30


def legacy_cap(category, row):
    # An old compact cache wrote 30 even when the source explicitly said 40.
    # Without a verified export match only a preserved non-standard cap is evidence.
    old = _valid_cap(row.get('maxLevel'))
    return _export_cap(category, row['ref']) or (old if old and old > 30 else None)


def collection_quantity(snapshot, category, key):
    if snapshot is None:
        return None
    covered = COLLECTION_SECTIONS.get(category) in getattr(snapshot, 'collection_sections', ())
    return getattr(snapshot, 'collection_quantities', {}).get(key, 0 if covered else None)


def mastery_evidence(row, snapshot, key):
    if row['category'] not in EQUIPMENT_SECTIONS or not (snapshot and snapshot.progress_known):
        return None, None
    xp = snapshot.progress_xp.get(key)
    if type(xp) is not int or not 0 <= xp <= 100_000_000:
        return None, None
    cap = _valid_cap(row.get('maxLevelCap', row.get('maxLevel')))
    if cap is None:
        return None, xp
    factor = 1000 if row['category'] in ('Warframes', 'Archwing') else 500
    return xp >= factor * cap ** 2, xp
