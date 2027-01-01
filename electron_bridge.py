"""Private, newline-JSON IPC engine for the Electron front-end.

No TCP server, eval, arbitrary Python entrypoints, renderer access to JWT, or
transmission of the helper's raw inventory. Every mutation goes through the
existing authenticated WFM client and its validations. Communication is only
via the child process' stdin/stdout pipes.
"""
from __future__ import annotations

from datetime import datetime, timezone, timedelta
import hashlib
import json
import os
import sys
import queue
import platform
import threading
import time
from copy import copy
from functools import wraps
from uuid import uuid4
from dataclasses import replace
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path

from core import attach_catalog, fetch_top_orders, load_catalog, read_catalog_cache, load_order_catalog, Item, CACHE_DIR
from core import inventory_quote_variant
from inventory_provider import load_inventory_file, configured_helper, ensure_helper, acquire_with_helper
from snapshot_cache import save_last_snapshot, load_last_snapshot, last_sale_time, _atomic_json
from item_metadata import apply_item_metadata, resolve_metadata, _normalized_ref
from item_names import apply_names, localized_names
from market_media import market_media
from inventory_paging import InventoryValuation, inventory_names, query_inventory
from riven_instances import display_rivens
from inventory_media import build_parent_art_index, inventory_art_candidates, mod_display_metadata
from categories import item_category, is_requiem_mod
from planner import make_draft, suggest_price, clean_export, auto_confirm_synced_mod, eligible
from core import fetch_item_detail, load_detail_cache, apply_item_detail
from prime_sets import PrimeSetCatalog
from sales_planner import ReserveBook, SaleStock
from market_stock import POST_TRADE_BLOCK, require_snapshot, sell_capacity, snapshot_issue
from market_history import MarketHistory
from trade_analytics import CostBasis, personal_report, closed_order_week
from trade_center import TradeJournal, compatible_order, name_with_rank, canonical_item
from trade_desk import TradeDesk, check_request
from activity import native_toast
from game_events import GameLog
from game_runtime import GameRuntime
from features.sessions_events.book import SessionBook
from features.sessions_events import loot_bridge
from features.sessions_events.stock_changes import StockChanges
from features.goal_engine.ledger import GoalLedger
from world_events import fetch_worldstate
from worldstate_diagnostics import log_world, log_world_start
from wfm_trade import WFMTradeClient, MarketUncertainError, requiem_candidates, publish_batch
from wfm_presence import WFMStatusClient, STATUS_LABELS
from relic_scanner import DEFAULT_ROI, validate_roi, verify_ocr_runtime, catalog_index, best_catalog_match
from relic_auto import RelicAutoMonitor, is_warframe_foreground, warframe_client_bounds
from diagnostics import log_folder, log_event
from relic_prices import RelicPriceCache
from inventory_prices import InventoryPriceCache
from inventory_liquidity import liquidity
import riven_market
from relic_contents import get_relic_contents, requiem_market_entry
from mod_localization import load_mod_russian, load_one_mod_russian, mod_ru_log, read_mod_ru_log, CACHE_FILE as RU_MOD_CACHE
from order_market import PublicOrderMarket, price_guidance
from market_catalog import MarketCatalog, subtype_label
from market_orders import MarketOrders, VARIANTS, ORDER_FIELDS

MAX_INBOUND = 160_000
SEND_LOCK = threading.Lock()

# On some frozen Windows/PyInstaller runtimes, redirected standard streams use
# the system ANSI code page (e.g. cp1251) even though Electron expects UTF-8.
# Keep stdin explicit, but make the line-delimited JSON wire format ASCII-only
# so its bytes are identical in UTF-8, cp1251, and other Windows code pages.
for _stream_name in ('stdin', 'stdout'):
    _stream = getattr(sys, _stream_name, None)
    if _stream is not None and hasattr(_stream, 'reconfigure'):
        try:
            _stream.reconfigure(encoding='utf-8')
        except (OSError, ValueError):
            # ASCII wire-format below is still safe if reconfiguration fails.
            pass


def send(packet):
    with SEND_LOCK:
        # JSON Unicode escapes escapes preserve the exact Unicode values after
        # JSON.parse, independent of the frozen executable's output encoding.
        sys.stdout.write(json.dumps(packet, ensure_ascii=True, default=str, separators=(',', ':')) + '\n')
        sys.stdout.flush()


def number(value, lo, hi, name):
    if type(value) is not int or not lo <= value <= hi:
        raise ValueError(f'{name}: допустимо {lo}–{hi}')
    return value


def string(value, limit=160, label='Параметр'):
    if not isinstance(value, str) or not 0 < len(value.strip()) <= limit:
        raise ValueError(f'{label}: некорректное значение')
    return value.strip()


class _RelicEvents:
    """Tag messages so stopped monitors cannot publish into a later session."""
    def __init__(self, events, sessions):
        self.events = events
        self.sessions = sessions

    def put(self, event):
        # Pin before enqueueing. Even the start event can arrive after a session switch.
        if event[0] == 'relic_auto_started' and self.sessions is not None:
            event = (event[0], dict(event[1], _session_id=self.sessions.running_id()))
        self.events.put((self, *event))


def _serial_sales(method):
    """Serialize plan edits and submissions without blocking unrelated IPC during HTTP."""
    @wraps(method)
    def guarded(self, *args, **kwargs):
        with self._sales_lock:
            return method(self, *args, **kwargs)
    return guarded


class Engine:
    # A single local reserve book is shared by all requests in this backend.
    _sales_lock = threading.RLock()
    _inventory_source = ''
    _history_epoch = 0
    _inventory_saved_at = ''
    _relic_revision = 0
    _relic_rewards = frozenset()

    def __init__(self):
        self.lock = threading.RLock()
        self.trade = WFMTradeClient()
        self.journal = TradeJournal()
        self.costs = CostBasis()
        self.goal_ledger = GoalLedger(CACHE_DIR / 'goal_cash_v2.json')
        self.sessions = SessionBook(CACHE_DIR / 'sessions_v1.json', self.journal, self.costs)
        self.stock_changes = StockChanges(CACHE_DIR / 'loot_stock_v1.sqlite')
        self.catalog = []
        self.market_by_id = {}
        self.market_by_slug = {}
        self.metadata = {}
        self._art_index_source = None
        self._art_index = {}
        self._public_cache_started = False
        self._metadata_warm_started = False
        self._metadata_refresh_lock = threading.Lock()
        self._catalog_refresh_lock = threading.Lock()
        self._catalog_stamp = None
        self._mod_ru_requested = False
        self._mod_ru_started = False
        self._mod_ru_next_retry = 0
        self._mod_ru_catalog_ready = False
        self.items = []
        self.price_cache = InventoryPriceCache(on_update=lambda: send({'event': 'valuation_changed'}))
        self.valuation = InventoryValuation(CACHE_DIR / 'inventory_valuation_v1.json')
        self.public_order_market = PublicOrderMarket()
        self._price_queue = queue.Queue()
        self._price_priority = queue.Queue()
        self.stopping = threading.Event()
        self._price_pending = set()
        threading.Thread(target=self._watch_inventory_prices, name="tenno-inventory-prices", daemon=True).start()
        self.snapshot = None
        self._restored_inventory = False  # Only an authenticated, previously verified local cache.
        self.orders = []
        self.market_catalog = MarketCatalog(self)
        self.market_history = MarketHistory(self.market_catalog)
        self.market_orders = MarketOrders(self)
        self.inquiries = []
        self.desk = TradeDesk(self)
        self.auto = False  # Explicit opt-in; never auto-mutate upon initial launch.
        self.consumed = set()
        self._clear_plan()
        self._sales_dirty = False
        self._sale_path = CACHE_DIR / 'last_sale_v1.json'
        self._sales_changed_at = last_sale_time(self._sale_path)
        self._prime_sets = PrimeSetCatalog(CACHE_DIR / 'prime_sets_v1.json')
        self._inspected_set = None
        self.tail = GameLog(CACHE_DIR / 'game_events_v1.json')
        self.game = GameRuntime(self, send)
        self.relic_events = queue.Queue()
        self._init_relic_settings()
        self.relic_prices = RelicPriceCache(on_update=self._on_relic_price)
        self.presence = WFMStatusClient(lambda name, detail: send({'event': 'presence', 'value': {'name': name, 'detail': detail}}))
        threading.Thread(target=self._watch_relic_events, name='tenno-relic-events', daemon=True).start()
        self.pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix='tenno-bridge')
        previous = load_last_snapshot()
        if previous:
            self.snapshot = previous[0]
            self.items = previous[0].items
            self._restored_inventory = True
            self._inventory_source = 'cache'
            self._inventory_saved_at = previous[1]
        threading.Thread(target=self._watch_game, name='tenno-game-journal', daemon=True).start()

    def start_public_cache(self):
        """Refresh public reference data in the background, never hold up startup.

        Existing on-disk WFM/WFCD caches are reused until their own TTLs expire.
        Missing network connectivity cannot invalidate a previously loaded catalog.
        """
        with self.lock:
            if self._public_cache_started:
                return
            self._public_cache_started = True
        threading.Thread(target=self._warm_public_cache, args=('wfm',),
                         name='tenno-public-wfm', daemon=True).start()
        self._ensure_metadata_warm()

    def _ensure_metadata_warm(self):
        # WFCD enrichment needs inventory, unlike the independent relic/OCR catalog.
        with self.lock:
            if not self.items or self._metadata_warm_started or self.metadata:
                return
            self._metadata_warm_started = True
        threading.Thread(target=self._warm_public_cache, args=('wfcd',),
                         name='tenno-public-wfcd', daemon=True).start()

    def _install_market_catalog(self, rows):
        with self.lock:
            if self.catalog is rows or self.catalog == rows:
                return
            # Reuse the same list in the matcher, public maps and inventory binder.
            catalog_index(rows)
            self.catalog = rows
            self.market_by_id = {entry['id']: entry for entry in rows}
            self.market_by_slug = {entry['slug']: entry for entry in rows}
            self._bind_catalog()

    def _refresh_market_catalog(self, *, warm=False, force=False):
        # Serialize startup and explicit refresh without holding the inventory lock
        # while offline / waiting on HTTP. A valid stale disk generation is playable
        # immediately, even when the schema/TTL requires a subsequent request.
        with self._catalog_refresh_lock:
            disk, stamp = read_catalog_cache(CACHE_DIR, self.catalog, self._catalog_stamp)
            if warm and disk:
                self._install_market_catalog(disk)
                self._catalog_stamp = stamp
                self._reconcile_relic_auto()
                send({'event':'relic_catalog_ready','value':{'count':len(disk),'source':'disk'}})
            try:
                rows = load_catalog(directory=CACHE_DIR, disk_cache=(disk, stamp),
                                    **({'cache_max_age': 0} if force else {}))
            except Exception:
                if not warm or not self.catalog:
                    raise
                self._catalog_stamp = None
                return  # Keep the already indexed generation for offline OCR.
            self._install_market_catalog(rows)
            if rows is not disk:
                try:
                    stat = (CACHE_DIR / 'market_items.json').stat()
                    stamp = (stat.st_mtime_ns, stat.st_size, stat.st_ino)
                except OSError:
                    stamp = None
            self._catalog_stamp = stamp
            self._reconcile_relic_auto()

    def _resolve_item_metadata(self):
        with self._metadata_refresh_lock:
            data, errors = resolve_metadata()
            if data:
                with self.lock:
                    # An explicit refresh must not discard an active RU overlay.
                    for ref, row in data.items():
                        old = self.metadata.get(ref)
                        if old and old.get('category') == row.get('category') == 'Mods':
                            row.update({k: old[k] for k in ('name_ru','description_ru','stats_ru') if k in old})
                    self.metadata = data
                    self._art_index_source, self._art_index = None, {}
                    if self.items:
                        self._bind_catalog()
            return len(data), errors

    def _warm_public_cache(self, source):
        try:
            if source == 'wfm':
                self._refresh_market_catalog(warm=True)
                self.relic_prices.schedule(self.relic_prices.recent(12))
            else:
                count, errors = self._resolve_item_metadata()
                if not count:
                    raise ValueError('Справочник WFCD пока недоступен')
            if source == 'wfcd' and (RU_MOD_CACHE.is_file() or self._mod_ru_requested):
                # A large first-time localization pack must not compete with
                # relic OCR at application startup; download only on inventory visit.
                self._start_russian_mods()
            # Invalidate the current view, never push every item and its mod text.
            # No credentials or decrypted source snapshot are sent here.
            send({'event': 'public_cache', 'value': {
                'source': source, 'inventory': self._inventory_changed(),
                'orders': self._order_rows() if source == 'wfm' and self.orders else None}})
        except Exception:
            if source == 'wfm' and not self.catalog:
                with self._relic_lock:
                    self._catalog_failed = True
                    self._reconcile_relic_auto()
            # Automatic cache refresh must never prevent other operations.
            send({'event': 'public_cache_error', 'value': {
                'source': source, 'message': 'Не удалось обновить публичный справочник; повторим при следующем запуске'}})

    def _start_russian_mods(self):
        with self.lock:
            if self._mod_ru_started or self._mod_ru_catalog_ready or time.time()<getattr(self,'_mod_ru_next_retry',0) or not self.metadata:
                return False
            self._mod_ru_started=True
        mod_ru_log('background.start', result='started', detail='WFCD Russian mod catalog')
        threading.Thread(target=self._warm_russian_mods,
                         name='tenno-ru-mod-descriptions',daemon=True).start()
        return True

    def mod_localization_start(self, _args):
        self._mod_ru_requested=True
        started=self._start_russian_mods()
        with self.lock:
            status=('loading' if self._mod_ru_started else
                    'ready' if self._mod_ru_catalog_ready else
                    'waiting_for_metadata' if not self.metadata else
                    'retry_cooldown' if time.time()<self._mod_ru_next_retry else 'idle')
        return {'started':started, 'requested':True, 'status':status}

    def mod_localization_log(self, args):
        # Explicit read-only IPC endpoint: bounded safe diagnostics, no secrets.
        return {'text':read_mod_ru_log(limit=min(120, max(1, int(args.get('limit', 70)))))}

    def _warm_russian_mods(self):
        # A slim local Russian subset survives offline restarts. No user data
        # is written to this cache; the large upstream pack is never saved.
        with self.lock:
            refs=[ref for ref,row in self.metadata.items() if row.get('category')=='Mods']
        mod_ru_log('background.refs', result='start', detail=f'count={len(refs)}')
        try:
            localized=load_mod_russian(refs)
            if not localized:
                with self.lock:
                    self._mod_ru_started=False
                    self._mod_ru_next_retry=time.time()+300
                mod_ru_log('background.finish', result='no_matches', detail='Retry after 300 seconds; see catalog.error above')
                send({'event':'mod_ru_status','value':{'ready':False,'status':'retry_cooldown'}})
                return
            with self.lock:
                applied=0
                for ref,ru in localized.items():
                    if ref in self.metadata and self.metadata[ref].get('category')=='Mods':
                        self.metadata[ref].update(ru)
                        applied+=1
                self._mod_ru_started=False
                if applied and hasattr(self, 'market_catalog'):
                    self.market_catalog.invalidate_names()
                self._mod_ru_catalog_ready=True
                payload=self._inventory_changed()
            mod_ru_log('background.finish', result='ready', detail=f'applied={applied} requested={len(refs)}')
            send({'event':'public_cache','value':{'source':'ru', 'inventory':payload}})
            send({'event':'mod_ru_status','value':{'ready':True,'status':'ready','count':applied}})
        except Exception as exc:
            # Do not hide the failure class from diagnostics; never log raw responses.
            with self.lock:
                self._mod_ru_started=False
                self._mod_ru_next_retry=time.time()+300
            mod_ru_log('background.error', result=type(exc).__name__, detail='Retry after 300 seconds')
            send({'event':'mod_ru_status','value':{'ready':False,'status':'retry_cooldown'}})

    def mod_localization_item(self, args):
        """Urgent, read-only, individual Russian description on double click."""
        item = self._item(string(args.get('key'), 600, 'Предмет'))
        if item is None or item_category(item) not in ('mods', 'requiem'):
            raise ValueError('Модификация не найдена')
        ref = _normalized_ref(item.game_ref)
        mod_ru_log('item.open', ref, 'started', 'Urgent translation on double click')
        with self.lock:
            record = self.metadata.get(ref)
            if not record:
                mod_ru_log('item.lookup', ref, 'missing_metadata', 'No exact WFCD ID in local catalog')
                return {'ready': False, 'reason': 'Для этой версии мода пока нет русского описания.'}
            if record.get('description_ru') or any(record.get('stats_ru') or []):
                mod_ru_log('item.lookup', ref, 'local_cache_hit', 'Russian translation available')
                return {'ready': True, 'item': self._row(item)}
            english_name = record.get('name') or item.game_name
            all_mod_refs = [key for key, row in self.metadata.items() if row.get('category') == 'Mods']
        try:
            translated = load_one_mod_russian(ref, english_name, mod_refs=all_mod_refs)
        except Exception as exc:
            mod_ru_log('item.exception', ref, type(exc).__name__, 'Urgent translation failed')
            translated = None
        if translated:
            mod_ru_log('item.finish', ref, 'ready', 'Russian translation applied')
            with self.lock:
                current = self.metadata.get(ref)
                if current is not None:
                    current.update(translated)
                    if hasattr(self, 'market_catalog'):
                        self.market_catalog.invalidate_names()
                row = self._row(item)
            send({'event': 'mod_ru_item', 'value': row})
            return {'ready': True, 'item': row}
        # A failure is terminal for this attempt. Background catalog refresh may
        # subsequently deliver the missing description via `public_cache`.
        self._mod_ru_requested = True
        started=self._start_russian_mods()
        with self.lock:
            running=self._mod_ru_started
            ready=self._mod_ru_catalog_ready
            cooldown=time.time()<self._mod_ru_next_retry
        if running:
            reason='Русский текст не найден; загружается общий справочник WFCD.'
        elif ready:
            reason='Русский перевод этого мода отсутствует в загруженном справочнике WFCD.'
        elif cooldown:
            reason='Обновление русского справочника не удалось; повтор через несколько минут.'
        else:
            reason='Русский текст не найден; обновление справочника пока не запущено.'
        mod_ru_log('item.finish', ref, 'missing', f'background_running={running} catalog_ready={ready} cooldown={cooldown} started={started}')
        return {'ready':False,'reason':reason}

    def relic_contents(self, args):
        item=self._item(string(args.get('key'),600,'Реликвия'))
        if item is None or item_category(item)!='relics':
            raise ValueError('Выбранный предмет не является реликвией')
        # Keep the canonical source name for exact tier/grade parsing in either UI language.
        original = getattr(item, 'name_en', '') or item.game_name or item.name or ''
        payload = get_relic_contents(original, item.game_ref,
                                     on_change=lambda: self._relic_tables_changed(notify=False))
        rewards = payload.get('rewards') if isinstance(payload, dict) else None
        if not isinstance(rewards, list) or not rewards:
            return payload
        catalog = getattr(self, 'catalog', None) or []
        prices = getattr(self, 'relic_prices', None)
        by_slug = getattr(self, 'market_by_slug', None) or {r.get('slug'): r for r in catalog if isinstance(r, dict)}
        enriched = []
        slugs = []
        for reward in rewards:
            row = dict(reward) if isinstance(reward, dict) else reward
            if not isinstance(row, dict):
                continue
            label = row.get('name')
            slug = None
            if payload.get('tier') == 'Requiem':
                entry = requiem_market_entry(row, by_slug)
                row.update(localized_names(row, entry))
                if entry:
                    slug = entry['slug']
                    ducats = entry.get('ducats')
                    row['ducats'] = ducats if type(ducats) is int and ducats >= 0 else None
            elif catalog and isinstance(label, str) and label.strip():
                match = best_catalog_match([label], catalog)
                if match.slug:
                    row.update(localized_names(row, by_slug.get(match.slug), {'name': match.name}))
                    slug = match.slug
                    row['ducats'] = match.ducats
            if slug:
                row['slug'] = slug
                if prices is not None:
                    try:
                        row['market'] = prices.snapshot(slug)
                    except Exception:
                        row['market'] = {'sell': None, 'buy': None, 'checked': None, 'status': 'unavailable'}
                slugs.append(slug)
            enriched.append(row)
        if slugs and prices is not None:
            try:
                prices.schedule(list(dict.fromkeys(slugs)), urgent=True)
            except Exception:
                pass
        return {**payload, **localized_names(payload, item), 'rewards': enriched}

    def state(self):
        with self.lock:
            return {'connected': self.trade.connected, 'username': self.trade.username,
                    'baro_reminders': self.sessions.baro_enabled,
                    'inventory_count': len(self.items) if self.snapshot and (
                        self.snapshot.verified_for_trading or self._restored_inventory) else None,
                    'inventory_source': self._inventory_source,
                    'inventory_saved_at': self._inventory_saved_at,
                    'verified': bool(self.snapshot and self.snapshot.verified_for_trading),
                    'sell_block_reason': snapshot_issue(self),
                    'cached_inventory': bool(self.snapshot and self._restored_inventory and
                                             not self.snapshot.verified_for_trading),
                    'catalog_count': len(self.catalog), 'auto': self.auto,
                    'synced': self.snapshot.synced_utc if self.snapshot else '',
                    'orders_count': len(self.orders), 'relic_auto': self._relic_status()}

    def _item(self, key):
        with self.lock:
            return next((item for item in self.items if item.key == key), None)

    def _row(self, item, *, details=True):
        meta = self.metadata.get(_normalized_ref(item.game_ref)) or self.metadata.get(item.game_ref.lower())
        # Only exact matches may supply titles. A candidate slug is for reference prices/art.
        names = inventory_names(item, self.metadata, self.market_by_id.get(item.market_id))
        category = item_category(item)
        catalog_row = (self.market_by_id.get(item.market_id) if item.market_id else None) or self.market_by_slug.get(item.market_candidate_slug)
        # Cached once per WFCD dictionary, not once per item row.
        if self._art_index_source is not self.metadata:
            index = build_parent_art_index(self.metadata)
            self._art_index = index
            self._art_index_source = self.metadata
        if category in ('mods', 'requiem'):
            meta = meta or {}
            if not meta.get('imageName') or not meta.get('rarity'):
                visual = mod_display_metadata(item, catalog_row, self._art_index)
                meta = {**meta, **{k: v for k, v in visual.items() if not meta.get(k)}}
        elif not meta:
            from item_metadata import metadata_by_name
            meta = metadata_by_name(self.metadata, item.name)
        art = inventory_art_candidates(item, meta, catalog_row, self._art_index)
        if not details:
            # Full publication eligibility and descriptions belong to one selected
            # detail. Keep image fallbacks (especially lenses/recipe components).
            return {**names, 'source': item.source,
                    'game_ref': item.game_ref, 'category': category, 'type': meta.get('type'),
                    'quantity': item.quantity, 'slug': item.slug, 'market_id': item.market_id,
                    'market_link_slug': item.slug or item.market_candidate_slug,
                    'image': art[0] if art else None, 'images': art,
                    'ru_description_ready': bool(meta.get('description_ru') or any(meta.get('stats_ru') or [])),
                    **self._quote_fields(item)}
        # Same per-item safety rules as make_draft(manual_check=True):
        # never infer missing charges, variants, or WFM IDs from a quote.
        publish_eligible, publish_block_reason = eligible(item, manual_check=True)
        return {'key': item.key, **names,
                'wiki_query': names['name_en'] or item.game_name or names['name'],
                'market_link_slug': item.slug or item.market_candidate_slug,
                'price_reference_only': bool(not item.market_id and item.market_candidate_slug),
                'price_scope': getattr(item,'price_scope','online'), 
                'game_ref': item.game_ref, 'source': item.source, 'category': category,
                'quantity': item.quantity, 'equipped': item.equipped_quantity,
                'rank': item.rank, 'charges': item.charges, 'slug': item.slug, 'market_id': item.market_id,
                'sell': item.sell_unit, 'buy': item.buy_unit, 'price_checked': item.price_checked,
                'tradable': item.tradable,
                'publish_eligible': publish_eligible,
                'publish_block_reason': '' if publish_eligible else publish_block_reason,
                'auto_mod_tradeable': auto_confirm_synced_mod(
                    item, bool(self.snapshot and self.snapshot.verified_for_trading)),
                'image': art[0] if art else None, 'images': art,
                'rarity': meta.get('rarity'), 'type': meta.get('type'),
                'fusion_limit': meta.get('fusionLimit'),
                'polarity': meta.get('polarity'), 'base_drain': meta.get('baseDrain'),
                'description': meta.get('description_ru') or '',
                'stats': meta.get('stats_ru') or [],
                'ru_description_ready': bool(meta.get('description_ru') or any(meta.get('stats_ru') or []))}

    @staticmethod
    def _quote_fields(item):
        return {'key': item.key, 'sell': item.sell_unit, 'buy': item.buy_unit,
                'price_checked': item.price_checked, 'price_scope': getattr(item,'price_scope','online')}

    def _emit_quote(self, item):
        with self.lock:
            # A slow fetch for a replaced snapshot must not patch a same-key
            # item in the new inventory. Only price fields cross this boundary.
            if self._item(item.key) is item:
                packet = {'event':'price','value':self._quote_fields(item)}
                # Only a verified, single-unit online quote for this exact
                # unranked, uncharged reward can also update the relic planner.
                if (item.slug in self._relic_rewards and item.market_id
                        and self.market_by_slug.get(item.slug, {}).get('id') == item.market_id
                        and item.rank is None and item.charges is None and not item.variant_unhandled
                        and type(item.sell_per_trade) is int and item.sell_per_trade == 1
                        and packet['value']['price_scope'] == 'online'):
                    packet.update(relic_slug=item.slug, relic_revision=self._relic_revision)
                send(packet)

    def _inventory_changed(self):
        return {'invalidated': True, 'state': self.state()}

    def inventory(self, args=None):
        if args and args.get("liquidity_only") is True:
            return liquidity(self)
        with self.lock:
            if args and args.get('valuation_only') is True:
                items, catalog = self.items, self.catalog
                if not catalog and items:
                    # Startup may race the background catalog warmup. Keep this read local.
                    catalog, _ = read_catalog_cache(CACHE_DIR)
                    if catalog:
                        items = [copy(item) for item in items]
                        attach_catalog(items, catalog, metadata=self.metadata)
                stats = self.valuation.calculate(items, self.metadata, self.price_cache,
                                                 bound=bool(catalog))
                return {'valuation': stats, 'state': self.state()}
            result = query_inventory(self.items, args or {}, lambda item: self._row(item, details=False),
                                     metadata=self.metadata)
            return {**result, 'state': self.state()}

    def _inventory_result(self, args):
        # Old callers still get {items,state} for a bounded first page. The
        # current renderer re-queries its current filters after a bulk change.
        return self._inventory_changed() if args.get('invalidate_only') is True else self.inventory()

    def _bind_catalog(self, items=None):
        items = self.items if items is None else items
        # Inventory replacements and catalog/metadata bindings change the
        # identity of rewards. Price-only updates never invalidate the tables.
        self._relic_revision += 1
        self._relic_rewards = frozenset()
        if getattr(self, '_public_cache_started', False) and items and not self.metadata:
            self._ensure_metadata_warm()
        if not items:
            return
        if self.metadata:
            apply_item_metadata(items, self.metadata)
        if self.catalog:
            attach_catalog(items, self.catalog, metadata=self.metadata)
            for item in items:
                self.price_cache.apply(item)
        elif self.metadata:
            for item in items:
                apply_names(item, self.metadata.get(_normalized_ref(item.game_ref)))

    def sessions_events(self, args):
        action = args.get('action')
        if action == 'balance_page':
            return self.stock_changes.balances(args)
        if action in ('stock_page', 'stock_tag'):
            return self.stock_changes.page(args, self.metadata)
        if action == 'stock_reset':
            with self._sales_lock, self.lock:
                return self.stock_changes.reset(args, self.snapshot, self.metadata)
        if action == 'loot_search':
            return loot_bridge.search(self, args)
        if action == 'manual':
            args = dict(args)
            item = loot_bridge.manual(self, args.get('item'))
            args['item'] = dict(item, rarity=args.pop('rarity', None))
        if action == 'confirm':
            return self.sessions.handle(args, getattr(self, '_farm_world', None),
                                        enrich=lambda slot, grade: loot_bridge.enrich(self, slot, grade))
        result = self.sessions.handle(args, getattr(self, '_farm_world', None))
        if args.get('action') == 'settings':
            send({'event': 'calendar_settings', 'value': self.sessions.baro_enabled})
        return result

    @staticmethod
    def _calendar_alert(title, body):
        if not native_toast(title, body):
            send({'event': 'calendar_alert', 'value': f'{title} · {body}'})

    def farm_snapshot(self, args):
        from features.farm_routes.transport import read_page
        return read_page(self, args)

    def collection_snapshot(self, args, cancelled=None):
        from features.collection_crafting.projection import collection_snapshot
        if args.get('planner') is not True:
            result = collection_snapshot(self, local_only=args.get('local_only') is True)
            if args.get('warm_only') is True:
                # Farm and goals only need to know when to re-read their projections.
                return dict(count=len(result['items']), failed=result['failed'], stale=result['stale'])
            return result

        # A cancelled cold load can leave usable recipes but missing categories.
        # Resume those from disk on return before requesting missing files.
        for local in (True, False):
            if cancelled and cancelled.is_set():
                return {'cancelled': True}
            result = collection_snapshot(self, local_only=local, cancelled=cancelled)
            if cancelled and cancelled.is_set():
                return {'cancelled': True}
            # A matching offline result must not prevent recovery on a later visit.
            if local and (result['failed'] or not result['items'] or result['stale']):
                continue
            if args.get('craft_details') is True:
                from features.collection_crafting.projection import craft_details
                craft_details(self, result)
                if cancelled and cancelled.is_set():
                    return {'cancelled': True}
            # Category workers finish in arbitrary order. Include stock, labels,
            # recipes and freshness in the validator, not just the sync fingerprint.
            result['items'].sort(key=lambda row: row['id'])
            result['failed'].sort()
            version = hashlib.sha256(json.dumps(result, sort_keys=True, ensure_ascii=False,
                                                 separators=(',', ':')).encode()).hexdigest()
            if version == args.get('known'):
                return {'unchanged': True}
            return dict(result, version=version)

    @_serial_sales
    def goal_snapshot(self, args):
        from features.goal_engine.versions import finances, read
        result = read(self, args, CACHE_DIR)
        finances(self, result)
        return result

    @_serial_sales
    def goal_money(self, args):
        if (not isinstance(args, dict) or set(args) != {'action'}
                or args['action'] not in ('start', 'pause', 'resume')):
            raise ValueError('Проверь действие денежной цели.')
        return self.goal_ledger.capture(self.sessions, args['action'])

    def build_validate(self, args):
        from features.build_completeness import check_build
        return check_build(self, args)

    def build_catalog(self, args):
        from features.build_completeness import prepare_catalog
        return prepare_catalog(self, args)

    def build_snapshot(self, args):
        from features.build_completeness import read_page
        return read_page(self, args)

    def _relic_tables_changed(self, *, notify=True):
        """A changed shared table (including a separate guide-window read) invalidates its generation."""
        with self.lock:
            self._relic_revision += 1
            self._relic_rewards = frozenset()
            revision = self._relic_revision
        if notify:
            send({'event':'relic_tables_changed', 'relic_revision':revision})

    def relic_snapshot(self, args):
        from relic_planner_v2.bridge import relic_snapshot
        from relic_planner_v2.context import reward_context
        if 'reward_slugs' in args:
            slugs = args['reward_slugs']
            if not isinstance(slugs, list) or len(slugs) > 4 or any(type(s) is not str or len(s) > 128 for s in slugs):
                raise ValueError('Некорректные награды')
            return reward_context(self, set(slugs), equipment=args.get('equipment') is True)
        with self.lock:
            if type(args.get('known_revision')) is int and args['known_revision'] == self._relic_revision:
                return {'revision': self._relic_revision, 'unchanged': True}
        result = relic_snapshot(self)
        if args.get('advice') is True:
            result['context'] = reward_context(self, set(result['prices']), equipment=True)
        with self.lock:
            if self._relic_revision == result['revision']:
                self._relic_rewards = frozenset(result['prices'])
        return result

    @_serial_sales
    def craft_reserve_preview(self, args):
        from features.collection_crafting.reserves import preview
        return preview(self, args, CACHE_DIR / 'sale_reserves_v1.json')

    @_serial_sales
    def craft_reserve_confirm(self, args):
        from features.collection_crafting.reserves import confirm
        result = confirm(self, args, CACHE_DIR / 'sale_reserves_v1.json')
        if result['changed']:
            send({'event': 'inventory_changed'})
        return result

    def item_database(self, args):
        from item_database import DatabaseView, database_query, guide_catalog, load_database, market_links
        # Public WFCD read-only catalog; never modify trading inventory.
        local_only = args.get('local_only') is True
        guide = args.get('guide_only') is True
        if guide and 'guide_relic' in args:
            from relic_planner_v2.bridge import guide_relic_tables
            return guide_relic_tables(self, args['guide_relic'], local_only=local_only)
        if not guide:
            query = database_query(args)
            if 'revision' in args:
                revision = number(args['revision'], 1, 2**31 - 1, 'Версия справочника')
                with self.lock:
                    view = getattr(self, '_database_view', None)
                    current = view and view.revision == revision
                    if args.get('release') is True:
                        if current:
                            self._database_view = None
                        return {}
                if not current:
                    raise ValueError('Справочник изменился. Обновите базу предметов.')
                if 'detail_ref' in args:
                    return view.detail(string(args['detail_ref'], 1024, 'Предмет'))
                return view.page(*query)
            if 'detail_ref' in args or 'release' in args:
                raise ValueError('Сначала откройте базу предметов')
            # Reserve the generation before I/O. A slow old screen cannot replace a newer one.
            with self.lock:
                revision = self._database_revision = getattr(self, '_database_revision', 0) + 1
        stale = []
        rows, failed = load_database(refresh=args.get('refresh') is True, local_only=local_only, stale=stale)
        with self.lock:
            market = self.catalog  # installed as a whole; never mutated in place
            snapshot = None if guide else self.snapshot
        # Reuse public WFM disk cache if the asynchronous warmup is pending.
        if not market:
            market = read_catalog_cache(CACHE_DIR)[0] or []
        # Reuse the existing WFCD Russian locale pack, keyed by canonical asset ID.
        from mod_localization import load_mod_russian
        refs = [_normalized_ref(row['ref']) for row in rows if row['ref'].startswith('/Lotus/')]
        translations = {}
        if guide:
            refs.extend(_normalized_ref(entry['gameRef']) for entry in market
                        if isinstance(entry, dict) and isinstance(entry.get('gameRef'), str)
                        and entry['gameRef'].startswith('/Lotus/'))
        if refs:
            translations = load_mod_russian(refs, cache_only=local_only or bool(failed) or bool(stale))
            for row in rows:
                localized = translations.get(_normalized_ref(row['ref']), {})
                if localized.get('name_ru'):
                    row['name_ru'] = localized['name_ru']
                # Exact game ID only. Keep the original name for EN search and WFM.
                row['description_ru'] = localized.get('description_ru') or ''
        rows = market_links(rows, market)
        if guide:
            from item_database import extend_guide_market
            from relic_planner_v2.bridge import guide_relic_rows
            rows.extend(guide_relic_rows(market))
            extend_guide_market(rows, market, translations)
            return guide_catalog(rows, args.get('known_revision'), failed, stale)
        view = DatabaseView(revision, rows, failed, stale, snapshot)
        with self.lock:
            if revision == self._database_revision:
                self._database_view = view
        return view.page(*query)

    def sync_catalog(self, args):
        self._refresh_market_catalog()
        return self._inventory_result(args)

    def metadata_refresh(self, _):
        count, errors = self._resolve_item_metadata()
        return {'rows': count, 'errors': errors}

    def import_inventory(self, args):
        epoch = self._history_epoch
        source = Path(string(args.get('path'), 1000, 'Путь инвентаря'))
        if not source.is_file(): raise ValueError('Файл инвентаря не найден')
        return self._accept_inventory(load_inventory_file(source), args, scope_epoch=epoch)

    def sync_helper(self, args):
        epoch = self._history_epoch
        location = str(args.get('helper_path') or '')
        helper = ensure_helper(location or None)
        return self._accept_inventory(acquire_with_helper(helper), args, source='helper', scope_epoch=epoch)

    def _accept_inventory(self, snapshot, args, *, source='file', scope_epoch=None):
        # Import time, file mtime, and a changed digest are not evidence of
        # new stock. Retain the cutoff even after a newer sync (rollback).
        with self._sales_lock, self.lock:
            if scope_epoch is not None and scope_epoch != self._history_epoch:
                raise ValueError('Аккаунт изменился во время получения инвентаря. Синхронизируй его заново.')
            # A completed manual sync takes precedence over any linked-file worker.
            if source != 'events' and hasattr(self, 'game'):
                self.game.detach()
            observer = getattr(self, 'stock_changes', None)
            if (not snapshot.verified_for_trading and self.snapshot
                    and (self.snapshot.verified_for_trading or self._restored_inventory)):
                # Preserve the ledger's preview diagnostic, never replace known stock.
                if observer is not None:
                    observer.accept(snapshot)
                return {'preview_ignored': True, 'rivens': [], **self._inventory_result(args)}
            cutoff = self._sales_changed_at
            dirty = (not snapshot.verified_for_trading or not snapshot.fingerprint
                     or cutoff < 0 or (cutoff > 0 and not cutoff < snapshot.game_sync <= time.time()))
            previous = (self.items, self.snapshot, getattr(self, '_restored_inventory', False),
                        getattr(self, '_sales_dirty', False), self._relic_revision, self._relic_rewards,
                        self._inventory_source, self._inventory_saved_at)
            self._inventory_source = source
            self._inventory_saved_at = datetime.now(timezone.utc).isoformat() if snapshot.verified_for_trading else ''
            self.items = snapshot.items
            self.snapshot = snapshot
            self._restored_inventory = False
            self._sales_dirty = dirty
            try:
                # Every snapshot is freshly parsed: never substitute old objects
                # solely because their quantities match. Public catalog caches
                # are already loaded; only changed rows are emitted by the runtime.
                self._bind_catalog()
                result = self._inventory_result(args)
                result['rivens'] = display_rivens(snapshot.rivens, self.metadata) if snapshot.verified_for_trading else []
                if snapshot.verified_for_trading:
                    save_last_snapshot(snapshot)
            except Exception:
                (self.items, self.snapshot, self._restored_inventory, self._sales_dirty,
                 self._relic_revision, self._relic_rewards,
                 self._inventory_source, self._inventory_saved_at) = previous
                raise
            self._clear_plan()
            if observer is not None:
                observer.accept(snapshot)
        # One existing event; unrelated stock/reserve invalidations do not update this ledger.
        send({'event': 'inventory_changed', 'observations': True, **({'automatic':True} if source == 'events' else {})})
        return result

    def price(self, args):
        key = string(args.get('key'), 600, 'Предмет')
        it = self._item(key)
        if not it: raise ValueError('Предмет не найден в текущем инвентаре')
        if not self.price_cache.get(it, fresh=True):
            self._refresh_inventory_price(it)
        return self._row(it)

    def price_urgent(self, args):
        """Immediate read-only quote for a double-click, independent of FIFO queue.

        Results update the same disk cache and push to UI; no publication is made.
        """
        key=string(args.get('key'),600,'Предмет')
        item=self._item(key)
        if item is None:raise ValueError('Предмет не найден в инвентаре')
        if not (item.slug and item.market_id or item.market_candidate_slug):
            raise ValueError('Этот предмет не найден среди товаров WFM; цена отсутствует')
        if not (self.price_cache.get(item,fresh=True) and (item.best_sell is not None or item.best_buy is not None)):
            self._refresh_inventory_price(item)
        with self.lock:
            if self._item(key) is not item:
                raise ValueError('Инвентарь изменился; повтори проверку цены')
            self._emit_quote(item)
            return self._quote_fields(item) if args.get('quote_only') is True else self._row(item)

    def inventory_market(self, args):
        """Read-only market peers for an actual synced inventory row.

        Never accept an arbitrary WFM slug from the renderer, or expose WFM
        credentials. A unique market ID is preferred; inferred name matches
        can provide reference-only quotes but cannot authorize publication.
        """
        key = string(args.get('key'),600,'Предмет')
        with self.lock:
            item = self._item(key)
            username = self.trade.username
        if item is None:
            raise ValueError('Предмет отсутствует в синхронизированном инвентаре')
        if not item.market_id and not item.market_candidate_slug:
            raise ValueError('Предмет не сопоставлен с товаром WFM')
        return self.public_order_market.fetch(
            item_id=item.market_id,
            slug=item.market_candidate_slug if not item.market_id else '',
            own_name=username, exact_variant=is_requiem_mod(item), **inventory_quote_variant(item))

    def order_market(self, args):
        """Read live listings for a verified owned order, never query an arbitrary URL."""
        order_id=string(args.get('id'),128,'ID ордера')
        with self.lock:
            order=next((o for o in self.orders if str(o.get('id'))==order_id),None)
        if not order:
            raise ValueError('Ордер не найден среди загруженных объявлений')
        item_id=order.get('itemId')
        if not isinstance(item_id,str):
            raise ValueError('У ордера отсутствует WFM ID предмета')
        result=self.public_order_market.fetch(item_id=item_id,
            rank=order.get('rank'),charges=order.get('charges'),subtype=order.get('subtype'),
            own_name=self.trade.username)
        # Advice is read-only; comparing a SELL order with BUY quotes is unsafe.
        result = dict(result)
        result['price_guidance'] = price_guidance(result, own_price=order.get('platinum'),
            own_per_trade=order.get('perTrade') or 1, side=order.get('type'))
        return result

    def prices_start(self, args):
        """Queue visible prices without blocking the renderer; one WFM worker.

        Refresh stays opt-in for forced reload; ordinary navigation reuses a
        30 minute TTL and never queues the entire (often 1k+) inventory.
        """
        keys = args.get('keys')
        if not isinstance(keys,list) or len(keys)>250:
            raise ValueError('Ожидается список до 250 предметов')
        if args.get('force') not in (True, False, None) or args.get('priority') not in (True,False,None):
            raise ValueError('Некорректный режим обновления цен')
        force = args.get('force') is True
        priority = args.get('priority') is True
        queued=0
        with self.lock:
            by_key={item.key:item for item in self.items}
            for key in keys:
                if not isinstance(key,str) or len(key)>600:continue
                item=by_key.get(key)
                if not item or not (item.slug and item.market_id or item.market_candidate_slug):continue
                if not force and self.price_cache.get(item,fresh=True):continue
                if item.key in self._price_pending:
                    if priority:self._price_priority.put((item.key,force))
                    continue
                self._price_pending.add(item.key)
                (self._price_priority if priority else self._price_queue).put((item.key,force))
                queued+=1
        return {'queued':queued,'requested':len(keys)}

    def _refresh_inventory_price(self, item):
        # A unique exact-name match may provide a READ-ONLY price even where
        # gameRef is missing. Never give that item a sellable market ID.
        if item.slug and item.market_id:
            fetch_top_orders(item)
        elif item.market_candidate_slug:
            if item.rank not in (None,0) and not isinstance(item.max_rank,int):
                raise ValueError('Для ранговой модификации нет точной ценовой вариации WFM')
            reference=replace(item, slug=item.market_candidate_slug)
            fetch_top_orders(reference)
            item.best_sell=reference.best_sell
            item.best_buy=reference.best_buy
            item.sell_per_trade=reference.sell_per_trade
            item.buy_per_trade=reference.buy_per_trade
            item.price_checked=reference.price_checked
        else:
            raise ValueError('Нет проверенного соответствия каталогу WFM')
        # /top contains only online offers. If empty, a single public read
        # obtains visible offers (including offline users) without guessing a price.
        item.price_scope='online'
        if item.best_sell is None and item.best_buy is None:
            summary=self.public_order_market.fetch(
                item_id=item.market_id if item.market_id else '',
                slug=item.slug if item.market_id else item.market_candidate_slug,
                exact_variant=is_requiem_mod(item), **inventory_quote_variant(item))
            item.best_sell=summary['best_sell'] if summary['best_sell'] is not None else summary['best_sell_visible']
            item.best_buy=summary['best_buy'] if summary['best_buy'] is not None else summary['best_buy_visible']
            if item.best_sell is not None or item.best_buy is not None:
                item.sell_per_trade=item.buy_per_trade=1
                item.price_scope='visible'
        self.price_cache.save(item)

    def _watch_inventory_prices(self):
        while not self.stopping.is_set():
            source=self._price_priority
            try:
                key, force=source.get_nowait()
            except queue.Empty:
                source=self._price_queue
                try:
                    key, force=source.get(timeout=0.35)
                except queue.Empty:
                    continue
            try:
                item=self._item(key)
                if not item or not (item.slug and item.market_id or item.market_candidate_slug):continue
                # A high-priority click can supersede a queued background check.
                # Its old background entry is discarded when processed later.
                if not force and self.price_cache.get(item,fresh=True):continue
                self._refresh_inventory_price(item)
                self._emit_quote(item)
            except Exception as exc:
                send({'event':'price_failed','value':{'key':key,'message':str(exc)[:160] or 'Цена WFM недоступна'}})
            finally:
                with self.lock:
                    self._price_pending.discard(key)
                source.task_done()

    def prices(self, args):
        # Compatibility with old callers. This command now schedules updates
        # and returns immediately, rather than waiting through 30+ API calls.
        limit=number(args.get('limit',30),1,100,'Лимит')
        with self.lock:
            keys=[x.key for x in self.items if (x.slug or x.market_candidate_slug) and x.quantity>0][:limit]
        return self.prices_start({'keys':keys, 'force':True})

    def detail(self, args):
        key = string(args.get('key'), 600)
        with self.lock:
            item = self._item(key)
            if item is None: raise ValueError('Предмет не найден')
            row = self._row(item)
            if item.market_id:
                # Only a local upper bound. Market preview/confirm still check
                # every set commitment and the latest private SELL orders.
                try:
                    book = ReserveBook(CACHE_DIR / 'sale_reserves_v1.json')
                    reserved, _ = book.requested(item)
                    row['item_reserve_limit'] = max(0, item.quantity - reserved)
                    if row['publish_eligible'] and not row['item_reserve_limit']:
                        row.update(publish_eligible=False, publish_block_reason='Все копии в резерве.')
                except ValueError as exc:
                    row.update(publish_eligible=False, publish_block_reason=str(exc))
                market = next((x for x in self.catalog if x.get('id') == item.market_id), None)
                if market: row['market_image'] = market_media(market)
            return row

    @_serial_sales
    def login(self, args):
        # Main process sends JWT from a warframe.market-only cookie; never to renderer.
        token = string(args.get('token'), 15000, 'Токен')
        self.trade.connect_with_token(token)
        try:
            self._select_history(self.trade.history_scope)
        except Exception:
            self.trade.disconnect()
            self.presence.disconnect()
            self._clear_plan()
            raise
        self._clear_plan()
        try:
            self.presence.disconnect()
            self.presence = WFMStatusClient(lambda name, detail: send({'event':'presence','value':{'name':name,'detail':detail}}))
            self.presence.connect(token)
        except Exception:
            pass  # Order authentication remains independent of presence WS.
        return self.state()

    def _select_history(self, scope):
        # The offline journal and its legacy JSON have no verified WFM identity.
        # Never silently assign them to the first user who signs in.
        if scope == getattr(self, '_history_scope', ''):
            return
        directory = CACHE_DIR / 'accounts' / scope if scope else CACHE_DIR
        journal = TradeJournal(directory / 'history.json') if scope else TradeJournal()
        costs = CostBasis(directory / 'costs.json') if scope else CostBasis()
        sessions = SessionBook(directory / 'sessions_v1.json', journal, costs)
        goals = GoalLedger(directory / 'goal_cash_v2.json')
        with self.sessions.lock:
            # Opening another scope must not inherit elapsed time, private
            # history, recovery rows, pending loot attribution or profit goals.
            old = self.sessions
            if not old.problem and old.running_id():
                try:
                    old.handle({'action':'pause', 'id':old.running_id()})
                except (OSError, ValueError):
                    # Even if the old checkpoint is read-only, keep identities separate.
                    send({'event':'notice','value':'Не удалось сохранить время прежней сессии. Последняя запись сохранена.'})
            with self.lock:
                self.sessions, self.journal, self.costs, self.goal_ledger = sessions, journal, costs, goals
                self._history_scope, self._goal_income = scope, None
                self.stock_changes = StockChanges(directory / 'loot_stock_v1.sqlite')
                self._history_epoch += 1
                if hasattr(self, 'game'):
                    self.game.detach()
                if scope:
                    if getattr(self, '_last_wfm_scope', scope) != scope:
                        # Keep files intact, but never offer A's active stock to B.
                        self.items, self.snapshot, self._restored_inventory = [], None, False
                        self._inventory_source = self._inventory_saved_at = ''
                        self._relic_revision += 1
                        self._relic_rewards = frozenset()
                    self._last_wfm_scope = scope
                self._goal_cache = self._goal_orders = None
                self.orders, self.inquiries, self.desk.rows = [], [], []
                self.market_orders.pending = None
                self.consumed.clear()

    @_serial_sales
    def logout(self, _):
        self._clear_plan()
        self.trade.disconnect()
        self._select_history('')
        self.presence.disconnect()
        with self.lock: self.orders = []
        return self.state()

    def _order_names(self, record, local):
        ref = record.get('gameRef') or (local.game_ref if local else '')
        meta = self.metadata.get(_normalized_ref(ref)) if isinstance(ref, str) and ref else None
        return localized_names(record, local, meta, fallback='')

    def _item_names(self, order):
        # Search aliases must never broaden automatic matching of completed trades.
        item_id = str(order.get('itemId') or '')
        with self.lock:
            entry = next((r for r in self.catalog if r.get('id') == item_id), {})
            local = next((i for i in self.items if i.market_id == item_id), None)
            names = self._order_names(entry, local)
            return [n for n in (names['name_en'], names['name_ru']) if n]

    def _order_rows(self):
        with self.lock:
            originals = list(self.orders)
            catalog_index = {r.get('id'):r for r in self.catalog if isinstance(r,dict) and r.get('id')}
            local_index = {i.market_id:i for i in self.items if i.market_id}
        result = []
        for order in originals:
            row = dict(order)
            item_id = str(order.get('itemId') or '')
            record = catalog_index.get(item_id) or {}
            local = local_index.get(item_id)
            names = self._order_names(record, local)
            row.update(names)
            row['display_name'] = names['name'] or 'Неизвестный предмет'
            row['ru_name'] = names['name_ru']
            if isinstance(row.get('subtype'), str):
                row['subtype_label'] = subtype_label(row['subtype'], record.get('subtypes'))
            # The UI may link only an actual catalog-verified item slug, never
            # build a URL from the order's display name or an arbitrary ID.
            row['market_slug'] = (record.get('slug') if isinstance(record.get('slug'),str)
                                  else local.slug if local and local.market_id==item_id else '')
            result.append(row)
        return result

    def orders_list(self, _):
        if not self.trade.connected: raise ValueError('Сначала войди в WFM')
        with self.trade.order_lock():
            orders = self.trade.my_orders()
            with self.lock:
                self.orders = orders
                self._goal_orders = (orders, self.trade.session_revision, time.time())
            return {'orders': self._order_rows(), 'state':self.state()}

    def _after_order_mutation(self, confirmation):
        self._goal_orders = None
        # The WFM client already verified the write; reloading the display
        # list is independent and must not invite a second mutation.
        try:
            return {**self.orders_list({}), 'mutation_confirmed': True}
        except Exception:
            return {'mutation_confirmed': True, 'refresh_warning':
                    f'{confirmation}, но список не удалось загрузить. Обнови ордера, не повторяй действие.'}

    @_serial_sales
    def update_order(self, args):
        oid = string(args.get('id'), 128, 'ID ордера')
        price = args.get('platinum'); qty = args.get('quantity')
        if price is not None: number(price, 1, 900000, 'Цена')
        if qty is not None: number(qty, 1, 9999, 'Количество')
        self.trade.update_order(oid, platinum=price, quantity=qty, check_sell=self._check_sell_edit)
        return self._after_order_mutation('Ордер обновлён')

    @_serial_sales
    def close_order(self, args, *, reviewed=None):
        if reviewed is not None:
            # MarketOrders consumed the one-use ticket under both locks.
            # Its verified submit owns the single POST and wfm_changed entry.
            result = self.market_orders._submit(reviewed)
            if reviewed.inquiry or reviewed.exchange:
                with self.lock:
                    for row in self.desk.rows:
                        if (row['id'] == reviewed.inquiry or
                                (reviewed.exchange and row.get('exchange') == reviewed.exchange)):
                            if result['mutation_confirmed']:
                                row.update(closed=True, status='done', exchanged=reviewed.body['quantity'],
                                           actual_total=reviewed.actual_total,
                                           before=reviewed.before['quantity'],
                                           remaining=reviewed.before['quantity'] - reviewed.body['quantity'])
                            else:
                                row['uncertain'] = True
                            break
            return result
        oid = string(args.get('id'), 128, 'ID ордера')
        qty = number(args.get('quantity'),1,9999,'Проданное количество')
        # UI explicit confirmation required; no silent auto-repeat after ambiguous failure.
        before = next((o for o in self.trade.my_orders() if str(o.get('id')) == oid), None)
        try:
            self.trade.close_order(oid, qty)
        except MarketUncertainError:
            self._invalidate_sales()
            raise
        if before and before.get('type') == 'sell':
            self._invalidate_sales()
        self.journal.add('wfm_changed', order_id=oid,operation='close',before=before,
                         quantity=qty,status='confirmed')
        return self._after_order_mutation('Обмен подтверждён')

    @_serial_sales
    def delete_order(self, args):
        oid = string(args.get('id'),128,'ID ордера')
        self.trade.delete_order(oid)
        self.journal.add('wfm_changed',order_id=oid,operation='delete',status='confirmed')
        return self._after_order_mutation('Ордер удалён')

    def _invalidate_sales(self):
        self._sales_dirty = True
        self._clear_plan()
        self._sales_changed_at = max(int(time.time()), self._sales_changed_at)
        try:
            _atomic_json(self._sale_path, {'sold_at': self._sales_changed_at})
        except (OSError, ValueError):
            # A completed or uncertain remote write must never invite a retry.
            send({'event': 'notice', 'value': 'Не удалось сохранить блокировку продаж на диск. '
                  'Не повторяй обмен. После перезапуска нужен новый снимок из игры.'})

    def _clear_plan(self):
        self._prepared = []
        self._allocation = {}
        self._plan_id = ''
        self._plan_rows = []

    def _sale_stock(self, orders, args=None, *, orders_known=True, market_item=None):
        """Use only owned items, local rules and verified catalog IDs. Never alter Item stock."""
        with self.lock:
            items = [copy(i) for i in self.items]
            catalog = self.catalog
            metadata = self.metadata
        rules = ReserveBook(CACHE_DIR / 'sale_reserves_v1.json')
        details = load_detail_cache()
        catalog_by_id = {row['id']: row for row in catalog if isinstance(row.get('id'), str)}
        for item in items:
            names = inventory_names(item, metadata, catalog_by_id.get(item.market_id))
            item.name, item.name_ru, item.name_en = names['name'], names['name_ru'], names['name_en']
            item.aliases = names['aliases']
            if not item.slug or not item.market_id:
                continue
            cached = details.get(item.slug)
            if cached and item.tradable is not False:
                apply_item_detail(item, cached.get('detail'))
            # Resolve the selected variant on a private copy. Never override an explicit ban.
            if (market_item and market_item.get('item_id') == item.market_id
                    and market_item.get('slug', item.slug) == item.slug and item.tradable is not False
                    and market_item.get('stale') is False and market_item.get('tradable') is True):
                apply_item_detail(item, dict(tradable=True, bulkTradable=market_item.get('bulk') is True,
                    maxRank=market_item.get('max_rank'),
                    maxCharges=market_item.get('max_charges'), setRoot=market_item.get('set_root', False),
                    subtypes=market_item.get('subtypes'), maxAmberStars=market_item.get('max_amber_stars'),
                    maxCyanStars=market_item.get('max_cyan_stars')))
            price = self.price_cache.get(item, fresh=True)
            if isinstance(price, dict) and price['timestamp'] > (item.price_checked or 0):
                self.price_cache.apply(item)
        # Keep a just-checked set visible even when the player owns none of its parts yet.
        selected = set(rules.sets)
        if self._inspected_set:
            selected.add(self._inspected_set)
        groups = self._prime_sets.rows(catalog, items, orders, self.price_cache, selected=selected)
        if args:
            previous = rules.items, rules.sets
            rules.change(args, items, groups)
            if previous != (rules.items, rules.sets):
                send({'event': 'inventory_changed'})
        stock = SaleStock(items, orders, groups, rules, orders_known=orders_known, catalog=catalog)
        if self._sales_dirty:
            stock.warning = 'После игрового обмена синхронизируй инвентарь заново'
        return stock

    def _check_sell_edit(self, order, quantity, orders):
        variant = {k: order[k] for k in ('rank', 'charges', 'subtype', 'amberStars', 'cyanStars')
                   if order.get(k) is not None}
        limit, reason = sell_capacity(self, order.get('itemId'), variant, orders, exclude_id=order['id'])
        if quantity > limit:
            raise ValueError(f'Лимит SELL — {limit} шт. {reason}')

    def _submit_sales(self, drafts, snapshot, kind, allocation=None):
        if not self.trade.connected:
            raise ValueError('Сначала войди в Warframe Market')
        require_snapshot(self)
        token = snapshot.fingerprint

        def current():
            return self.snapshot is snapshot and snapshot.fingerprint == token and not snapshot_issue(self)

        def preflight(orders):
            if not current():
                raise ValueError('Инвентарь изменился. Синхронизируй его и пересчитай план')
            stock = self._sale_stock(orders)
            if stock.warning:
                raise ValueError(stock.warning)
            if kind == 'top':
                # Recompute the *whole* allocation, including virtual sets and all hidden SELLs.
                def signature(rows):
                    return [(d.item_key, d.market_id, d.rank, d.charges, d.quantity, d.platinum) for d in rows]
                if signature(drafts) != signature(stock.recommend(token)) or allocation != stock.allocation():
                    raise ValueError('Изменились запасы, резервы, цены или ордера. Пересчитай план')
            requested = {}
            for draft in drafts:
                key = draft.item_key
                requested[key] = requested.get(key, 0) + draft.quantity
                stock.check_quantity(key, requested[key])
            return stock.items

        self._goal_orders = None
        result = publish_batch(self.trade, drafts, {}, token, is_current=current, preflight=preflight)
        return {'results':[{'name':d.name,'status':status,'note':note} for d,status,note in result]}

    @_serial_sales
    def publish(self, args):
        key = string(args.get('key'),600,'Предмет')
        qty = number(args.get('quantity'),1,9999,'Количество')
        price = number(args.get('platinum'),1,900000,'Цена')
        with self.lock:
            it = self._item(key)
            snapshot = self.snapshot
        require_snapshot(self)
        if it is None: raise ValueError('Предмет не найден')
        draft = make_draft(it, snapshot.fingerprint, platinum=price, quantity=qty,
                           manual_check=True, manual_price=True)
        return self._submit_sales([draft], snapshot, 'single')

    @_serial_sales
    def plan(self, args):
        # Page the immutable projection only, never recompute a draft while paging.
        if 'offset' in args:
            offset = number(args['offset'], 1, len(self._plan_rows), 'Строка')
            if not self._plan_id or args.get('plan_id') != self._plan_id:
                raise ValueError('План изменился. Открой его заново')
            return {'rows': self._plan_rows[offset:offset+1000]}
        kind = str(args.get('kind') or 'top')
        if kind not in ('top', 'requiem'):
            raise ValueError('Неизвестный режим подбора')
        with self.lock:
            snapshot = self.snapshot
            if snapshot is None or not (snapshot.verified_for_trading or self._restored_inventory):
                raise ValueError('Для подготовки продаж нужен полный инвентарь из предыдущей синхронизации')
            self._clear_plan()
        if 'refresh_set' in args:
            slug = string(args['refresh_set'], 126, 'Комплект')
            self._prime_sets.refresh(slug, self.catalog, self.price_cache)
            self._inspected_set = slug
        if 'refresh_item' in args:
            item = self._item(string(args['refresh_item'], 600, 'Предмет'))
            if not item or not item.market_id or not item.slug:
                raise ValueError('Предмет не подтверждён каталогом WFM')
            probe = copy(item)
            if probe.tradable is None:
                fetch_item_detail(probe)
            self._refresh_inventory_price(probe)
        known = False
        orders = []
        if self.trade.connected:
            try:
                orders = self.trade.my_orders()
                known = isinstance(orders, list)
            except (RuntimeError, OSError):
                pass
        if not known:
            orders = []
        if self.snapshot is not snapshot:
            raise ValueError('Инвентарь изменился. Пересчитай план')
        stock = self._sale_stock(orders, args, orders_known=known)
        skipped = []
        if kind == 'requiem':
            if stock.warning:
                raise ValueError(stock.warning)
            rows = []
            for key, row in stock.rows.items():
                item = stock.items[key]
                if key in stock.direct or not is_requiem_mod(item):
                    continue
                if row['available']:
                    rows.append(replace(item, quantity=row['available']))
                elif item.quantity:
                    skipped.append((row['name'], row['reason']))
            drafts, rejected = requiem_candidates(rows, snapshot.fingerprint)
            skipped.extend(rejected)
        else:
            drafts = stock.recommend(snapshot.fingerprint)
        warning = snapshot_issue(self) or stock.warning
        with self.lock:
            if self.snapshot is not snapshot:
                raise ValueError('Инвентарь изменился. Пересчитай план')
            self._prepared = drafts[:40]
            self._prepared_kind = kind
            self._allocation = stock.allocation()
            self._plan_id = uuid4().hex
            self._plan_rows = list(stock.rows.values()) if kind == 'top' else []
            return {'drafts':[{'key':d.item_key, 'reason':d.reason, **clean_export(d),
                               **localized_names(stock.items[d.item_key])} for d in self._prepared],
                    'skipped':[{'name':n,'reason':why} for n,why in skipped[:15]],
                    'rows':self._plan_rows[:1000], 'row_count':len(self._plan_rows),
                    'sets':stock.groups if kind == 'top' else [], 'warning':warning,
                    'limit':stock.book.limit, 'plan_id':self._plan_id,
                    'can_publish':bool(self._prepared and self.trade.connected and not warning)}

    @_serial_sales
    def publish_prepared(self, args):
        if args.get('confirm') is not True:
            raise ValueError('Нужно явное подтверждение публикации')
        with self.lock:
            snapshot = self.snapshot
            require_snapshot(self)
            if not self._prepared:
                raise ValueError('Нет подготовленного списка. Пересчитай план.')
            if args.get('plan_id') != self._plan_id:
                raise ValueError('План устарел. Пересчитай план')
            prepared, kind, allocation = self._prepared, self._prepared_kind, self._allocation
            self._clear_plan()  # Never reuse a batch after a failed or uncertain attempt.
        return self._submit_sales(prepared, snapshot, kind, allocation)

    def stats(self, args):
        period = str(args.get('period','30d'))
        if period not in ('1d','7d','30d','all'): raise ValueError('Неизвестный период')
        # Only successful EE.log game_trade entries belong under confirmed trades.
        # Incoming WFM inquiries and edited/closed orders must never masquerade as sales.
        offset, limit = args.get('offset', 0), args.get('limit', 100)
        if type(offset) is not int or not 0 <= offset < 2**31 or type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError('Неверная страница истории.')
        now = datetime.now().replace(microsecond=0)
        after = '' if period == 'all' else str(now - timedelta(days=int(period[:-1])))
        page_only = args.get('page_only') is True
        session = self.sessions
        with session.lock:
            rows, page, total, offset = session.journal.report_page(
                after, str(now+timedelta(minutes=5)), offset, limit, details=not page_only)
            costs = session.costs.values.copy()
        result = {'history':page, 'history_total':total, 'offset':offset}
        if not page_only:
            result.update(personal=personal_report(rows, costs, period=period, today=now), costs=costs)
        return result

    @_serial_sales
    def cost(self, args):
        name = string(args.get('name'),160,'Предмет')
        value = self.costs.set(name,args.get('value'))
        send({'event': 'sessions_changed'})
        return {'name':name,'cost':value}

    def market_week(self, args):
        max_items = number(args.get('limit',10),1,25,'Лимит')
        with self.lock: candidates = [x for x in self.items if x.slug]
        rows=[]
        for item in candidates[:max_items]:
            try:
                rec = closed_order_week(self.market_history.statistics(item.slug)[1])
                if rec:
                    rows.append({'name':item.name, 'slug':item.slug, **rec})
            except Exception: pass
        rows.sort(key=lambda x:-x.get('turnover',0))
        return {'items':rows,'scanned':min(max_items,len(candidates)),'scope':'Выборка доступного инвентаря, не весь рынок'}

    def world(self, _):
        log_world('bridge_request', stage='world')
        try:
            cycles, fissures = fetch_worldstate()
        except Exception as exc:
            log_world('bridge_error', stage='world', error_type=type(exc).__name__)
            raise
        log_world('bridge_success', stage='world', cycle_count=len(cycles),
                  fissure_count=len(fissures))
        result = {'cycles':[asdict(x) for x in cycles], 'fissures':[asdict(x) for x in fissures[:120]]}
        self._farm_world = result  # Last public feed only; the planner must never poll here.
        return result

    def desk_preview(self, args):
        if args.get('action') == 'create':
            # A new listing has no existing order or inquiry to reconcile. The
            # canonical creation path still rechecks variant, stock and duplicate
            # under both locks before issuing a ticket and again before posting.
            allowed = {'action', 'type', 'item_id', 'visible', 'platinum', 'quantity', 'per_trade',
                       *(field for field, _, _, _ in VARIANTS)}
            if args.keys() - allowed or args.get('visible') is not True:
                raise ValueError('Новый ордер стола должен быть видимым и выбран из каталога WFM.')
            return self.market_orders.preview(args)
        if args.get('action') not in ('close', 'update', 'delete'):
            raise ValueError('Действие недоступно.')
        return self.market_orders.preview({**args, 'desk': True})

    def market_confirm(self, args):
        result = self.market_orders.confirm(args)
        packet = {key: result[key] for key in ('orders', 'state') if key in result}
        if result.get('uncertain'):
            packet['refresh_warning'] = result['message']
        send({'event': 'orders_changed', 'value': packet})
        return result

    @_serial_sales
    def _incoming(self, whisper):
        with self.lock:
            if whisper.event_id and any(r.get('event_id') == whisper.event_id for r in self.desk.rows):
                return
            row = self.desk.receive(whisper)
        send({'event': 'wfm_whisper', 'value': dict(row)})
        # Preserve the existing journal and post-trade suggestion, exactly once.
        oid = check_request(self, row)['order_id']
        with self.lock:
            evidence = {'sender': row['sender'], 'order_id': oid, 'stamp': row['stamp']}
            self.inquiries = [evidence, *self.inquiries[:79]]
        self.journal.add('inquiry', player=row['sender'], name=row['item'] or 'Торговое обращение',
                         price=row['price'], order_id=oid)

    def set_auto(self,args):
        # Never silently turn on after app restart; on requires explicit click.
        if type(args.get('enabled')) is not bool: raise ValueError('Некорректный переключатель')
        self.auto = args['enabled']
        return self.state()

    def wfm_status(self, args):
        status = str(args.get('status') or '')
        if status not in STATUS_LABELS:
            raise ValueError('Разрешённые статусы: в игре, онлайн, невидимый')
        if not self.presence.set_status(status):
            raise ValueError('WebSocket WFM ещё не готов; подожди подключения')
        return {'requested': status, 'server_confirmation': False}

    def _init_relic_settings(self):
        self._relic_lock = threading.RLock()
        self._relic_prefs = log_folder().parent / 'relic-auto.json'
        self.relic_monitor = self._manual_monitor = self._relic_source = None
        self._catalog_failed = False
        self._relic_error = ''
        self._relic_opening = None
        self._relic_slugs = set()
        try:
            prefs = json.loads(self._relic_prefs.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            prefs = None
        prefs = prefs if isinstance(prefs, dict) else {}
        self._relic_wanted = prefs.get('enabled') is True
        try:
            self.relic_roi = self._validated_relic_roi(prefs.get('roi'))
        except ValueError:
            self.relic_roi = DEFAULT_ROI
        self._relic_stage = 'waiting_catalog' if self._relic_wanted else 'off'

    def _relic_status(self):
        return {'enabled': self._relic_wanted, 'running': self.relic_monitor is not None,
                'state': self._relic_stage, 'error': self._relic_error, 'roi': list(self.relic_roi)}

    def _new_relic_monitor(self):
        self._relic_source = _RelicEvents(self.relic_events, getattr(self, 'sessions', None))
        return RelicAutoMonitor(self._relic_source, catalog_getter=lambda: self.catalog,
                                roi_getter=lambda: self.relic_roi,
                                screen_fallback_getter=lambda: False, structured_events=True, event_driven=True)

    def _stop_relic_monitor(self):
        self._relic_source = None
        for monitor in (self.relic_monitor, self._manual_monitor):
            if monitor is not None:
                monitor.stop()
        self.relic_monitor = self._manual_monitor = None
        if self._relic_opening is not None:
            log_event('relic', 'closed', details={'code':self._relic_opening, 'target':'stopped'})
            send({'event': 'relic_closed', 'value': {'opening_id': self._relic_opening, 'reason': 'stopped'}})
        self._relic_opening = None
        self._relic_slugs.clear()

    def _reconcile_relic_auto(self):
        """One persistent user preference, at most one running monitor."""
        with self._relic_lock:
            if self.stopping.is_set() or not self._relic_wanted or self.relic_monitor is not None:
                return
            self._relic_error = ''
            if not self.catalog:
                self._relic_stage = 'catalog_error' if self._catalog_failed else 'waiting_catalog'
                if self._catalog_failed:
                    self._relic_error = 'Нет каталога WFM. Обнови каталог после подключения к сети.'
            else:
                try:
                    if platform.system() != 'Windows':
                        raise RuntimeError('Автосканер доступен только на Windows')
                    verify_ocr_runtime()
                    if self._manual_monitor is not None:
                        self._stop_relic_monitor()
                    monitor = self._new_relic_monitor()
                    self._relic_stage = 'starting'
                    monitor.start()
                    self.relic_monitor = monitor
                except Exception as exc:
                    self._stop_relic_monitor()
                    self._relic_stage = 'error'
                    self._relic_error = str(exc)[:200] if isinstance(exc, RuntimeError) else 'Не удалось запустить OCR.'
                    log_event('relic', 'start_failed', details={'code': type(exc).__name__})
            send({'event': 'relic_auto_status', 'value': self._relic_status()})

    def relic_scan(self, args):
        if not self.catalog:
            raise ValueError('Сначала загрузи каталог WFM')
        if platform.system() != 'Windows':
            raise ValueError('Сканирование экрана работает только на Windows')
        if not is_warframe_foreground():
            raise ValueError('Для сканирования открой Warframe и нажми сочетание для OCR наград')
        verify_ocr_runtime()
        with self._relic_lock:
            if self.relic_monitor is None and self._manual_monitor is None:
                self._manual_monitor = self._new_relic_monitor()
            monitor = self.relic_monitor or self._manual_monitor
        # Both routes publish through the same event queue. A late IPC response
        # must never reopen an overlay that was already closed during OCR.
        result = monitor.scan_manual()
        return {'opening_id': result.get('opening_id'), 'scan_ms': result.get('scan_ms')}

    def _relic_match_rows(self, matches):
        rows=[]
        for slot, match in enumerate(matches):
            row=asdict(match)
            row.pop('raw', None)  # OCR fragments may contain player names
            row['slot']=slot
            row['nonmarket']=bool(not match.slug and match.name and match.problem == 'Нет рынка')
            row['market']=self.relic_prices.snapshot(match.slug)
            # Use the already loaded public WFM catalog; never fetch artwork
            # inside OCR or persist inventory images. The overlay loads up to
            # four transient images only for the rewards actually displayed.
            catalog_item=self.market_by_slug.get(match.slug) if match.slug else None
            if catalog_item:
                image=market_media(catalog_item).get('imageName')
                if image:
                    row['imageKey']=image
            rows.append(row)
        return rows

    def _on_relic_price(self, slug, price):
        with self._relic_lock:
            opening = self._relic_opening if slug in self._relic_slugs else None
            if opening:
                log_event('relic', 'price', details={'code': opening, 'target': slug,
                          'result': price.get('status')})
            send({'event':'relic_prices', 'relic_revision':self._relic_revision,
                  'value':{'slug':slug,'market':price,'opening_id':opening}})

    @staticmethod
    def _validated_relic_roi(raw):
        if not isinstance(raw, (list, tuple)) or len(raw) != 4 or any(
                type(n) not in (int, float) or not 0 <= n <= 1 for n in raw):
            raise ValueError('Укажи четыре границы области OCR в пределах экрана')
        return validate_roi(raw)

    def _save_relic_settings(self, enabled, region):
        # Both preferences share one lock and one atomic file; do not activate
        # any change in memory unless it was successfully saved to disk.
        temp = self._relic_prefs.with_name('relic-auto-' + uuid4().hex + '.tmp')
        try:
            self._relic_prefs.parent.mkdir(parents=True, exist_ok=True)
            temp.write_text(json.dumps({'enabled': enabled, 'roi': region}), encoding='utf-8')
            temp.replace(self._relic_prefs)
        except OSError as exc:
            try:
                temp.unlink(missing_ok=True)
            except OSError:
                pass
            raise ValueError('Не удалось сохранить настройки OCR') from exc

    def relic_roi_set(self, args):
        region = self._validated_relic_roi(args.get('roi'))
        with self._relic_lock:
            self._save_relic_settings(self._relic_wanted, region)
            self.relic_roi = region
            return {'roi': list(region)}

    def relic_auto(self, args):
        enabled = args.get('enabled')
        if type(enabled) is not bool:
            raise ValueError('Некорректный переключатель')
        with self._relic_lock:
            self._save_relic_settings(enabled, self.relic_roi)
            self._relic_wanted = enabled
            if enabled:
                self._reconcile_relic_auto()
            else:
                self._stop_relic_monitor()
                self._relic_stage, self._relic_error = 'off', ''
                send({'event': 'relic_auto_status', 'value': self._relic_status()})
            return self._relic_status()

    def _relay_relic_event(self, source, name, data):
        with self._relic_lock:
            if source is not self._relic_source or self.stopping.is_set():
                return
            if name == 'relic_auto_status':
                if self.relic_monitor is not None:
                    self._relic_stage = str(data)[:40]
                    send({'event': 'relic_auto_status', 'value': self._relic_status()})
                return
            if name == 'relic_auto_error':
                send({'event': 'notice', 'value': str(data)[:200]})
                return
            opening = data['opening_id']
            timing = {key: data[key] for key in ('capture_ms', 'guard_ms', 'ocr_ms', 'scan_ms',
                      'detection_ms', 'visible_ms', 'signal_ms') if type(data.get(key)) is int}
            phase = data.get('phase', 'unknown')
            outcome = []
            for slot, match in enumerate(data.get('matches', [])):
                if match.slug:
                    result = self.relic_prices.snapshot(match.slug)
                    kind = 'quote' if result.get('sell') is not None else 'no_quote'
                else:
                    kind = 'nonmarket' if match.name else 'unknown'
                outcome.append(f'{slot}={kind}')
            log_event('relic', phase, details={
                'code': opening, 'component': data.get('origin'), 'target': data.get('reason', ''),
                'attempt': data.get('signal', ''),
                'result': ','.join(outcome), 'runtime': timing, 'frozen': bool(getattr(sys,'frozen',False))})
            if name == 'relic_auto_rejected':
                return
            if name == 'relic_auto_closed':
                if self._relic_opening == opening:
                    self._relic_opening = None
                    self._relic_slugs.clear()
                    send({'event': 'relic_closed', 'value': {'opening_id':opening, 'reason':data.get('reason')}})
                return
            pending = name == 'relic_auto_started'
            if not pending and name not in ('relic_auto_detected', 'relic_auto_unreadable'):
                return
            if not pending and self._relic_opening != opening:
                return
            if pending:
                self._relic_session_id = data.get('_session_id')
            session_id = self._relic_session_id
            matches = data.get('matches') or []
            rows = self._relic_match_rows(matches)
            self._relic_opening = opening
            self._relic_slugs = {m.slug for m in matches if m.slug}
            value = {k:data[k] for k in ('opening_id','origin','geometry','scan_ms','detection_ms','detected_at_ms','phase') if k in data}
            value.update(pending=pending, matches=rows, ocr_error=phase == 'unreadable')
            send({'event':'relic', 'value':value})
            if self._relic_slugs:
                self.relic_prices.schedule(sorted(self._relic_slugs), urgent=True)

        # Release the overlay lock before any session I/O. A completed OCR
        # frame is a proposal, never proof that any reward was collected.
        if not pending and rows and session_id is not None:
            try:
                if loot_bridge.capture(self, opening, rows, session_id=session_id):
                    send({'event': 'sessions_changed', 'value': 'loot_pending'})
            except (OSError, ValueError):
                send({'event': 'notice', 'value': 'Не удалось сохранить варианты награды в журнале добычи.'})

    def _watch_relic_events(self):
        while not self.stopping.is_set():
            try:
                entry = self.relic_events.get(timeout=.15)
            except queue.Empty:
                continue
            try:
                self._relay_relic_event(*entry)
            except Exception as exc:
                log_event('relic','bridge_failed',details={'code':type(exc).__name__})
                send({'event':'notice','value':'Ошибка обработки наград. Проверь журнал реликвий.'})

    def _watch_game(self):
        health = None
        calendar_error = False
        last_calendar = float('-inf')
        while not self.stopping.wait(.35 if isinstance(self.tail, GameLog) else 1.2):
            try:
                if isinstance(self.tail, GameLog):
                    whispers, trades = [], []
                    epoch = self._history_epoch
                    with self.tail.lock:
                        for event in self.tail.read_events(commit=False):
                            try:
                                with self._sales_lock:
                                    if epoch != self._history_epoch:
                                        # Never attach buffered events to another
                                        # WFM account (or issue a stale overlay).
                                        self.game.invalidate_inventory()
                                        continue
                                    self.game.handle(event)
                            except Exception:
                                send({'event':'notice','value':'Ошибка обработки игрового события.'})
                        self.tail.ack()
                    self.game.tick()
                else:
                    whispers, trades = self.tail.poll()
                current = self.tail.status()
                if current != health:
                    health = current
                    send({'event': 'log_health', 'value': health})
                for whisper in whispers:
                    try:
                        self._incoming(whisper)
                    except Exception:
                        send({'event': 'notice', 'value': 'Не удалось проверить обращение WFM.'})
                for trade in trades:
                    try:
                        self._record_game(trade)
                    except Exception:
                        send({'event':'notice','value':'Не удалось записать обмен из EE.log. Проверь историю.'})
            except Exception as exc:
                send({'event':'notice','value':'Ошибка обработки EE.log: '+str(exc)[:170]})

            if time.monotonic() - last_calendar < 1.2:
                continue
            last_calendar = time.monotonic()
            # The existing tail loop owns reminders even when the screen is closed.
            # Keep failures independent of EE.log and never block it on a toast.
            try:
                for title, body in self.sessions.tick(getattr(self, '_farm_world', None)):
                    self.pool.submit(self._calendar_alert, title, body)
                calendar_error = False
            except Exception:
                if not calendar_error:
                    send({'event': 'notice', 'value': 'Не удалось обновить сессию и календарь.'})
                calendar_error = True

    @_serial_sales
    def _record_game(self, trade):
        # Suppress the whole replay, including inventory invalidation and any
        # close suggestion. A new sale must still invalidate before fallible I/O.
        try:
            replay = self.sessions.has_trade(trade)
        except Exception:
            # A damaged or locked archive cannot certify a replay. The sale
            # already happened in game: block SELL even when recording fails.
            if trade.offered:
                with self.lock:
                    self._invalidate_sales()
                send({'event': 'inventory_changed'})
            raise
        if replay:
            return
        if trade.offered:
            with self.lock:
                self._invalidate_sales()
        current = self._order_rows()
        candidates=[]
        for o in current:
            qty=compatible_order(trade,o,self._item_names(o))
            if qty is not None: candidates.append((o,qty))
        oid=str(candidates[0][0]['id']) if len(candidates)==1 else ''
        name=trade.items[0][0] if len(trade.items)==1 else 'Несколько предметов'
        amount=trade.received_platinum if trade.side=='sell' else trade.offered_platinum
        saved = self.sessions.record_trade(
            trade, player=trade.player, name=name,
            quantity=trade.items[0][1] if len(trade.items)==1 else None,
            price=amount, direction=trade.side, trade_token=trade.token,
            offered=list(trade.offered), received=list(trade.received), order_id=oid)
        if saved is None:
            return
        try:
            if getattr(self, "goal_ledger", None) is not None:
                self.goal_ledger.capture(self.sessions)
        except (OSError, ValueError):
            send({'event':'notice','value':'Цели не обновлены. Обмен сохранён в торговом журнале.'})
        if saved is False:
            send({'event':'notice','value':'Обмен записан в журнал, но не удалось сохранить сессию.'})
        primary = trade.event_id or f'{trade.token}:{trade.seen_at!r}'
        # Link only one compatible request. A whisper never authorizes a write.
        already_closed = False
        pure = ((trade.side == 'sell' and not trade.received) or
                (trade.side == 'buy' and not trade.offered))
        if len(trade.items) == 1 and pure:
            item, rank = name_with_rank(name)
            names = {item}
            # A different negotiated price must not break RU/EN item matching.
            matching = [o for o in current if o['type'] == trade.side
                        and item in (canonical_item(o.get('name_ru')), canonical_item(o.get('name_en')))]
            if len({o.get('itemId') for o in matching}) == 1:
                names.update(canonical_item(n) for n in self._item_names(matching[0]) if n)
            elif oid:
                names.update(canonical_item(n) for n in self._item_names(candidates[0][0]) if n)
            with self.lock:
                requests = [r for r in self.desk.rows
                            if r['sender'].casefold() == trade.player.casefold()
                            and r['intent'] == ('buy' if trade.side == 'sell' else 'sell')
                            and canonical_item(r['item']) in names
                            and (rank is None or r['rank'] in (None, rank))
                            and not r.get('exchange') and r['status'] != 'cancelled'
                            and 0 <= time.time() - r['stamp'] <= 3600]
                if oid:
                    requests = [r for r in requests if self.desk.matches(r, oid)]
                if len(requests) > 1:
                    exact = [r for r in requests if r.get('quantity') == trade.items[0][1]
                             and r.get('price') and r['price'] * r['quantity'] == amount]
                    if len(exact) == 1:
                        requests = exact
                    else:
                        for r in requests:
                            r['ambiguous_exchange'] = True
                if len(requests) == 1:
                    request = requests[0]
                    already_closed = request.get('closed') or request.get('uncertain')
                    self.desk.record_exchange(request, primary, oid, rank, trade.items[0][1], amount)
        send({'event':'game_trade','value':{'exchange':primary,'player':trade.player,'name':name,
              'quantity':trade.items[0][1] if len(trade.items)==1 else None,'price':amount,
              'offered':list(trade.offered),'received':list(trade.received),
              'offered_platinum':trade.offered_platinum,'received_platinum':trade.received_platinum,
              'quick_order':({k:candidates[0][0].get(k) for k in ORDER_FIELDS}
                             if oid and self.auto and self.trade.connected and not already_closed else None),
              'order_id':oid,'sell_block_reason':POST_TRADE_BLOCK if trade.offered else ''}})
        if already_closed or len(candidates)!=1 or not self.auto or not self.trade.connected:
            return
        o,qty = candidates[0]
        now=time.time()
        matched = any(x.get('sender','').casefold()==trade.player.casefold() and x.get('order_id')==str(o['id'])
                      and 0 <= now-x.get('stamp',0) <= 3600 for x in self.inquiries)
        token = trade.event_id or (trade.token,int(trade.seen_at//12))
        if not matched or token in self.consumed:
            return
        self.consumed.add(token)
        # A matched game log supplies a suggestion, never a write authorization.
        send({'event':'order_close_suggested','value':{'id':str(o['id']),'quantity':qty,'name':name}})

    def riven_ocr(self, args):
        from riven_ocr import scan
        return scan(args, metadata=self.metadata)

    def dispatch(self, command, args):
        if command == 'riven_ocr_file':
            from riven_ocr import scan_file
            return scan_file(args, metadata=self.metadata)
        if command == 'relic_notes':
            return self.tail.relic_notes(args)
        if command == 'game_settings':
            return self.game.settings(args)
        if command == 'game_source':
            return self.game.select(args.get('path'))
        funcs={'game_bounds':lambda a:warframe_client_bounds(),
               'status':lambda a:self.state(), 'inventory':self.inventory,
               'catalog_sync':self.sync_catalog,'metadata_sync':self.metadata_refresh,'item_database':self.item_database,
               'sessions_events':self.sessions_events,
               'collection_snapshot':self.collection_snapshot,'relic_snapshot':self.relic_snapshot,'farm_snapshot':self.farm_snapshot,
               'build_validate':self.build_validate, 'build_catalog':self.build_catalog,
               'build_snapshot':self.build_snapshot, 'goal_snapshot':self.goal_snapshot, 'goal_money':self.goal_money,
               'craft_reserve_preview':self.craft_reserve_preview,'craft_reserve_confirm':self.craft_reserve_confirm,
               'import_inventory':self.import_inventory,'sync_helper':self.sync_helper,
               'price':self.price, 'price_urgent':self.price_urgent, 'prices':self.prices,'prices_start':self.prices_start, 'order_market':self.order_market,'inventory_market':self.inventory_market,'detail':self.detail,
               'relic_contents':self.relic_contents, 'mod_localization_start':self.mod_localization_start, 'mod_localization_item':self.mod_localization_item, 'mod_localization_log':self.mod_localization_log,
               'login':self.login, 'logout':self.logout, 'orders':self.orders_list,
               'riven_search':riven_market.search,
               'market_search':lambda a:self.market_catalog.search(a),
               'market_history':lambda a:self.market_history.read(a),
               'market_book':lambda a:self.market_orders.book(a),
               'market_preview':lambda a:self.market_orders.preview(a),
               'market_confirm':self.market_confirm, 'desk_preview':self.desk_preview,
               'plan':self.plan, 'publish_prepared':self.publish_prepared,
               'stats':self.stats,'cost_set':self.cost,'market_week':self.market_week,
               'desk_foreground':lambda a:self.desk.foreground(a),'desk_restore':lambda a:self.desk.restore(a),
               'world':self.world,'desk_view':lambda a:self.desk.view(a),'desk_status':lambda a:self.desk.update(a),
               'auto':self.set_auto,
               'wfm_status':self.wfm_status,'relic_scan':self.relic_scan,
               'relic_roi':self.relic_roi_set,'relic_auto':self.relic_auto,'riven_ocr':self.riven_ocr}
        if command not in funcs: raise ValueError('Неизвестная команда')
        return funcs[command](args)

    def shutdown(self):
        self.stopping.set()
        try:
            self.sessions.close()
        except (OSError, ValueError):
            log_event('sessions', 'checkpoint_failed', level='WARNING')
        with self._relic_lock:
            self._stop_relic_monitor()
        self.relic_prices.stop()
        self.presence.disconnect()
        self.pool.shutdown(wait=False,cancel_futures=True)
        self.trade.disconnect()


ENGINE_VERSION = '0.6.5-beta.4'


def check_ocr():
    """OCR runtime self-test. No Engine, IPC, network or screen capture."""
    try:
        from PIL import Image, ImageDraw, ImageFont
        from relic_scanner import verify_ocr_runtime, read_reward_slot, normalize_name

        executable = Path(verify_ocr_runtime()).resolve()
        frozen = bool(getattr(sys, 'frozen', False))
        if frozen:
            bundled = Path(sys.executable).resolve().parent / 'tools' / 'tesseract'
            if (executable != bundled / 'tesseract.exe' or
                    Path(os.environ.get('TESSDATA_PREFIX', '')).resolve() != bundled / 'tessdata'):
                raise RuntimeError('Движок не использует встроенный Tesseract и модели')

        # Use the normal per-slot reader on two programmatically drawn titles.
        # Windows 10/11 includes Arial. DejaVu Sans covers source runs on Linux.
        font = ImageFont.truetype('arial.ttf' if os.name == 'nt' else 'DejaVuSans.ttf', 34)
        for language, label in (('rus', 'Глефа Прайм'), ('eng', 'Glaive Prime')):
            image = Image.new('RGB', (380, 76), (13, 20, 28))
            ImageDraw.Draw(image).text((14, 5), label, font=font, fill=(215, 172, 111))
            if normalize_name(read_reward_slot(image)) != normalize_name(label):
                raise RuntimeError(f'Тестовая подпись на языке {language} не распознана')
        send({'check':'relic_ocr', 'ok':True, 'frozen':frozen,
              'version':ENGINE_VERSION, 'languages':['rus','eng']})
        return 0
    except (RuntimeError, ImportError, OSError) as exc:
        send({'check':'relic_ocr', 'ok':False, 'error':str(exc)})
        return 1


def main():
    log_world_start(ENGINE_VERSION)
    engine = Engine()
    send({'event':'ready','value':engine.state()})
    engine.start_public_cache()
    collection_id, collection_cancel = None, None
    for line in sys.stdin:
        if len(line) > MAX_INBOUND:
            send({'id':None,'ok':False,'error':'Слишком длинный запрос'})
            continue
        try:
            job = json.loads(line)
            if not isinstance(job,dict): raise ValueError('Недопустимое сообщение')
            ident = job.get('id')
            if type(ident) is not int or ident < 0: raise ValueError('Неверный идентификатор')
            cmd = string(job.get('command'),40,'Команда')
            args = job.get('args') or {}
            if not isinstance(args,dict): raise ValueError('Параметры должны быть объектом')
        except (ValueError,TypeError) as exc:
            send({'id':None,'ok':False,'error':str(exc)})
            continue

        # Register on stdin so leaving the page also cancels a queued job
        # when every worker is occupied. Only one planner can be mounted.
        cancel = None
        if cmd == 'collection_snapshot' and args.get('planner') is True:
            if args.get('cancel') is True:
                if collection_cancel and collection_id == args.get('request'):
                    collection_cancel.set()
                send({'id':ident,'ok':True,'data':{}})
                continue
            if collection_cancel:
                collection_cancel.set()
            collection_id = args.get('request')
            collection_cancel = cancel = threading.Event()

        def task(request_id=ident, name=cmd, params=args, cancelled=cancel):
            try:
                if cancelled:
                    value = engine.collection_snapshot(params, cancelled)
                    if cancelled.is_set():
                        value = {'cancelled': True}
                else:
                    value = engine.dispatch(name,params)
                send({'id':request_id,'ok':True,'data':value})
            except Exception as exc:
                if name == 'world':
                    log_world('bridge_task_error', stage='world', error_type=type(exc).__name__)
                send({'id':request_id,'ok':False,'error':str(exc)[:500]})

        # Guide activation must re-check the foreground window without
        # waiting behind slow catalog, inventory or network operations.
        if cmd in ('game_bounds', 'desk_foreground', 'desk_restore'):
            task()
        else:
            engine.pool.submit(task)
    engine.shutdown()


if __name__ == '__main__':
    if sys.argv[1:] == ['--check-ocr']:
        sys.exit(check_ocr())
    main()
