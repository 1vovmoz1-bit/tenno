"""Persistent, public-only price snapshots for the inventory view.

Store no inventory, player IDs, auth or private trade history. Cache keys encode
only validated WFM slugs and pricing variants (rank / requiem charges).
"""
from __future__ import annotations

import json
from math import isfinite
import os
import threading
import time
from pathlib import Path

from core import CACHE_DIR, EMPTY_TOP_TTL
from categories import is_requiem_mod

PRICE_TTL = 30 * 60
MAX_STALE_AGE = 7 * 86400


class InventoryPriceCache:
    def __init__(self, path: Path | None = None, now=time.time, *, on_update=None):
        self.on_update = on_update
        self.path = path or (CACHE_DIR / 'inventory_prices_v1.json')
        self.now = now
        self.lock = threading.RLock()
        self.entries = {}
        try:
            content = json.loads(self.path.read_text(encoding='utf-8'))
            if isinstance(content, dict):
                self.entries = {key: entry for key, entry in content.items()
                    if isinstance(key, str) and isinstance(entry, dict)}
        except (OSError, ValueError, UnicodeError):
            pass

    @staticmethod
    def key(item):
        slug = item.slug if item.slug and item.market_id else item.market_candidate_slug
        if not slug:
            return None
        source = 'verified' if item.slug and item.market_id else 'reference'
        if is_requiem_mod(item):
            # Legacy charges-only requests could mix several WFM ranks.
            source += f':requiem:{item.max_rank}:{item.max_charges}'
        return f'{source}:{slug}|r:{item.rank if item.rank is not None else "-"}|c:{item.charges if item.charges is not None else "-"}'

    def get(self, item, *, fresh=False):
        return self.get_key(self.key(item), fresh=fresh)

    def get_key(self, key, *, fresh=False):
        if key is None:
            return None
        with self.lock:
            row = self.entries.get(key)
            if not isinstance(row, dict):
                return None
            timestamp = row.get('timestamp')
            if type(timestamp) not in (int, float) or not isfinite(timestamp) or timestamp > self.now() + 120:
                return None
            age = self.now() - timestamp
            empty = row.get('sell') is None and row.get('buy') is None
            if empty and ('sell' not in row or 'buy' not in row):
                return None  # Unknown legacy response, not confirmed empty.
            if fresh and empty and age >= min(PRICE_TTL, EMPTY_TOP_TTL):
                return None
            if age > (PRICE_TTL if fresh else MAX_STALE_AGE):
                return None
            for field in ('sell', 'buy'):
                price = row.get(field)
                if price is not None and (type(price) not in (int,float) or not isfinite(price) or price < 0):
                    return None
                size = row.get(field + '_per_trade', 1)
                if type(size) is not int or size <= 0:
                    return None
            return dict(row)

    def apply(self, item):
        row = self.get(item)
        if row is None:
            return False
        item.best_sell = row.get('sell')
        item.best_buy = row.get('buy')
        item.sell_per_trade = row.get('sell_per_trade', 1) or 1
        item.buy_per_trade = row.get('buy_per_trade', 1) or 1
        item.price_checked = row['timestamp']
        item.price_scope = row.get('scope','online')
        return True

    def save(self, item):
        key = self.key(item)
        if key is None or item.price_checked is None:
            return
        row = {'timestamp': item.price_checked, 'sell': item.best_sell,
               'buy': item.best_buy, 'sell_per_trade':item.sell_per_trade,
               'buy_per_trade':item.buy_per_trade,
               'scope':getattr(item,'price_scope','online')}
        with self.lock:
            self.entries[key] = row
            if len(self.entries)>10000:
                self.entries={k:v for k,v in self.entries.items()
                    if isinstance(v.get('timestamp'),(int,float)) and self.now()-v['timestamp']<MAX_STALE_AGE}
            self.path.parent.mkdir(parents=True,exist_ok=True)
            tmp=self.path.with_name(self.path.name+'.tmp')
            try:
                tmp.write_text(json.dumps(self.entries,ensure_ascii=False,separators=(',',':')), encoding='utf-8')
                os.replace(tmp,self.path)
            finally:
                tmp.unlink(missing_ok=True)
        if self.on_update:
            self.on_update()
