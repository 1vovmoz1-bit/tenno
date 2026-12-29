"""Read-only projection of supplied catalog rows and a sanitized inventory snapshot."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import TYPE_CHECKING

from item_database import catalog_image_key, with_progress
from item_metadata import _normalized_ref

if TYPE_CHECKING:
    from core import Snapshot


_MASTERY_CATEGORIES = {
    'Warframes', 'Primary', 'Secondary', 'Melee', 'Arch-Gun',
    'Arch-Melee', 'Archwing', 'SentinelWeapons',
}


def _kind(row):
    # Explicit kind wins. Only use unambiguous source categories as defaults.
    if 'kind' in row:
        return row['kind']
    if row['category'] == 'Recipes':
        return 'blueprint'
    if row['category'] in ('Resources', 'Components', 'Fish', 'Ores', 'Gems'):
        return 'component'
    return 'item'


def _quantity(value, minimum=0):
    # Quantities cross the JSON boundary into JavaScript.
    return value if type(value) is int and minimum <= value <= 2**53 - 1 else None


def _labels(row):
    labels = {}
    if image := catalog_image_key(row.get('image')):
        labels['image'] = image
    for key in ('name', 'name_ru', 'name_en', 'search_alias', 'search_aliases', 'aliases'):
        value = row.get(key)
        if isinstance(value, str) and value.strip():
            labels[key] = value.strip()
        elif key in ('search_alias', 'search_aliases', 'aliases') and isinstance(value, (list, tuple)):
            labels[key] = [alias.strip() for alias in value if isinstance(alias, str) and alias.strip()]
    return labels


def _recipe(raw):
    if not isinstance(raw, Mapping) or not isinstance(raw.get('ingredients'), list):
        return None
    output = _quantity(raw.get('output', 1), minimum=1)
    if output is None:
        return None
    ingredients = []
    for part in raw['ingredients']:
        if not isinstance(part, Mapping):
            return None
        ref = part.get('id')
        quantity = _quantity(part.get('quantity'), minimum=1)
        if not isinstance(ref, str) or not ref.strip() or quantity is None:
            return None  # Dropping one requirement would understate the craft cost.
        ingredients.append({'id': ref, 'quantity': quantity, **_labels(part)})
    return {
        'ingredients': ingredients, 'output': output,
        'credits': _quantity(raw.get('credits')), 'seconds': _quantity(raw.get('seconds')),
    }


def _mastery(row, kind, normalized_ref, snapshot):
    if (kind == 'item' and row['category'] in _MASTERY_CATEGORIES and snapshot
            and snapshot.progress_known and normalized_ref in snapshot.progress_xp):
        # Reuse the encyclopedia's rank thresholds, including maxLevel 40.
        progress, _ = with_progress((row,), snapshot)
        if _quantity(progress[0]['xp']) is not None:
            status = 'mastered' if progress[0]['mastered'] else 'unmastered'
            return {'status': status, 'source': 'XPInfo'}
    return {'status': 'unknown', 'source': None}


def collection_items(rows: Iterable[Mapping], snapshot: Snapshot | None = None, *,
                     quantities: Mapping[str, int] | None = None) -> list[dict]:
    """Keep catalog refs unchanged. Only the optional exact-ref map supplies stock.

    Snapshot equipment membership confirms presence, even when counts are unknown.
    Snapshot.items contains quantities available for trade, not collection totals.
    """
    result = []
    for row in rows:
        if not isinstance(row, Mapping) or not all(
                isinstance(row.get(key), str) and row[key].strip()
                for key in ('ref', 'category')):
            continue
        labels = _labels(row)
        name = labels.get('name') or labels.get('name_ru') or labels.get('name_en')
        if not name:
            continue
        ref = row['ref']
        normalized_ref = _normalized_ref(ref)
        kind = _kind(row)
        if kind not in ('item', 'blueprint', 'component'):
            continue
        quantity = _quantity(quantities.get(ref)) if quantities is not None else None
        owned = None
        if quantity is not None:
            owned = quantity > 0
        elif kind == 'item' and snapshot and normalized_ref in snapshot.owned_equipment:
            owned = True
        result.append({
            'id': ref, **labels, 'name': name, 'kind': kind, 'category': row['category'],
            'quantity': quantity, 'owned': owned, 'recipe': _recipe(row.get('recipe')),
            'mastery': _mastery(row, kind, normalized_ref, snapshot),
        })
    return result
