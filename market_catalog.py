"""Public WFM catalog and order book shared with the Electron engine."""
from __future__ import annotations

import re
import threading
import time

from categories import CATEGORY_NAMES, item_category
from core import CATALOG_TTL, Item, load_detail_cache, market_detail_record, market_link
from market_media import market_image_key


_ID = re.compile(r'[a-zA-Z0-9_-]{1,128}')
_CATEGORIES = dict(CATEGORY_NAMES)
_MAXIMA = {'rank': 'maxRank', 'charges': 'maxCharges',
           'amber_stars': 'maxAmberStars', 'cyan_stars': 'maxCyanStars'}


def _text(value):
    return value.strip() if isinstance(value, str) else ''


def _words(value):
    return ' '.join(re.findall(r'[^\W_]+', value.casefold().replace('ё', 'е')))


def _identity(row):
    slug = row['slug']
    i18n = row.get('i18n')
    i18n = i18n if isinstance(i18n, dict) else {}
    ru, en = i18n.get('ru'), i18n.get('en')
    english = _text(en.get('name')) if isinstance(en, dict) else ''
    russian = _text(ru.get('name')) if isinstance(ru, dict) else ''
    item = Item(key='', source='', game_ref=_text(row.get('gameRef')), quantity=0,
                slug=slug, name=russian or english or slug.replace('_', ' '), market_id=row['id'])
    return item, english


def _category(item, row):
    tags = row.get('tags')
    tags = {_text(t).casefold() for t in tags} if isinstance(tags, list) else set()
    category = item_category(item)
    if category in ('requiem', 'arcanes', 'relics'):
        return category
    if 'arcane_enhancement' in tags or 'arcane' in tags:
        return 'arcanes'
    if 'relic' in tags or 'void_relic' in tags:
        return 'relics'
    if tags.intersection({'mod', 'mods', 'modification'}) or '/upgrades/mods/' in item.game_ref.lower():
        return 'mods'
    if tags.intersection({'blueprint', 'prime', 'component', 'warframe_part', 'warframe_part_blueprint'}):
        return 'prime'
    return category


def _capabilities(data):
    options = data.get('subtypes')
    result = {
        'subtypes': [s for s in options if isinstance(s, str) and 0 < len(s) <= 128]
                   if isinstance(options, list) else [],
        'bulk': data.get('bulkTradable') is True,
        'set_root': data.get('setRoot') is True,
        'tradable': data.get('tradable') if type(data.get('tradable')) is bool else None,
    }
    for field, remote in _MAXIMA.items():
        value = data.get(remote)
        result['max_' + field] = value if type(value) is int and 0 <= value <= 100 else None
    return result


def _well_formed(detail):
    for remote in _MAXIMA.values():
        value = detail.get(remote)
        if value is not None and (type(value) is not int or not 0 <= value <= 100):
            return False
    options = detail.get('subtypes')
    bulk = detail.get('bulkTradable')
    return ((options is None or isinstance(options, list) and all(
            isinstance(s, str) and 0 < len(s) <= 128 for s in options))
            and (bulk is None or type(bulk) is bool))


def _project(item, english, category, row):
    return {'item_id': item.market_id, 'slug': item.slug, 'name': item.name,
            'name_en': english, 'category': category, 'link': market_link(item),
            'image': market_image_key(row, fields=('thumb', 'icon')), **_capabilities(row)}


def _variant(args, item):
    variant = {}
    for field in _MAXIMA:
        value = args.get(field)
        maximum = item['max_' + field]
        if value is not None and (type(value) is not int or maximum is None or not 0 <= value <= maximum):
            raise ValueError(f'Недопустимый параметр WFM «{field}» для этого товара')
        variant[field] = value
    subtype = args.get('subtype')
    if subtype is not None and (not isinstance(subtype, str) or subtype not in item['subtypes']):
        raise ValueError('У товара нет такого подтипа WFM')
    variant['subtype'] = subtype
    return variant


def _force(args):
    value = args.get('force', False)
    if type(value) is not bool:
        raise ValueError('Некорректный режим обновления WFM')
    return value


class MarketCatalog:
    def __init__(self, engine):
        self.engine = engine
        self.index_lock = threading.Lock()
        self.source = None
        self.index = []
        self.detail_locks = {}
        self.retry_details = set()
        self.failed_catalog_stamp = None

    def _catalog(self, force=False):
        engine = self.engine
        failed = False
        if force or not engine.catalog:
            try:
                engine._refresh_market_catalog(force=force)
            except (OSError, RuntimeError, ValueError):
                if not engine.catalog:
                    raise
                failed = True
        with engine.lock:
            rows, stamp = engine.catalog, engine._catalog_stamp
        with self.index_lock:
            if failed:
                self.failed_catalog_stamp = stamp
            elif force:
                self.failed_catalog_stamp = None
            refresh_failed = stamp is not None and stamp == self.failed_catalog_stamp
        checked = stamp[0] / 1e9 if stamp else None
        stale = refresh_failed or checked is None or not 0 <= time.time() - checked < CATALOG_TTL
        return rows, checked, stale

    def _indexed(self, rows):
        with self.index_lock:
            if self.source is not rows:
                index = []
                for row in rows:
                    if not all(_ID.fullmatch(_text(row.get(k))) for k in ('id', 'slug')):
                        continue
                    item, english = _identity(row)
                    category = _category(item, row)
                    names = tuple(_words(s) for s in (item.name, english, item.slug))
                    index.append((row, item.name.casefold(), category, names))
                index.sort(key=lambda hit: (hit[1], hit[0]['slug']))
                self.index = index
                self.source = rows
            return self.index

    def search(self, args):
        query, category = args.get('query', ''), args.get('category', 'all')
        offset, limit = args.get('offset', 0), args.get('limit', 40)
        if not isinstance(query, str) or len(query) > 160:
            raise ValueError('Слишком длинный или некорректный поисковый запрос')
        if not isinstance(category, str) or category not in _CATEGORIES:
            raise ValueError('Неизвестная категория каталога')
        if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError('Некорректная страница каталога')
        rows, checked, stale = self._catalog(_force(args))
        phrase = _words(query)
        tokens = phrase.split()
        hits = []
        for row, _, cat, names in self._indexed(rows):
            if category != 'all' and category != cat:
                continue
            if tokens and not any(all(token in name for token in tokens) for name in names):
                continue
            priority = 0 if not phrase or phrase in names else 1 if any(name.startswith(phrase) for name in names) else 2
            hits.append((priority, row, cat))
        if tokens:
            hits.sort(key=lambda h: h[0])  # stable within the existing localized alphabetical order
        items = []
        for _, row, cat in hits[offset:offset + limit]:
            item, english = _identity(row)
            items.append(_project(item, english, cat, row))
        return {'items': items, 'total': len(hits), 'offset': offset, 'checked': checked, 'stale': stale,
                'categories': [{'id': key, 'name': name} for key, name in CATEGORY_NAMES]}

    def resolve(self, args):
        item_id = args.get('item_id')
        if not isinstance(item_id, str) or not _ID.fullmatch(item_id):
            raise ValueError('Нужен ID товара из каталога WFM')
        if any(key in args for key in ('variant', 'amberStars', 'cyanStars', 'mod_rank')):
            raise ValueError('Ожидаются параметры варианта WFM в полях rank, charges, subtype, amber_stars и cyan_stars')
        force = _force(args)
        _, _, catalog_stale = self._catalog()
        with self.engine.lock:
            row = self.engine.market_by_id.get(item_id)
        if not row or not _ID.fullmatch(_text(row.get('slug'))):
            raise ValueError('Товар отсутствует в каталоге WFM')
        item, english = _identity(row)
        projected = _project(item, english, _category(item, row), row)
        # Different items may load concurrently; repeated visits share the disk record.
        with self.index_lock:
            if item_id not in self.detail_locks:
                self.detail_locks[item_id] = threading.Lock()
            detail_lock = self.detail_locks[item_id]
        with detail_lock:
            cache = load_detail_cache(include_stale=True)
            saved = cache.get(item.slug)
            try:
                record = market_detail_record(item, cache, by_id=True,
                                              force=force or item_id in self.retry_details)
                self.retry_details.discard(item_id)
                stale = catalog_stale
            except (OSError, RuntimeError, ValueError):
                if saved is not None:
                    self.retry_details.add(item_id)
                record = saved
                stale = True
        if isinstance(record, dict):
            detail = record.get('detail')
            if isinstance(detail, dict) and (detail.get('id'), detail.get('slug')) == (item_id, item.slug):
                stale = stale or not _well_formed(detail)
                projected.update(_capabilities(detail))
                projected['detail_checked'] = record['timestamp']
            else:
                stale = True
        # A compact-list fallback may identify a product for browsing. Only a
        # fresh full-item record with a boolean tradable may authorize a draft.
        projected['stale'] = stale
        return {**projected, **_variant(args, projected)}

    def book(self, args):
        item = self.resolve(args)
        variant = {field: item.pop(field) for field in (*_MAXIMA, 'subtype')}
        with self.engine.lock:
            own_name = self.engine.trade.username
        market = self.engine.public_order_market.fetch(item_id=item['item_id'], own_name=own_name,
                                                      force=_force(args), allow_stale=True,
                                                      include_book=True, **variant)
        return {'item': item, 'variant': variant, 'checked': market['checked'], 'stale': market['stale'],
                'ttl': market['ttl'], 'buyers': market['buyers'], 'sellers': market['sellers'],
                'buy_total': market['buy_total'], 'sell_total': market['sell_total']}
