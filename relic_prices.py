"""Non-blocking PUBLIC WFM prices for relic rewards.

No credentials, user profile, inventory, game data or screen captures are saved.
The UI always gets cached prices immediately; remote work happens on one
rate-limited worker using core.request_json. Never claim a price is current if
its timestamp is old. Missing offers are represented by None, not zero.
"""
from __future__ import annotations

import json
import itertools
import os
from pathlib import Path
import queue
import re
import threading
import time

from core import BASE, CACHE_DIR, _top_price, request_json

PRICE_TTL = 20 * 60
RETRY_TTL = 90
MAX_STORED = 750
_SLUG = re.compile(r'^[a-z0-9][a-z0-9_-]{0,125}$')


def fetch_reward_price(slug: str) -> dict:
    """Public market API only. No authentication or mutations."""
    if not _SLUG.fullmatch(slug):
        raise ValueError('Invalid public market item slug')
    # Existing core client enforces a shared 0.4-second minimum API interval.
    payload = request_json(BASE + '/orders/item/' + slug + '/top')
    data = payload.get('data') if isinstance(payload, dict) else None
    if not isinstance(data, dict):
        raise ValueError('Unexpected WFM top orders response')
    sell, _ = _top_price(data.get('sell') or [])
    buy, _ = _top_price(data.get('buy') or [])
    return {'sell': sell, 'buy': buy}


class RelicPriceCache:
    def __init__(self, *, path: Path | None = None, fetcher=fetch_reward_price,
                 on_update=None, clock=time.time, ttl=PRICE_TTL):
        self.path = Path(path) if path is not None else CACHE_DIR / 'relic_public_prices.json'
        self.fetcher = fetcher
        self.on_update = on_update
        self.clock = clock
        self.ttl = ttl
        self.lock = threading.RLock()
        self._pending = {}
        self._sequence = itertools.count()
        self._fail_until = {}
        self._queue = queue.PriorityQueue()
        self._stop = threading.Event()
        self._rows = self._read()
        self._worker = threading.Thread(target=self._run, name='TennoRelicPrices', daemon=True)
        self._worker.start()

    def _read(self):
        try:
            raw = json.loads(self.path.read_text(encoding='utf-8'))
            if not isinstance(raw, dict) or raw.get('version') != 1:
                return {}
            rows = raw.get('items')
            if not isinstance(rows, dict):
                return {}
            safe = {}
            for slug, row in rows.items():
                if (not isinstance(slug, str) or not _SLUG.fullmatch(slug)
                    or not isinstance(row, dict)):
                    continue
                checked = row.get('checked')
                if type(checked) not in (int,float) or checked <= 0:
                    continue
                sell,buy = row.get('sell'),row.get('buy')
                if any(x is not None and (type(x) not in (int,float) or x < 0 or x > 1_000_000) for x in (sell,buy)):
                    continue
                safe[slug] = {'sell':sell,'buy':buy,'checked':checked}
            return dict(sorted(safe.items(),key=lambda kv:kv[1]['checked'],reverse=True)[:MAX_STORED])
        except (OSError, ValueError, UnicodeError):
            return {}

    def snapshot(self, slug):
        if not isinstance(slug,str) or not _SLUG.fullmatch(slug):
            return {'sell':None,'buy':None,'checked':None,'status':'unavailable'}
        with self.lock:
            row = self._rows.get(slug)
            if row is None:
                if self.clock() < self._fail_until.get(slug,0):
                    return {'sell':None,'buy':None,'checked':None,'status':'unavailable'}
                return {'sell':None,'buy':None,'checked':None,'status':'loading' if slug in self._pending else 'not_cached'}
            return {**row, 'status':'fresh' if self.clock()-row['checked'] < self.ttl else 'stale'}

    def schedule(self, slugs, *, urgent=False):
        """Never wait for the network; deduplicate queued slugs."""
        now = self.clock()
        with self.lock:
            for slug in dict.fromkeys(slugs):
                if not isinstance(slug,str) or not _SLUG.fullmatch(slug):
                    continue
                row = self._rows.get(slug)
                if row and now - row['checked'] < self.ttl:
                    continue
                if now < self._fail_until.get(slug,0):
                    continue
                priority = 0 if urgent else 1
                if slug in self._pending and self._pending[slug] <= priority:
                    continue
                self._pending[slug] = priority
                self._queue.put((priority, next(self._sequence), slug))

    def recent(self, limit=12):
        with self.lock:
            return [slug for slug,_ in sorted(self._rows.items(),key=lambda kv:kv[1]['checked'],reverse=True)[:limit]]

    def _write(self):
        with self.lock:
            rows = dict(sorted(self._rows.items(), key=lambda kv:kv[1]['checked'],reverse=True)[:MAX_STORED])
            self._rows = rows
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temp = self.path.with_suffix('.tmp')
            temp.write_text(json.dumps({'version':1,'items':rows},ensure_ascii=False),encoding='utf-8')
            os.replace(temp,self.path)
        except OSError:
            pass  # UI still works with in-memory prices.

    def _run(self):
        while not self._stop.is_set():
            try:
                priority, _seq, slug = self._queue.get(timeout=.2)
            except queue.Empty:
                continue
            with self.lock:
                if self._pending.get(slug) != priority:
                    self._queue.task_done()
                    continue
            try:
                value = self.fetcher(slug)
                sell,buy = value.get('sell'),value.get('buy')
                if any(v is not None and (type(v) not in (int,float) or v < 0 or v > 1_000_000) for v in (sell,buy)):
                    raise ValueError('Invalid public price')
                row = {'sell':sell,'buy':buy,'checked':self.clock()}
                with self.lock:
                    self._rows[slug]=row
                    self._fail_until.pop(slug,None)
                self._write()
                if self.on_update:
                    try:
                        self.on_update(slug,self.snapshot(slug))
                    except Exception:
                        pass
            except Exception:
                with self.lock:
                    self._fail_until[slug] = self.clock() + RETRY_TTL
                if self.on_update:
                    try:
                        self.on_update(slug, self.snapshot(slug))
                    except Exception:
                        pass
            finally:
                with self.lock:
                    self._pending.pop(slug, None)
                self._queue.task_done()

    def stop(self):
        self._stop.set()
        self._worker.join(timeout=.35)
