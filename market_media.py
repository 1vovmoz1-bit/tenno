"""Read-only, validated WFM v2 item image fallback when WFCD lacks an icon.

The v2 item catalogue supplies i18n.en.icon/thumb paths under the public WFM
static-assets CDN. This module never fetches private data or guesses item IDs.
"""
from __future__ import annotations
from media_keys import validated_name


def market_image_key(item: dict, *, fields=('icon','thumb')) -> str | None:
    if not isinstance(item,dict):
        return None
    i18n=item.get('i18n') or {}
    if not isinstance(i18n,dict):
        return None
    for lang in ('en','ru'):
        localized=i18n.get(lang) or {}
        if not isinstance(localized,dict):
            continue
        for field in fields:
            value=localized.get(field)
            if isinstance(value,str):
                # WFM may prefix a path with ONE slash; multiple slashes are
                # scheme-relative URLs and must never be accepted.
                if value.startswith('//'):
                    continue
                clean=value[1:] if value.startswith('/') else value
                if clean.startswith('static/assets/'):
                    clean=clean[len('static/assets/'):]
                if validated_name(clean) and clean.lower().endswith(('.png','.jpg','.jpeg','.webp')):
                    return 'wfm/'+clean
    return None


def market_media(item: dict) -> dict:
    image=market_image_key(item)
    if not image:
        return {}
    sub_icon=market_image_key(item,fields=('subIcon',))
    i18n=item.get('i18n') or {}
    en=i18n.get('en') or {}
    if not isinstance(en,dict):
        en={}
    tags=item.get('tags') or []
    norm_tags={str(t).casefold() for t in tags}
    blueprint=('blueprint' in str(item.get('slug','')).casefold() or
               bool(norm_tags.intersection({'component','warframe_part','warframe_part_blueprint'})))
    mod=('mod' in norm_tags or 'mods' in norm_tags or 'modification' in norm_tags)
    return {'category':'Components' if blueprint else 'Mods' if mod else 'Misc',
            # Prefer the original blueprint/component image when WFM exposes it.
            'imageName': image,
            'parentImageName': None,
            'subIconName': sub_icon if blueprint else None,
            'description':str(en.get('description') or '')[:600],
            'artLabel':'Иллюстрация из Warframe Market'}
