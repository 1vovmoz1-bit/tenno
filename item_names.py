"""Public item labels for display and search, independent of trade identity."""
import re

_CYRILLIC = re.compile('[А-Яа-яЁё]')
# Bare snake_case values are WFM slugs or untranslated keys. Keep them out
# of titles; the real slug is still available to the search layer.
_WIRE_NAME = re.compile(r'(?:[a-z0-9]+(?:_[a-z0-9]+)+|[A-Z0-9]+(?:_[A-Z0-9]+)+|[0-9a-fA-F]{24,64})')
_UNKNOWN_NAME = 'Неизвестный предмет'
_ALIAS_FIELDS = ('aliases', 'alias', 'search_alias', 'search_aliases')
_ID_FIELDS = ('slug', 'id', 'item_id', 'key', 'market_id', 'ref', 'gameRef', 'game_ref', 'uniqueName')


def public_title(value, identities=()):
    if not isinstance(value, str):
        return ''
    value = value.strip()
    if (not value or value == _UNKNOWN_NAME or value.startswith(('/', '\\')) or '://' in value or
            value in identities or _WIRE_NAME.fullmatch(value)):
        return ''
    return value


def localized_names(*records, fallback=_UNKNOWN_NAME):
    """Prefer explicit locale fields, then original labels from legacy records."""
    rows = [r if isinstance(r, dict) else vars(r) for r in records if isinstance(r, dict) or hasattr(r, '__dict__')]
    identities = {row[k] for row in rows for k in _ID_FIELDS if isinstance(row.get(k), str)}
    explicit = {'ru': [], 'en': []}
    inferred = {'ru': [], 'en': []}
    aliases = []
    for row in rows:
        locales = row.get('i18n')
        sources = [row]
        for language in explicit:
            locale = locales.get(language) if isinstance(locales, dict) else None
            candidates = [row.get('name_' + language)]
            if isinstance(locale, dict):
                candidates.append(locale.get('name'))
                sources.append(locale)
            for value in candidates:
                title = public_title(value, identities)
                if title:
                    explicit[language].append(title)
        for key in ('name', 'game_name'):
            title = public_title(row.get(key), identities)
            if title and title != fallback:
                inferred['ru' if _CYRILLIC.search(title) else 'en'].append(title)
        for source in sources:
            for field in _ALIAS_FIELDS:
                values = source.get(field)
                for value in values if isinstance(values, (list, tuple)) else (values,):
                    if isinstance(value, str) and value.strip():
                        aliases.append(value.strip())

    # A Latin-script name explicitly supplied for RU is valid. Do not invent
    # a second translation merely because its display field contains no Cyrillic.
    tagged = set(explicit['ru'] + explicit['en'])
    names = {lang: explicit[lang] + [n for n in inferred[lang] if n not in tagged] for lang in explicit}
    ru = next(iter(names['ru']), '')
    en = next(iter(names['en']), '')
    alternatives = dict.fromkeys([*names['ru'], *names['en'], *aliases])
    alternatives.pop(ru, None)
    alternatives.pop(en, None)
    return {'name': ru or en or fallback, 'name_ru': ru, 'name_en': en, 'aliases': list(alternatives)}


def apply_names(item, *records, detail=None):
    """Keep existing labels ahead of supplementary full-card names in each locale."""
    names = localized_names(*records, item, detail, fallback='')
    item.name, item.name_ru, item.name_en = names['name'], names['name_ru'], names['name_en']
    item.aliases = names['aliases']
