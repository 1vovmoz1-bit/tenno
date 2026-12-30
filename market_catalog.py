"""Public WFM catalog and order book shared with the Electron engine."""
from __future__ import annotations

import re
import threading
import time

from categories import CATEGORY_NAMES, item_category
from core import CATALOG_TTL, Item, load_detail_cache, market_detail_record, market_link
from item_metadata import _normalized_ref
from item_names import localized_names
from market_media import market_image_key
from relic_contents import STATE_RU


_ID = re.compile(r'[a-zA-Z0-9_-]{1,128}')
_CATEGORIES = dict(CATEGORY_NAMES)
_MAXIMA = {'rank': 'maxRank', 'charges': 'maxCharges',
           'amber_stars': 'maxAmberStars', 'cyan_stars': 'maxCyanStars'}


def _text(value):
    return value.strip() if isinstance(value, str) else ''


def _words(value):
    return ' '.join(re.findall(r'[^\W_]+', value.casefold().replace('ё', 'е')))


_SUBTYPE_NAMES = {**{k.lower(): v for k, v in STATE_RU.items()}, 'small': 'Малый размер',
                  'medium': 'Средний размер', 'large': 'Большой размер', 'blueprint': 'Чертёж'}


def subtype_label(value, subtypes=()):
    if isinstance(value, str) and value.lower() in _SUBTYPE_NAMES:
        return _SUBTYPE_NAMES[value.lower()]
    if isinstance(subtypes, (list, tuple)) and value in subtypes:
        return f'Вариант {subtypes.index(value) + 1}'
    return 'Другой вариант'


def _matching_detail(row, record):
    detail = record.get('detail') if isinstance(record, dict) else None
    if isinstance(detail, dict) and (detail.get('id'), detail.get('slug')) == (row['id'], row['slug']):
        return detail


def _labels(row, metadata, detail=None):
    return localized_names(row, detail, metadata.get(_normalized_ref(_text(row.get('gameRef')))))


def _identity(row, metadata, detail=None):
    ref = _text(row.get('gameRef'))
    return Item(key='', source='', game_ref=ref, quantity=0, slug=row['slug'], market_id=row['id'],
                **_labels(row, metadata, detail))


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
    result['subtype_labels'] = {value: subtype_label(value, result['subtypes']) for value in result['subtypes']}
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


def _project(item, category, row):
    return {'item_id': item.market_id, 'slug': item.slug, 'name': item.name,
            'name_ru': item.name_ru, 'name_en': item.name_en, 'aliases': item.aliases,
            'category': category, 'link': market_link(item),
            'image': market_image_key(row, fields=('thumb', 'icon')), **_capabilities(row)}


def _variant(args, item):
    variant = {}
    for field in _MAXIMA:
        value = args.get(field)
        maximum = item['max_' + field]
        if value is not None and (type(value) is not int or maximum is None or not 0 <= value <= maximum):
            labels = {'rank': 'ранг', 'charges': 'заряды', 'amber_stars': 'янтарные звёзды', 'cyan_stars': 'голубые звёзды'}
            raise ValueError(f'Недопустимое значение параметра «{labels[field]}» для этого товара')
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
        self.metadata_source = None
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

    def invalidate_names(self):
        with self.index_lock:
            self.source = None

    def _indexed(self, rows, metadata):
        with self.index_lock:
            if self.source is not rows or self.metadata_source is not metadata:
                index = []
                details = load_detail_cache(include_stale=True)
                for row in rows:
                    if not all(_ID.fullmatch(_text(row.get(k))) for k in ('id', 'slug')):
                        continue
                    detail = _matching_detail(row, details.get(row['slug']))
                    item = _identity(row, metadata, detail)
                    category = _category(item, row)
                    names = tuple(_words(s) for s in (item.name_ru, item.name_en, *item.aliases, item.slug) if s)
                    index.append((row, item.name.casefold(), category, names, detail))
                index.sort(key=lambda hit: (hit[1], hit[0]['slug']))
                self.index = index
                self.source = rows
                self.metadata_source = metadata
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
        metadata = getattr(self.engine, 'metadata', {})
        for row, _, cat, names, detail in self._indexed(rows, metadata):
            if category != 'all' and category != cat:
                continue
            if tokens and not any(all(token in name for token in tokens) for name in names):
                continue
            priority = 0 if not phrase or phrase in names else 1 if any(name.startswith(phrase) for name in names) else 2
            hits.append((priority, row, cat, detail))
        if tokens:
            hits.sort(key=lambda h: h[0])  # stable within the existing localized alphabetical order
        items = []
        for _, row, cat, detail in hits[offset:offset + limit]:
            item = _identity(row, metadata, detail)
            items.append(_project(item, cat, row))
        return {'items': items, 'total': len(hits), 'offset': offset, 'checked': checked, 'stale': stale,
                'categories': [{'id': key, 'name': name} for key, name in CATEGORY_NAMES]}

    def resolve(self, args, *, offers_only=False):
        item_id = args.get('item_id')
        if not isinstance(item_id, str) or not _ID.fullmatch(item_id):
            raise ValueError('Нужен ID товара из каталога WFM')
        if any(key in args for key in ('variant', 'amberStars', 'cyanStars', 'mod_rank')):
            raise ValueError('Некорректные параметры ранга, зарядов, подтипа или звёзд предмета')
        force = _force(args)
        _, _, catalog_stale = self._catalog()
        with self.engine.lock:
            row = self.engine.market_by_id.get(item_id)
        if not row or row.get('id') != item_id or not _ID.fullmatch(_text(row.get('slug'))):
            raise ValueError('Товар отсутствует в каталоге WFM')
        metadata = getattr(self.engine, 'metadata', {})
        item = _identity(row, metadata)
        projected = _project(item, _category(item, row), row)
        # Different items may load concurrently; repeated visits share the disk record.
        with self.index_lock:
            if item_id not in self.detail_locks:
                self.detail_locks[item_id] = threading.Lock()
            detail_lock = self.detail_locks[item_id]
        with detail_lock:
            cache = load_detail_cache(include_stale=True)
            saved = cache.get(item.slug)
            if force and offers_only:
                # Reuse valid capabilities until their own TTL. A manual retry
                # must still recover from a malformed full-item response.
                detail = _matching_detail(row, saved)
                force = not detail or not _well_formed(detail) or type(detail.get('tradable')) is not bool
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
            detail = _matching_detail(row, record)
            if detail is not None:
                labels = _labels(row, metadata, detail)
                if saved is not record and labels != _labels(row, metadata, _matching_detail(row, saved)):
                    self.invalidate_names()
                projected.update(labels)
                stale = stale or not _well_formed(detail)
                projected.update(_capabilities(detail))
                projected['detail_checked'] = record['timestamp']
            else:
                stale = True
        # A compact-list fallback may identify a product for browsing. Only a
        # fresh full-item record with a boolean tradable may authorize a draft.
        projected['stale'] = stale
        return {**projected, **_variant(args, projected)}

    def book(self, args, *, offers_only=False):
        return self.resolved_book(self.resolve(args, offers_only=offers_only), force=_force(args))

    def resolved_book(self, item, *, force=False):
        item = item.copy()
        variant = {field: item.pop(field) for field in (*_MAXIMA, 'subtype')}
        with self.engine.lock:
            own_name = self.engine.trade.username
        market = self.engine.public_order_market.fetch(item_id=item['item_id'], own_name=own_name,
                                                      force=force, allow_stale=True,
                                                      include_book=True, **variant)
        return {'item': item, 'variant': variant, 'checked': market['checked'], 'stale': market['stale'],
                'ttl': market['ttl'], 'buyers': market['buyers'], 'sellers': market['sellers'],
                'buy_total': market['buy_total'], 'sell_total': market['sell_total']}
