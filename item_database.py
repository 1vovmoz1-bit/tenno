"""Read-only, public WFCD encyclopedia. Never submit an order from a database row."""
from __future__ import annotations

from collections import OrderedDict
from threading import Lock
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import hashlib
import os
from pathlib import Path
from urllib.parse import quote
import re
import time
from tempfile import NamedTemporaryFile
from urllib.request import Request, urlopen

from item_metadata import ROOT_URL, WFCD_SOURCE_SLOTS, _normalized_ref
from media_keys import validated_name
from resource_guide import FISH, MINERALS, guide_for
from catalog_equipment import (EQUIPMENT_SECTIONS, collection_quantity, legacy_cap,
                               mastery_evidence, source_cap)
from catalog_combat import FRAMES, WEAPONS, combat_profile
from catalog_sources_ru import PARTS, source_ru
from relic_contents import relic_name_ru

CATEGORIES = ('Warframes', 'Primary', 'Secondary', 'Melee', 'Arch-Gun',
              'Arch-Melee', 'Archwing', 'SentinelWeapons', 'Fish', 'Resources')
CACHE_DIR = Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'TennoTrade' / 'encyclopedia'
TTL = 7 * 86400
MAX_SOURCE = 18_000_000
MAX_CACHE = 4_000_000
# Multiple readers can open the same old cache while offline. Try its automatic
# schema upgrade once per ten minutes; an explicit refresh always gets a chance.
_UPGRADE_RETRY = OrderedDict()
_UPGRADE_LOCK = Lock()


def _try_upgrade(file):
    now = time.monotonic()
    with _UPGRADE_LOCK:
        if now < _UPGRADE_RETRY.get(file, 0):
            return False
        _UPGRADE_RETRY[file] = now + 600
        _UPGRADE_RETRY.move_to_end(file)
        if len(_UPGRADE_RETRY) > 128:
            _UPGRADE_RETRY.popitem(last=False)
        return True


def _str(value, size=180):
    return value.strip()[:size] if isinstance(value, str) else ''


def catalog_image_key(value):
    """Only direct WFCD keys accepted by the existing catalogImage handler."""
    key = validated_name(value)
    if (key and '..' not in key and not key.lower().startswith('wfm/')
            and key.lower().endswith(('.png', '.jpg', '.jpeg', '.webp'))):
        return key
    return ''


def _locations(drops):
    result = []
    for drop in drops if isinstance(drops, list) else ():
        if not isinstance(drop, dict):
            continue
        location = _str(drop.get('location'), 110)
        # One relic can have four refinement rows for the same reward.
        match = re.fullmatch(r'(Lith|Meso|Neo|Axi|Requiem) (\w+) Relic(?: \(\w+\))?', location)
        if match:
            location = 'Реликвия ' + relic_name_ru(match[1], match[2])
        location = location.replace(', Rotation ', ', ротация ')
        if location and location not in result:
            result.append(location)
        if len(result) == 3:
            break
    return result


def _parts(item):
    parts = item.get('components')
    return [v for v in parts[:24] if isinstance(v, dict)] if isinstance(parts, list) else []


def _build_recipe(item):
    """Keep the complete WFCD bill of materials, or no formula at all."""
    parts = item.get('components')
    if (not isinstance(parts, list) or not 1 <= len(parts) <= 64
            or item.get('consumeOnBuild') is False):
        return None  # The planner cannot charge a reusable blueprint per batch.
    ingredients = []
    for part in parts:
        ref = part.get('uniqueName') if isinstance(part, dict) else None
        if not isinstance(ref, str) or not ref.startswith('/Lotus/') or len(ref) > 512:
            return None
        count = part.get('itemCount')
        if type(count) is not int or not 0 < count <= 10**9:
            return None
        ingredient = {'id': ref, 'quantity': count}
        if name := _str(part.get('name')):
            ingredient['name'] = name
        if image := catalog_image_key(part.get('imageName')):
            ingredient['image'] = image
        ingredients.append(ingredient)
    output = item.get('buildQuantity', 1)
    if type(output) is not int or not 0 < output <= 10**9:
        return None
    result = {'ingredients': ingredients, 'output': output}
    for key, field in (('credits', 'buildPrice'), ('seconds', 'buildTime')):
        value = item.get(field)
        if type(value) is int and 0 <= value <= 10**9:
            result[key] = value
    return result


def _acquisition(item):
    lines = _locations(item.get('drops'))
    for part in _parts(item):
        lines.extend(_locations(part.get('drops')))
    hints = []
    tags = item.get('tags')
    if isinstance(tags, list):
        for tag, title in [('Kuva Lich', 'Лич Кувы'), ('Technocyte Coda', 'Техноцит Кода'),
                           ('Baro', 'Баро Ки’Тиир'), ('Syndicate', 'Синдикаты'),
                           ('Invasion Reward', 'Награда за вторжение')]:
            if tag in tags:
                hints.append(title)
    if any('/ClanTech/' in _str(v.get('uniqueName')) for v in _parts(item)):
        hints.append('Исследование в додзё клана')
    if lines:
        hints.append(' · '.join(dict.fromkeys(lines))[:320])
    # Blueprint cost alone does not distinguish the market from dojo research.
    cost = item.get('bpCost')
    if type(cost) is int and cost > 0:
        hints.append('Чертёж — ' + f'{cost:,}'.replace(',', ' ') + ' кр.')
    market = item.get('marketCost')
    if not hints and type(market) is int and market > 0:
        hints.append(f'Магазин — {market} пл.')
    if not hints and len(_parts(item)) > 1 and item.get('buildPrice'):
        hints.append('Сборка в кузнице')
    return '\n'.join(hints)


def _component_sources(rows):
    parts = {}
    for part in rows:
        key = _normalized_ref(part['ref'])
        locations = part.get('locations')
        if locations and isinstance(locations, list) and all(isinstance(v, str) for v in locations):
            parts[key] = PARTS.get(part['name'], part['name']) + ' — ' + ', '.join(map(source_ru, locations))
    return parts


def _merge_sources(rows, components):
    index = _component_sources(components)
    for row in rows:
        keys = row.pop('_component_refs', [])
        lines = list(dict.fromkeys(index[key] for key in keys if isinstance(key, str) and key in index))
        hint = source_ru(row.get('acquisition') or '')
        # A stale pre-join cache can still be opened offline.
        if hint.startswith(('Точный способ получения не указан', 'Prime: чертежи и части')):
            hint = ''
        if lines:
            if hint.startswith(('Сборка в кузнице', 'Магазин —')):
                hint = ''
            hint = '\n'.join(filter(None, [hint, *lines[:6]]))
        row['acquisition'] = hint


def compact(category, items):
    result = []
    seen = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        ref, name = item.get('uniqueName'), _str(item.get('name'))
        if not isinstance(ref, str) or not ref.startswith('/Lotus/') or not name:
            continue
        if category == 'Components':
            locations = _locations(item.get('drops'))
            result.append({'ref': ref, 'category': category, 'name': name, 'locations': locations,
                           'image': catalog_image_key(item.get('imageName')),
                           'recipe': _build_recipe(item)})
            continue
        guide = guide_for(category, name) if category in ('Fish', 'Resources') else None
        if category in ('Fish', 'Resources') and guide is None:
            # Fish.json also contains size variants, boots and seasonal clutter;
            # Resources.json contains hundreds of unrelated crafting materials.
            continue
        if guide is None and item.get('masterable') is False:
            continue
        key = name.casefold() if guide else _normalized_ref(ref)
        if key in seen:
            continue
        seen.add(key)
        description = _str(item.get('description'), 420)
        if guide:
            # The WFCD mineral description may repeat an unstructured location.
            description = description.split('\n\nLocation:')[0].strip()
        info = {
            'ref': ref, 'name': name,
            'category': guide['guide_category'] if guide else category,
            'image': catalog_image_key(item.get('imageName')),
            'prime': item.get('isPrime') is True or bool(re.search(r'\bPrime\b', name)),
            'description': description,
            'acquisition': (guide['zone'] + ' · ' + guide['habitat']) if guide else _acquisition(item),
            'wiki': 'https://wiki.warframe.com/w/Special:Search?search=' + quote(name, safe=''),
            'masteryReq': item.get('masteryReq') if not guide and type(item.get('masteryReq')) is int else None,
            'maxLevelCap': source_cap(category, item) if not guide else None,
            'criticalChance': item.get('criticalChance') if not guide and type(item.get('criticalChance')) in (int, float) else None,
            'criticalMultiplier': item.get('criticalMultiplier') if not guide and type(item.get('criticalMultiplier')) in (int, float) else None,
            'statusChance': item.get('procChance') if not guide and type(item.get('procChance')) in (int, float) else None,
            'tradable': item.get('tradable') is True,
        }
        if not guide:
            info['combat'] = combat_profile(category, item)
            info['recipe'] = _build_recipe(item)
            info['_component_refs'] = [_normalized_ref(v['uniqueName']) for v in _parts(item)
                                  if isinstance(v.get('uniqueName'), str) and v['uniqueName'].startswith('/Lotus/')]
        if guide:
            info.update(guide)
        result.append(info)
    return result


def _cached_category(file, *, ref_key='ref'):
    try:
        if file.stat().st_size > MAX_CACHE:
            return None
        rows = json.loads(file.read_text(encoding='utf-8'))
        if isinstance(rows, list) and rows and all(
                isinstance(row, dict) and all(isinstance(row.get(key), str) and row[key]
                for key in (ref_key, 'category', 'name')) for row in rows):
            return rows
    except (OSError, UnicodeError, ValueError):
        pass
    return None


def cached_ingredient_art(refs):
    """Resolve missing art in existing WFCD files without triggering refresh."""
    from item_metadata import DATA_DIR
    categories = {'Components', 'Resources', 'Misc'}
    wanted = set(refs.values())
    matches = {}
    for category in wanted if wanted <= categories else categories:
        path = DATA_DIR / (category + '.json')
        for record in _cached_category(path, ref_key='uniqueName') or ():
            key = _normalized_ref(record['uniqueName'])
            if key not in refs or not (image := catalog_image_key(record.get('imageName'))):
                continue
            entry = (image, record['name'], category)
            if matches.setdefault(key, entry) != entry:
                matches[key] = None  # Do not resolve conflicting wrapper IDs by file order.
    return matches


def _read_category(category, directory, refresh=False, local_only=False, stale=None, cancelled=None):
    if cancelled and cancelled.is_set():
        return []
    file = directory / (category + '.json')
    previous = _cached_category(file)
    legacy = (previous and category not in ('Fish', 'Resources')
              and ('recipe' not in previous[0] or
                   category != 'Components' and '_component_refs' not in previous[0] or
                   category in (WEAPONS | FRAMES) and 'combat' not in previous[0]))
    if previous and category in EQUIPMENT_SECTIONS:
        for row in previous:
            if 'maxLevelCap' not in row:
                legacy = True
                row['maxLevelCap'] = legacy_cap(category, row)
                row.pop('maxLevel', None)
    if previous is not None and not legacy and not refresh and time.time() - file.stat().st_mtime < TTL:
        return previous
    if local_only or (legacy and not refresh and not _try_upgrade(file)):
        if previous is None:
            raise FileNotFoundError(category)
        if stale is not None:
            stale.append(category)
        return previous
    try:
        req = Request(ROOT_URL + category + '.json', headers={'User-Agent':'TENNO-TRADE/0.6.5','Accept':'application/json'})
        with WFCD_SOURCE_SLOTS:
            if cancelled and cancelled.is_set():
                return []
            with urlopen(req, timeout=30) as response:
                raw = response.read(MAX_SOURCE + 1)
            if len(raw) > MAX_SOURCE:
                raise ValueError('WFCD response exceeds size limit')
            parsed = json.loads(raw)
            del raw
            if not isinstance(parsed, list) or not parsed:
                raise ValueError('Empty WFCD category')
            rows = compact(category, parsed)
            if not rows:
                raise ValueError('No valid WFCD items')
            del parsed
        directory.mkdir(parents=True, exist_ok=True)
        stream = NamedTemporaryFile(dir=directory, suffix='.tmp', delete=False,
                                    mode='w', encoding='utf-8')
        tmp = Path(stream.name)
        try:
            with stream:
                json.dump(rows, stream, ensure_ascii=False, separators=(',', ':'))
            os.replace(tmp, file)
        finally:
            tmp.unlink(missing_ok=True)
        return rows
    except (OSError, TimeoutError, ValueError, UnicodeError):
        if previous is not None:
            if stale is not None:
                stale.append(category)
            return previous
        raise


def load_database(directory=CACHE_DIR, refresh=False, *, local_only=False, stale=None, collection=False, cancelled=None):
    all_rows, failed, components = [], [], []
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix='tenno-encyclopedia') as workers:
        jobs = {workers.submit(_read_category, cat, directory, refresh, local_only, stale, cancelled):cat
                for cat in (*CATEGORIES, 'Components')}
        for job in as_completed(jobs):
            try:
                if jobs[job] == 'Components':
                    components = job.result()
                else:
                    all_rows.extend(job.result())
            except Exception:
                failed.append(jobs[job])
    _merge_sources(all_rows, components)
    if collection:
        for row in all_rows:
            row.pop('combat', None)  # Detail-only: never enlarge the collection payload.
        all_rows.extend(components)
    else:
        for row in all_rows:
            row.pop('recipe', None)
    # The shipped reference is independently usable on a first, offline launch.
    # Preserve canonical IDs and media from WFCD whenever those records exist.
    guides = {**FISH, **MINERALS}
    present = set()
    for row in all_rows:
        key = row['name'].casefold()
        guide = guides.get(key)
        if guide and row['category'] == guide['guide_category']:
            row.update(guide)
            present.add(key)
    for key in sorted(guides.keys() - present):
        guide = guides[key]
        all_rows.append({**guide, 'category': guide['guide_category'], 'ref': 'guide:' + key,
                         'wiki': 'https://wiki.warframe.com/w/Special:Search?search=' + quote(guide['name']),
                         'masteryReq': None, 'criticalChance': None, 'criticalMultiplier': None, 'statusChance': None})
    all_rows.sort(key=lambda r:(r['category'],r['name'].casefold()))
    return all_rows, sorted(failed)


def market_links(rows, market_catalog):
    """Exact verified WFM catalog name only; never a speculative slug."""
    names = {}
    for entry in market_catalog:
        if not isinstance(entry, dict) or entry.get('tradable') is False:
            continue
        i18n = entry.get('i18n')
        en = i18n.get('en') if isinstance(i18n, dict) else None
        name = _str(en.get('name') if isinstance(en, dict) else '', 180)
        slug = _str(entry.get('slug'), 180)
        if not name or not slug or not re.fullmatch(r'[a-z0-9_]+', slug):
            continue
        names.setdefault(name.casefold(), set()).add(slug)
    result=[]
    for row in rows:
        names_to_check = [row['name']] if row.get('tradable') else []
        if row.get('prime'):
            names_to_check.append(row['name'] + ' Set')
        match=set().union(*(names.get(key.casefold(), set()) for key in names_to_check)) if names_to_check else set()
        result.append({**row, 'market': 'https://warframe.market/items/'+next(iter(match)) if len(match)==1 else ''})
    return result


def with_progress(rows, snapshot):
    known = bool(snapshot and snapshot.progress_known)
    result = []
    for row in rows:
        owned = mastered = xp = None
        if row['category'] in EQUIPMENT_SECTIONS:
            key = _normalized_ref(row['ref'])
            mastered, xp = mastery_evidence(row, snapshot, key)
            quantity = collection_quantity(snapshot, row['category'], key)
            if quantity is not None:
                owned = quantity > 0
            elif snapshot and key in snapshot.owned_equipment:
                owned = True
        result.append({**row, 'owned': owned, 'mastered': mastered, 'xp': xp,
                       'maxLevel': row.get('maxLevelCap', row.get('maxLevel'))})
    return result, known


DATABASE_PAGE_SIZE = 72
_CARD_FIELDS = ('ref', 'category', 'name', 'name_ru', 'search_alias', 'image', 'prime',
                'masteryReq', 'mastered', 'owned')
_SEARCH_FIELDS = ('name', 'name_ru', 'search_alias', 'zone', 'habitat')


def _fold(value):
    return value.strip().casefold().replace('ё', 'е') if isinstance(value, str) else ''


def database_query(args):
    """Validate before opening the WFCD catalog, including on a cold start."""
    category = args.get('category', 'all')
    progress = args.get('progress', 'all')
    page = args.get('page', 0)
    keyword = args.get('keyword', '')
    if (category not in ('all', *CATEGORIES, 'Ores', 'Gems') or
            progress not in ('all', 'owned', 'mastered', 'missing') or
            type(page) is not int or not 0 <= page <= 2**31 - 1 or
            not isinstance(keyword, str) or len(keyword) > 1024):
        raise ValueError('Некорректные параметры страницы базы предметов')
    return category, progress, page, _fold(keyword)


class DatabaseView:
    """One open database screen. Reuse its rows without reloading WFCD on every keystroke."""
    def __init__(self, revision, rows, failed, stale, snapshot):
        self.revision = revision
        self.rows, known = with_progress(rows, snapshot)
        self.summary = dict(revision=revision, failed=failed, stale=sorted(stale),
                            synced=snapshot.synced_utc if snapshot else '', progress_known=known,
                            count=len(rows), owned_count=sum(r['owned'] is True for r in self.rows),
                            mastered_count=sum(r['mastered'] is True for r in self.rows))

    def detail(self, ref):
        for row in self.rows:
            if row['ref'] == ref:
                return {'detail': row}
        raise ValueError('Предмет отсутствует в справочнике')

    def page(self, category, progress, page, keyword):
        matches = []
        for row in self.rows:
            if category != 'all' and category != row['category']:
                continue
            if (progress == 'owned' and row['owned'] is not True or
                    progress == 'mastered' and row['mastered'] is not True or
                    progress == 'missing' and row['mastered'] is not False):
                continue
            if keyword and not any(keyword in _fold(row.get(field)) for field in _SEARCH_FIELDS):
                continue
            matches.append(row)
        page = min(page, max(0, (len(matches) - 1) // DATABASE_PAGE_SIZE))
        start = page * DATABASE_PAGE_SIZE
        cards = [{key: row[key] for key in _CARD_FIELDS if key in row}
                 for row in matches[start:start + DATABASE_PAGE_SIZE]]
        return dict(self.summary, items=cards, total=len(matches), page=page, page_size=DATABASE_PAGE_SIZE)


# Public guide-window wire contract. The main database keeps personal mastery
# and owned state; those fields are never constructed for this projection.
GUIDE_FIELDS = ('category','name','name_ru','search_alias','ref','zone','habitat','phase','bait',
               'equipment','rarity','refinement','image','description','acquisition','wiki','guide_source','market')


def extend_guide_market(rows, market, translations):
    """Keep richer guide cards for gear and relics, then add public products."""
    from item_names import localized_names
    by_ref = {_normalized_ref(row['ref']): row for row in rows if row['ref'].startswith('/Lotus/')}
    by_name = {}
    for row in rows:
        key = (row.get('name_en') or row['name']).casefold()
        by_name.setdefault(key, []).append(row)
    relics = {row['name'].casefold() + ' relic' for row in rows if row['category'] == 'Relics'}
    added, products, slugs_by_name = {}, {}, {}
    for entry in market:
        if not isinstance(entry, dict) or entry.get('tradable') is False or not _str(entry.get('id')):
            continue
        slug = entry.get('slug')
        if not isinstance(slug, str) or not re.fullmatch('[a-z0-9_]{1,180}', slug) or slug in products:
            continue
        ref = _normalized_ref(_str(entry.get('gameRef'), 512))
        locale = translations.get(ref, {})
        labels = localized_names(entry, locale)
        name, ru = _str(labels['name_en']), _str(labels['name_ru'])
        if not (name or ru) or slug.replace('_', ' ') in relics or name.casefold() in relics:
            continue
        products[slug] = (ref, locale, name, ru)
        if name:
            slugs_by_name.setdefault(name.casefold(), set()).add(slug)
    for slug, (ref, locale, name, ru) in products.items():
        existing = by_ref.get(ref)
        if existing and name.casefold() == existing['name'].casefold():
            if ru and not existing.get('name_ru'):
                existing['name_ru'] = ru
            continue
        # A richer guide card sometimes has a different WFCD asset ID.
        # Only a one-to-one exact English label can safely borrow the RU label.
        matches = by_name.get(name.casefold(), [])
        if name and len(matches) == 1 and len(slugs_by_name[name.casefold()]) == 1:
            if ru and not matches[0].get('name_ru'):
                matches[0]['name_ru'] = ru
            continue
        # Ambiguous labels remain distinct market rows; do not guess an identity.
        added[slug] = dict(category='Market', name=name or ru, name_ru=ru,
                           ref='guide:market:' + slug, market='https://warframe.market/items/' + slug,
                           description=_str(locale.get('description_ru'), 1100),
                           wiki='https://wiki.warframe.com/w/Special:Search?search=' + quote(name or ru, safe=''))
    rows.extend(sorted(added.values(), key=lambda row: row['name'].casefold()))


def guide_catalog(rows, known_revision, failed, stale):
    # Hash what is actually displayed (including translations and market links),
    # not file mtimes. Status is sent even if rows haven't changed. Process one
    # row at a time rather than making another catalog-size serialized string.
    digest = hashlib.blake2b(digest_size=16)
    for index, row in enumerate(rows):
        public = {field: row[field] for field in GUIDE_FIELDS if isinstance(row.get(field), str)}
        # Keep the existing public schema while displaying the same RU copy as the database.
        if row.get('description_ru'):
            public['description'] = row['description_ru']
        elif 'description' in public and not re.search('[а-яё]', public['description'], re.I):
            public.pop('description')
        digest.update(json.dumps(public, ensure_ascii=True, separators=(',', ':')).encode('ascii'))
        digest.update(b'\n')
        rows[index] = public
    revision = digest.hexdigest()
    result = {'revision': revision, 'failed': failed, 'stale': sorted(stale)}
    if known_revision == revision:
        return {**result, 'unchanged': True}
    return {**result, 'items': rows}
