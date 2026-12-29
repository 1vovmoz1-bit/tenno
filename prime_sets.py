"""Public WFM Prime-set composition and online SELL quotes. Inventory is read-only."""
from __future__ import annotations

import json
import math
import os
import re
import threading
import time
from pathlib import Path
from tempfile import NamedTemporaryFile

from core import BASE, CACHE_DIR, DETAILS_TTL, Item, fetch_top_orders, request_json
from planner import MAX_PRICE_AGE


_SLUG = re.compile(r'[a-z0-9][a-z0-9_-]{0,125}')
# Only a single selected set may be refreshed. Bound the work on a malformed response.
_MAX_MEMBERS = 16
_FIELDS = ('id', 'slug', 'setRoot', 'setParts', 'quantityInSet', 'tradable', 'gameRef',
           'maxRank', 'maxCharges', 'subtypes', 'maxAmberStars', 'maxCyanStars')


def _indexes(catalog):
    """Exclude ambiguous identifiers rather than selecting a record by list order."""
    by_id, by_slug = {}, {}
    for row in catalog:
        if not isinstance(row, dict):
            continue
        item_id, slug = row.get('id'), row.get('slug')
        if not isinstance(item_id, str) or not item_id or not isinstance(slug, str) or not _SLUG.fullmatch(slug):
            continue
        by_id[item_id] = None if item_id in by_id else row
        by_slug[slug] = None if slug in by_slug else row
    records = {key: row for key, row in by_id.items() if row and by_slug.get(row['slug']) is row}
    roots = {}
    for row in records.values():
        tags = row.get('tags')
        tagged = isinstance(tags, list) and 'prime' in tags and ('set' in tags or row.get('setRoot') is True)
        if tagged or row['slug'].endswith('_prime_set'):
            roots[row['slug']] = row
    return records, roots


def _member(catalog_row, detail):
    i18n = catalog_row.get('i18n')
    name = None
    if isinstance(i18n, dict):
        for lang in ('ru', 'en'):
            locale = i18n.get(lang)
            if isinstance(locale, dict) and isinstance(locale.get('name'), str) and locale['name'].strip():
                name = locale['name'].strip()
                break
    ref = detail.get('gameRef') or catalog_row.get('gameRef')
    # A newly installed catalog can revoke a previously cached permission.
    tradable = False if catalog_row.get('tradable') is False else detail.get('tradable')
    return {'id': catalog_row['id'], 'slug': catalog_row['slug'],
            'name': name or catalog_row['slug'], 'game_ref': ref if isinstance(ref, str) else '',
            'tradable': tradable if type(tradable) is bool else None}


def _composition(root, members, by_id):
    """Verify the complete response, including quantities and current catalog identities."""
    if not isinstance(members, list) or not 2 <= len(members) <= _MAX_MEMBERS:
        return None
    seen = set()
    parts, root_detail = [], None
    for member in members:
        if not isinstance(member, dict) or not isinstance(member.get('id'), str):
            return None
        item_id = member['id']
        record = by_id.get(item_id)
        if not record or record['slug'] != member.get('slug') or item_id in seen:
            return None
        seen.add(item_id)
        if any(member.get(k) or record.get(k)
               for k in ('maxRank', 'subtypes', 'maxCharges', 'maxAmberStars', 'maxCyanStars')):
            return None
        if record.get('gameRef') and member.get('gameRef') and record['gameRef'] != member['gameRef']:
            return None
        if item_id == root['id']:
            if member.get('setRoot') is not True:
                return None
            root_detail = member
            continue
        quantity = member.get('quantityInSet')
        if (member.get('setRoot') is True or record.get('setRoot') is True
                or type(quantity) is not int or not 1 <= quantity <= 9999
                or ('quantityInSet' in record and (type(record['quantityInSet']) is not int
                                                   or quantity != record['quantityInSet']))):
            return None
        parts.append({**_member(record, member), 'quantity': quantity})
    if root_detail is None:
        return None
    for declared in (root.get('setParts'), root_detail.get('setParts')):
        if declared is None:
            continue
        if not isinstance(declared, list) or not all(isinstance(item_id, str) for item_id in declared):
            return None
        if len(set(declared)) != len(declared) or set(declared) | {root['id']} != seen:
            return None
    return {**_member(root, root_detail), 'composition_known': True, 'parts': parts}


def _quote_record(row, cache, now):
    item = Item(key='', source='', game_ref='', quantity=0, market_id=row['id'], slug=row['slug'])
    entry = cache.get(item, fresh=True)
    if entry and entry.get('scope', 'online') == 'online':
        checked = entry.get('timestamp')
        if type(checked) in (float, int) and 0 <= now - checked <= MAX_PRICE_AGE:
            return item, entry
    return item, {}


def _with_quote(row, cache, now):
    _, entry = _quote_record(row, cache, now)
    sell, batch = entry.get('sell'), entry.get('sell_per_trade', 1)
    if type(sell) in (int, float) and math.isfinite(sell) and sell > 0 and type(batch) is int and batch == 1:
        # Set drafts post one unit per trade. A bulk offer prices a different order.
        return {**row, 'sell_unit': sell, 'price_checked': entry['timestamp']}
    return {**row, 'sell_unit': None, 'price_checked': None}


class PrimeSetCatalog:
    def __init__(self, path=None, *, loader=request_json, quote_loader=fetch_top_orders, now=time.time):
        self.path = Path(path) if path is not None else CACHE_DIR / 'prime_sets_v1.json'
        self.loader = loader
        self.quote_loader = quote_loader
        self.now = now
        self._refresh_lock = threading.Lock()
        try:
            entries = json.loads(self.path.read_text(encoding='utf-8'))
        except (OSError, ValueError, UnicodeError):
            entries = {}
        # Refresh replaces the entire map after atomic persistence. Readers never
        # wait on WFM, including while another thread is refreshing a selected set.
        self._entries = entries if isinstance(entries, dict) else {}

    def _known(self, root, by_id):
        entry = self._entries.get(root['slug'])
        if isinstance(entry, dict):
            checked = entry.get('checked')
            if type(checked) in (int, float) and 0 <= self.now() - checked <= DETAILS_TTL:
                cached = _composition(root, entry.get('members'), by_id)
                if cached:
                    return cached
        # A compact catalog generally omits set relationships. A full cached
        # catalog can supply exactly the same fields as the public set endpoint.
        declared = root.get('setParts')
        if root.get('setRoot') is True and isinstance(declared, list) and len(declared) <= _MAX_MEMBERS:
            members = [root]
            for item_id in declared:
                if not isinstance(item_id, str):
                    return None
                if item_id != root['id']:
                    members.append(by_id.get(item_id))
            return _composition(root, members, by_id)
        return None

    def rows(self, catalog, items, orders, price_cache, *, selected=()):
        """No network. Unknown roots remain discoverable for an explicit lookup."""
        by_id, roots = _indexes(catalog)
        relevant = {it.market_id for it in items if it.market_id and it.slug}
        relevant.update(order.get('itemId') for order in orders
                        if isinstance(order, dict) and order.get('type') == 'sell'
                        and isinstance(order.get('itemId'), str))
        result = []
        now = self.now()
        for slug, root in roots.items():
            row = self._known(root, by_id)
            if row:
                if (slug not in selected and root['id'] not in relevant
                        and not any(part['id'] in relevant for part in row['parts'])):
                    continue
                row['parts'] = [_with_quote(part, price_cache, now) for part in row['parts']]
            else:
                row = {**_member(root, root), 'composition_known': False, 'parts': []}
            result.append(_with_quote(row, price_cache, now))
        return sorted(result, key=lambda row: (not row['composition_known'], row['name'].casefold(), row['slug']))

    def _save(self, slug, members):
        entries = {**self._entries, slug: {'checked': self.now(), 'members': [
            {key: member[key] for key in _FIELDS if key in member} for member in members]}}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        stream = NamedTemporaryFile(dir=self.path.parent, mode='w', encoding='utf-8', delete=False)
        tmp = Path(stream.name)
        try:
            with stream:
                json.dump(entries, stream, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
            os.replace(tmp, self.path)
        finally:
            tmp.unlink(missing_ok=True)
        self._entries = entries

    def refresh(self, slug, catalog, price_cache):
        """One selected catalog root. Reuse verified composition and fresh quotes."""
        by_id, roots = _indexes(catalog)
        root = roots.get(slug) if isinstance(slug, str) else None
        if root is None:
            raise ValueError('Комплект не найден в каталоге Warframe Market.')
        with self._refresh_lock:
            row = self._known(root, by_id)
            if row is None:
                payload = self.loader(BASE + '/item/' + slug + '/set')
                data = payload.get('data') if isinstance(payload, dict) and not payload.get('error') else None
                if not isinstance(data, dict) or data.get('id') != root['id']:
                    raise ValueError('Warframe Market не подтвердил идентификатор комплекта.')
                members = data.get('items')
                row = _composition(root, members, by_id)
                if row is None:
                    raise ValueError('Warframe Market не подтвердил полный состав и количества деталей.')
                self._save(slug, members)
            for record in [row, *row['parts']]:
                item, entry = _quote_record(record, price_cache, self.now())
                if not entry:
                    self.quote_loader(item)
                    price_cache.save(item)
