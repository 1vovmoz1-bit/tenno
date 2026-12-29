"""Display-only verified artwork candidates for the inventory.

WFCD Recipes/Components often reuse a schematic. Prefer the matching WFM
thumbnail or an exact WFCD parent image; never change trade identities.
"""
from __future__ import annotations

import re

from categories import item_category
from item_metadata import _normalized_ref
from market_media import market_image_key
from media_keys import validated_name

_IMAGE_ENDINGS = ('.png', '.jpg', '.jpeg', '.webp')
_PARENT_CATEGORIES = frozenset({
    'Warframes', 'Primary', 'Secondary', 'Melee', 'Arch-Gun',
    'Arch-Melee', 'Archwing', 'Pets', 'Sentinels', 'SentinelWeapons',
    'Resources', 'Gear', 'Fish', 'Skins', 'Misc',
})
_PART_SUFFIX = re.compile(
    r'(?:\s+|\s*[:·()]\s*)(?:blueprint|chassis|systems|neuroptics|helmet|'
    r'barrel|receiver|stock|handle|blade|черт[её]ж)'
    r'\s*\)?$', re.IGNORECASE,
)


def _key(value):
    if not isinstance(value, str):
        return None
    value = value.strip()
    return value if value.lower().endswith(_IMAGE_ENDINGS) and validated_name(value) else None


def _name(value):
    return re.sub(r'\s+', ' ', value.strip()).casefold() if isinstance(value, str) else ''


def _parent_name(value):
    """Remove one unambiguous recipe/component suffix, never guess a product ID."""
    original = _name(value)
    stem = _PART_SUFFIX.sub('', original).strip(' (:·)')
    return stem if stem != original else ''


def build_parent_art_index(metadata):
    """Build once per WFCD refresh, not once per inventory item."""
    found = {}
    ambiguous = set()
    for record in metadata.values():
        mod = record.get('category') == 'Mods'
        if not mod and record.get('category') not in _PARENT_CATEGORIES:
            continue
        name, image = _name(record.get('name')), _key(record.get('imageName'))
        if not name or not image:
            continue
        if mod:
            # Separate namespace: only artwork may be shared across mod variants.
            name = ('Mods', name)
        if name in found and found[name] != image:
            ambiguous.add(name)
        else:
            found[name] = image
    for name in ambiguous:
        found.pop(name, None)
    return found


def mod_display_metadata(item, catalog_row, art_index):
    """Only use a bound WFM item for missing visual fields, never for stats."""
    row = catalog_row or {}
    ref = row.get('gameRef')
    if (not item.market_id or item.market_id != row.get('id') or not isinstance(ref, str)
            or not ref or _normalized_ref(ref) != _normalized_ref(item.game_ref)):
        return {}
    tags = row.get('tags')
    if not isinstance(tags, list) or 'mod' not in tags:
        return {}
    visual = {}
    rarities = [r for r in ('common', 'uncommon', 'rare', 'legendary') if r in tags]
    if len(rarities) == 1:
        visual['rarity'] = rarities[0].title()
    if 'warframe' in tags:
        visual['type'] = 'Warframe Mod'
    locales = row.get('i18n')
    en = locales.get('en') if isinstance(locales, dict) else None
    if isinstance(en, dict):
        visual['imageName'] = art_index.get(('Mods', _name(en.get('name'))))
    return visual


def inventory_art_candidates(item, metadata_record, catalog_row, parent_index):
    """Safe ordered CDN keys. A failed image may try the next known source."""
    metadata_record = metadata_record or {}
    result = []

    def add(value):
        value = _key(value)
        if value and value not in result:
            result.append(value)

    # WFM mod icons are complete, localized cards with baked-in frames.
    # Never use them as illustrations, even when the clean CDN image fails.
    if item_category(item) in ('mods', 'requiem'):
        image = _key(metadata_record.get('imageName'))
        return [image] if image and not image.lower().startswith('wfm/') else []

    market_key = market_image_key(catalog_row)
    direct_key = metadata_record.get('imageName')
    related_key = metadata_record.get('parentImageName')
    recipe = item.source == 'Recipes' or metadata_record.get('category') == 'Components'
    parent = None
    if recipe:
        for label in (item.game_name, metadata_record.get('name'), item.name):
            parent = parent_index.get(_parent_name(label))
            if parent:
                break

    if recipe:
        # A real item image must outrank the generic technical recipe diagram.
        add(market_key)
        add(parent)
        add(related_key)
        add(direct_key)
    elif item.source in ('MiscItems', 'SpecialItems', 'Consumables',
                         'FusionTreasures', 'EmailItems', 'CrewShipRawSalvage'):
        # WFM often has a specific product icon where WFCD offers shared art.
        add(market_key)
        add(direct_key)
        add(related_key)
    else:
        add(direct_key)
        add(market_key)
        add(related_key)
    return result
