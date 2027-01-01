"""Warframe Trade Assistant MVP: local inventory parser and read-only market client.

Only selected trade-related fields are retained in memory; decrypted account JSON
is never saved. The public Warframe.market catalog is cached without user data.
"""
from __future__ import annotations
import json
import hashlib
import math
from email.utils import parsedate_to_datetime
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import OrderedDict, defaultdict
from concurrent.futures import Future
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from categories import is_requiem_mod
from diagnostics import log_event, log_exception
from item_names import apply_names, localized_names

KEY = b"LEO-ALEC\tEO-ALEC"
IV = b"12FGB36-LE3-q=9\x00"
BASE = "https://api.warframe.market/v2"
CACHE_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "WFTradeAssistant"
CATALOG_TTL = 24 * 3600
DETAILS_TTL = 24 * 3600
DETAIL_CACHE_FILE = "market_item_details.json"
_api_lock = threading.Lock()
_api_last_call = 0.0
_public_resume = 0.0
HEADERS = {
    "User-Agent": "TennoTrade/0.2.9 (personal-market-analyzer)",
    "Accept": "application/json",
    "Language": "ru",
    "Platform": "pc",
    "Crossplay": "true",
}
CATEGORIES = (
    "MiscItems", "Recipes", "RawUpgrades", "Upgrades", "SpecialItems",
    "Consumables", "FusionTreasures", "EmailItems", "CrewShipRawSalvage",
)


@dataclass
class Item:
    key: str
    source: str
    game_ref: str
    quantity: int  # Units available to sell, never equipped copies
    equipped_quantity: int = 0
    rank: int | None = None
    slug: str = ""
    name: str = ""
    max_rank: int | None = None
    charges: int | None = None  # 3 for virgin Requiem stack, unknown for used copies
    max_charges: int | None = None
    best_sell: float | None = None  # lowest online sell listing (per trade)
    best_buy: float | None = None  # highest online buy listing (per trade)
    sell_per_trade: int = 1
    buy_per_trade: int = 1
    price_checked: float | None = None
    market_id: str = ""
    tradable: bool | None = None
    bulk: bool = False
    variant_unhandled: bool = False
    set_root: bool = False
    game_name: str = ""  # resolved against WFCD, independent of WFM
    game_tradable: bool | None = None
    market_candidate_slug: str = ""  # Display-only, inferred from an exact name; NEVER publish

    # Individually identified mods whose ownership/equipment could not be checked.
    unverified_quantity: int = 0
    name_ru: str = ""
    name_en: str = ""
    aliases: list[str] = field(default_factory=list)

    @property
    def sell_unit(self) -> float | None:
        if self.best_sell is None: return None
        return self.best_sell / self.sell_per_trade

    @property
    def buy_unit(self) -> float | None:
        if self.best_buy is None: return None
        return self.best_buy / self.buy_per_trade


EQUIPMENT_SECTIONS = ('Suits', 'LongGuns', 'Pistols', 'Melee', 'Sentinels',
                      'SentinelWeapons', 'SpaceSuits', 'SpaceGuns', 'SpaceMelee')
COLLECTION_SECTIONS = ('MiscItems', 'Recipes', *EQUIPMENT_SECTIONS)
VOID_TRACES_REF = '/lotus/types/items/miscitems/voidteardrop'


@dataclass
class Snapshot:
    mastery_rank: int | None
    trades_left: int | None
    synced_utc: str
    items: list[Item]
    examined_records: int
    fingerprint: str = ""
    protected_mods: int = 0
    mod_instances_without_id: int = 0
    verified_for_trading: bool = True  # False for safe read-only preview of incomplete roots
    # Public item refs and sanitized XP history only; no account identifiers.
    progress_xp: dict[str, int] = field(default_factory=dict)
    progress_known: bool = False
    owned_equipment: set[str] = field(default_factory=set)
    game_sync: int = 0  # LastInventorySync UTC seconds, never the full ObjectId
    collection_quantities: dict[str, int | None] = field(default_factory=dict)
    collection_sections: set[str] = field(default_factory=set)
    void_traces: int | None = None
    # Read-only session data, excluded from trade items, fingerprint and disk cache.
    rivens: list[dict] = field(default_factory=list, repr=False, compare=False)
    loot_suit_proofs: tuple[bytes, ...] = field(default=(), repr=False, compare=False)
    balances: dict[str, int] = field(default_factory=dict, repr=False, compare=False)


def collect_equipped_mod_ids(root: dict) -> set[str]:
    """Collect the mod instance IDs fitted in ANY equipment configuration.

    We deliberately include inactive configs (A/B/C), inactive weapons, warframes,
    companions, archwing equipment etc. Each instance is reserved only once, even
    when several loadouts reference it. IDs remain in memory only.
    """
    equipped: set[str] = set()
    for inventory_list in root.values():
        if not isinstance(inventory_list, list):
            continue
        for equipment in inventory_list:
            if not isinstance(equipment, dict):
                continue
            configurations = equipment.get("Configs")
            if not isinstance(configurations, list):
                continue
            for cfg in configurations:
                if not isinstance(cfg, dict):
                    continue
                slots = cfg.get("Upgrades")
                if isinstance(slots, list):
                    for uid in slots:
                        if isinstance(uid, dict):
                            uid = uid.get('$oid') or uid.get('ItemId')
                            if isinstance(uid, dict):
                                uid = uid.get('$oid')
                        if isinstance(uid, str) and uid.strip():
                            equipped.add(uid.strip().lower())
    return equipped


def read_snapshot(path: str | os.PathLike) -> Snapshot:
    """Decrypt a local AlecaFrame lastData.dat and extract inventory only.

    No decrypted JSON, unique player IDs or session data are written to disk.
    """
    data = Path(path).read_bytes()
    fingerprint = hashlib.sha256(data).hexdigest()
    if not data or len(data) % 16 != 0:
        raise ValueError("Некорректный размер lastData.dat (ожидается AES-CBC).")
    decryptor = Cipher(algorithms.AES(KEY), modes.CBC(IV)).decryptor()
    plain = decryptor.update(data) + decryptor.finalize()
    pad = plain[-1]
    if not (1 <= pad <= 16 and plain[-pad:] == bytes([pad]) * pad):
        raise ValueError("Не удалось расшифровать файл: формат или ключ изменились.")
    try:
        root = json.loads(plain[:-pad])
        if isinstance(root.get("InventoryJson"), str):
            root = json.loads(root["InventoryJson"])
        elif isinstance(root.get("InventoryJSON"), str):
            root = json.loads(root["InventoryJSON"])
    except (UnicodeDecodeError, json.JSONDecodeError, AttributeError, TypeError) as e:
        raise ValueError("Данные инвентаря не распознаны.") from e
    if not isinstance(root, dict) or not isinstance(root.get("MiscItems"), list):
        raise ValueError("Отсутствуют ключевые разделы инвентаря Warframe.")

    return snapshot_from_root(root, fingerprint=fingerprint)


def verified_inventory_shape(root: object) -> str | None:
    """Distinguish full account snapshots from mission deltas and nested fragments.

    Some fresh accounts have 0-19 items. They must not be rejected solely for
    having few records. Sparse roots need *strong independent account evidence*
    and all four explicit trade-section arrays, even when those arrays are empty.
    No missing mod section is silently guessed to be empty.
    """
    if not isinstance(root, dict) or 'InventoryChanges' in root:
        return None
    required = ('MiscItems', 'Recipes', 'RawUpgrades', 'Upgrades')
    if not all(isinstance(root.get(name), list) for name in required):
        return None
    if any(any(not isinstance(row, dict) for row in root[name]) for name in required):
        return None
    records = sum(len(root[name]) for name in required)
    equipment = ('Suits', 'LongGuns', 'Pistols', 'Melee', 'Sentinels')
    has_equipment = any(isinstance(root.get(name), list) for name in equipment)
    common_metadata = ('LastInventorySync', 'RegularCredits')
    if records >= 20 and (has_equipment or any(name in root for name in common_metadata)):
        return 'standard'
    # Small fresh-account snapshot: require multiple unrelated account fields
    # AND an explicit equipment section, not just a tiny mission payload.
    account_keys = ('PlayerLevel', 'TradesRemaining', 'RegularCredits',
                    'LastInventorySync', 'SubscribedToEmails', 'Created',
                    'FusionPoints', 'PremiumCredits')
    present = sum(root.get(name) is not None for name in account_keys)
    if present >= 3 and has_equipment:
        return 'sparse'
    return None


def possible_inventory_preview(root: object) -> bool:
    """Account-shaped read-only preview, including missing early-game mod lists.

    A missing mod section is NEVER interpreted as an empty owned-mod list for
    trading.  Previews are display-only, regardless of record count.
    """
    if not isinstance(root, dict) or 'InventoryChanges' in root:
        return False
    if not isinstance(root.get('MiscItems'), list) or not isinstance(root.get('Suits'), list):
        return False
    if not any(bool(row) for row in root['Suits'] if isinstance(row, dict)):
        return False
    sections = ('MiscItems', 'Recipes', 'RawUpgrades', 'Upgrades', 'Suits')
    if any(k in root and (not isinstance(root[k], list) or
                         any(not isinstance(row, dict) for row in root[k]))
           for k in sections):
        return False
    # Full legacy preview shape: suit evidence and three inventory categories.
    if isinstance(root.get('Recipes'), list) and isinstance(root.get('RawUpgrades'), list):
        return True
    # Some brand-new accounts have no RawUpgrades or Upgrades field at all.
    # Demand additional independent account metadata before showing anything.
    fields = ('PlayerLevel', 'TradesRemaining', 'RegularCredits',
              'LastInventorySync', 'SubscribedToEmails', 'Created',
              'FusionPoints', 'PremiumCredits')
    if sum(root.get(field) is not None for field in fields) < 3:
        return False
    return isinstance(root.get('Recipes'), list) or isinstance(root.get('RawUpgrades'), list)


def _collection_stock(root):
    """Count original stacks and equipment instances before any trading filters."""
    from item_metadata import _normalized_ref
    amounts, sections, equipment = {}, set(), set()
    traces = None
    for section in COLLECTION_SECTIONS:
        rows = root.get(section)
        if not isinstance(rows, list) or len(rows) > 100_000:
            continue
        sections.add(section)
        for row in rows:
            ref = row.get('ItemType') if isinstance(row, dict) else None
            if not isinstance(ref, str) or not ref.startswith('/Lotus/') or len(ref) > 512:
                sections.discard(section)  # Absence cannot be inferred from damaged rows.
                continue
            key = _normalized_ref(ref)
            count = row.get('ItemCount', 1 if section in EQUIPMENT_SECTIONS else None)
            previous = amounts.get(key, 0)
            if type(count) is not int or count < 0 or previous is None or previous + count > 10**9:
                amounts[key] = None  # A partial sum would understate ownership.
            else:
                amounts[key] = previous + count
            if section in EQUIPMENT_SECTIONS and amounts[key]:
                equipment.add(key)
            if section == 'MiscItems' and key == VOID_TRACES_REF:
                traces = amounts[key]
    return amounts, sections, equipment, traces


def snapshot_from_root(root: dict, fingerprint: str = "", *, require_complete: bool = False) -> Snapshot:
    """Extract trade and collection fields from a validated account JSON in memory.

    The same mod protection is applied to both AlecaFrame and experimental
    read-only process scanning. No raw credentials, IDs or account JSON persist.
    """
    if require_complete:
        if verified_inventory_shape(root) is None:
            raise ValueError("Полный снимок аккаунта не подтверждён. Проверка разделов и метаданных не пройдена.")
    elif not isinstance(root, dict) or not isinstance(root.get("MiscItems"), list):
        raise ValueError("Отсутствуют ключевые разделы инвентаря Warframe.")
    if not fingerprint:
        # Never store raw account JSON; a digest distinguishes snapshots.
        fingerprint = hashlib.sha256(json.dumps(root, ensure_ascii=False,
                            sort_keys=True).encode('utf-8')).hexdigest()
    equipped_ids = collect_equipped_mod_ids(root)
    seen_mod_ids = set()
    items: dict[tuple[str, str, int | None], Item] = {}
    examined = 0
    protected_mods = 0
    missing_mod_id = 0
    for category in CATEGORIES:
        for record in root.get(category, []) or []:
            examined += 1
            if not isinstance(record, dict):
                continue
            game_ref = record.get("ItemType")
            if not isinstance(game_ref, str) or not game_ref.startswith("/Lotus/"):
                continue
            count = record.get("ItemCount", 1)
            if not isinstance(count, int) or isinstance(count, bool) or count < 0:
                continue  # Never invent sellable quantity for malformed counts.
            if count == 0:
                continue
            rank = None
            if category == "RawUpgrades":
                rank = 0
            elif category == "Upgrades":
                fp = record.get("UpgradeFingerprint", "")
                try:
                    parsed = json.loads(fp) if isinstance(fp, str) else fp
                    rank = parsed.get("lvl") if isinstance(parsed, dict) else None
                    rank = int(rank) if (type(rank) in (int, float) and 0 <= rank <= 100
                                         and int(rank) == rank) else None
                except (ValueError, TypeError):
                    rank = None
            # Upgrades are individually identified instances. Never offer a copy
            # already fitted to ANY equipment, even in an inactive configuration.
            # If the mod instance has no ID, its equipped state is unknown: block it.
            reserved = unverified = False
            if category == "Upgrades":
                raw_id = record.get("ItemId")
                uid = raw_id.get("$oid") if isinstance(raw_id, dict) else raw_id
                uid = uid.strip().lower() if isinstance(uid, str) else ''
                if not uid:
                    missing_mod_id += count
                    unverified = True
                elif uid in seen_mod_ids:
                    continue  # An instance ID represents at most one copy.
                elif uid in equipped_ids:
                    protected_mods += count
                    reserved = True
                elif count != 1 or rank is None:
                    unverified = True
                seen_mod_ids.add(uid)
            # Do not estimate custom prices for Rivens from ordinary mod listings.
            if "random" in game_ref.lower() and "mod" in game_ref.lower():
                continue
            k = (category, game_ref, rank)
            if k not in items:
                it = Item(key=f"{category}:{game_ref}:{rank}", source=category,
                          game_ref=game_ref, quantity=0, rank=rank)
                if is_requiem_mod(it):
                    # Requiem "lvl" is the number of used charges: rank 0
                    # has 3 remaining, ranks 1/2/3 have 2/1/0.
                    # RawUpgrades are untouched rank-0 stacks.
                    if category == "RawUpgrades":
                        it.charges = 3
                    elif type(rank) is int and 0 <= rank <= 3:
                        it.charges = 3 - rank
                items[k] = it
            if unverified:
                items[k].unverified_quantity += count
            elif reserved:
                items[k].equipped_quantity += count
            else:
                items[k].quantity += count
    sync = "Неизвестно"
    game_sync = 0
    oid = root.get("LastInventorySync", {})
    if isinstance(oid, dict):
        oid = oid.get("$oid", "")
    if isinstance(oid, str) and len(oid) == 24 and all(c in "0123456789ABCDEFabcdef" for c in oid):
        stamp = int(oid[:8], 16)
        if 0 < stamp <= time.time():
            game_sync = stamp
            sync = datetime.fromtimestamp(stamp, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    # Mastery progress exists independently from currently equipped/owned items.
    # The helper's inventory.json exposes XPInfo: sold items may still be mastered.
    from item_metadata import _normalized_ref
    progress = {}
    xp_rows = root.get('XPInfo')
    progress_known = isinstance(xp_rows, list)
    if progress_known:
        for xp_row in xp_rows[:50_000]:
            if not isinstance(xp_row, dict): continue
            ref, xp = xp_row.get('ItemType'), xp_row.get('XP')
            if (not isinstance(ref, str) or not ref.startswith('/Lotus/') or
                len(ref) > 512 or type(xp) is not int or not 0 <= xp <= 100_000_000):
                continue
            ref = _normalized_ref(ref)
            progress[ref] = max(progress.get(ref, 0), xp)
    quantities, sections, owned_equipment, traces = _collection_stock(root)
    mr = root.get("PlayerLevel")
    left = root.get("TradesRemaining")
    result = Snapshot(mastery_rank=mr if isinstance(mr, int) else None,
                      trades_left=left if isinstance(left, int) else None,
                      synced_utc=sync, game_sync=game_sync, items=list(items.values()), examined_records=examined,
                      fingerprint=fingerprint, protected_mods=protected_mods,
                      mod_instances_without_id=missing_mod_id,
                      progress_xp=progress, progress_known=progress_known,
                      owned_equipment=owned_equipment, collection_quantities=quantities,
                      collection_sections=sections, void_traces=traces)
    for key, field_name in (('credits', 'RegularCredits'), ('endo', 'FusionPoints'), ('platinum', 'PremiumCredits')):
        value = root.get(field_name)
        if type(value) is int and 0 <= value <= 2**53 - 1:
            result.balances[key] = value
    # Caller controls the lifetime of the original account JSON.
    return result


class _PublicNetworkCooldown:
    """Guard queued public reads under _api_lock, separately from HTTP 429."""

    def __init__(self):
        self.succeeded()

    def succeeded(self):
        self.last_failure = None
        self.resume = 0.0

    def failed(self, now):
        # A single failed book request must still allow the independent history read.
        if self.last_failure is not None and now - self.last_failure < 60:
            self.resume = now + 15
        self.last_failure = now

    def remaining(self, now):
        return max(0, math.ceil(self.resume - now))


_public_network = _PublicNetworkCooldown()


def public_cooldown():
    return max(0, math.ceil(_public_resume - time.monotonic()))


def _backoff(headers):
    global _public_resume
    value = str((headers or {}).get('Retry-After', '')).strip()
    try:
        if value.isascii() and value.isdigit():
            delay = int(value)
        else:
            delay = parsedate_to_datetime(value).timestamp() - time.time()
    except (ValueError, TypeError, OverflowError, OSError):
        delay = 60
    with _api_lock:
        _public_resume = max(_public_resume, time.monotonic() + min(86400, max(1, delay)))


def request_json(url: str) -> Any:
    # Both order and item-detail requests share the same API budget.
    # A lock ensures that running sequential/background operations cannot burst
    # above the public API's nominal 3 requests/second.
    global _api_last_call
    with _api_lock:
        remaining = public_cooldown()
        if remaining:
            raise RuntimeError(f'WFM HTTP 429. Повтори через {remaining} с.')
        remaining = _public_network.remaining(time.monotonic())
        if remaining:
            raise RuntimeError(f'Нет ответа Warframe Market. Повтори через {remaining} с.')
        since = time.monotonic() - _api_last_call
        if since < .40:
            time.sleep(.40 - since)
        _api_last_call = time.monotonic()
    req = urllib.request.Request(url, headers=HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=22) as res:
            data = json.load(res)
        with _api_lock:
            _public_network.succeeded()
        return data
    except urllib.error.HTTPError as e:
        if e.code == 429:
            _backoff(e.headers)
        # HTTP 404 may be recoverable (nickname retry); record only code, not
        # the URL, which could contain a profile name or private query.
        log_event('app', 'wfm-public-api-http', level='WARNING', details={'code': e.code})
        raise RuntimeError(f"Warframe Market HTTP {e.code}. Попробуй позже.") from e
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
        with _api_lock:
            _public_network.failed(time.monotonic())
        log_exception('app', 'wfm-public-api-network', e)
        raise RuntimeError("Нет ответа Warframe Market. Проверь подключение и повтори позже.") from e


def read_catalog_cache(directory, known_rows=None, known_stamp=None):
    """Read/validate an exact cache generation, or borrow the already decoded list."""
    try:
        with (directory / "market_items.json").open(encoding="utf-8") as file:
            st = os.fstat(file.fileno())
            stamp = (st.st_mtime_ns, st.st_size, st.st_ino)
            if known_rows and stamp == known_stamp:
                return known_rows, stamp
            rows = json.load(file)
        if isinstance(rows, list) and rows and all(
                isinstance(row, dict) and all(isinstance(row.get(k), str) and row[k]
                                              for k in ("id", "slug")) for row in rows):
            return rows, stamp
    except (OSError, ValueError, UnicodeError):
        pass
    return None, None


def load_catalog(cache_max_age=CATALOG_TTL, *, directory=None, disk_cache=None) -> list[dict]:
    """Fetch public catalog or reuse a validated local generation (no private inventory)."""
    directory = CACHE_DIR if directory is None else directory
    cache = directory / "market_items.json"
    schema_marker = directory / "market_items.schema2"
    rows, stamp = read_catalog_cache(directory) if disk_cache is None else disk_cache
    # Legacy data may help OCR offline, but must never suppress a schema upgrade.
    if rows and schema_marker.is_file() and time.time() - stamp[0] / 1e9 < cache_max_age:
        return rows
    response = request_json(BASE + "/items")
    data = response.get("data", []) if isinstance(response, dict) else []
    if isinstance(data, dict): data = data.get("items", [])
    if not isinstance(data, list) or not data:
        raise RuntimeError("Warframe Market вернул неизвестный формат каталога.")
    # WFM v2 permits valid market products without gameRef. The old filter
    # discarded those products and made the market catalog incomplete.
    clean = [x for x in data if isinstance(x, dict) and isinstance(x.get("slug"), str)
             and x["slug"] and isinstance(x.get("id"), str) and x["id"]]
    if not clean:
        raise RuntimeError("Каталог WFM не содержит товаров с ID и slug.")
    from tempfile import NamedTemporaryFile
    directory.mkdir(parents=True, exist_ok=True)
    stream = NamedTemporaryFile(mode="w", encoding="utf-8", dir=directory, delete=False)
    tmp = Path(stream.name)
    try:
        with stream:
            json.dump(clean, stream, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, cache)
    finally:
        tmp.unlink(missing_ok=True)
    schema_marker.write_text("2", encoding="ascii")
    return clean


def load_order_catalog(cache_max_age=CATALOG_TTL) -> list[dict]:
    """Complete WFM v2 ID→name/slug catalog for interpreting personal orders.

    Some traded items do not expose gameRef and are therefore omitted by the
    inventory-matching catalog. Order IDs must not be resolved from that subset.
    Only public item metadata is cached; no accounts, orders or tokens.
    """
    cache = CACHE_DIR / 'wfm_order_catalog.json'
    if cache.exists() and time.time() - cache.stat().st_mtime < cache_max_age:
        try:
            saved = json.loads(cache.read_text(encoding='utf-8'))
            if isinstance(saved,list) and saved: return saved
        except (OSError, ValueError):
            pass
    payload = request_json(BASE + '/items')
    data = payload.get('data', []) if isinstance(payload, dict) else []
    if isinstance(data, dict): data = data.get('items',[])
    if not isinstance(data,list):
        raise RuntimeError('Warframe Market вернул неизвестный формат справочника товаров')
    items = [obj for obj in data if isinstance(obj,dict) and obj.get('id') and obj.get('slug')]
    if not items:
        raise RuntimeError('В каталоге нет ID и адресов предметов')
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(items, ensure_ascii=False),encoding='utf-8')
    return items


def _detail_cache_path() -> Path:
    return CACHE_DIR / DETAIL_CACHE_FILE


_detail_write_lock = threading.Lock()


def load_detail_cache(*, include_stale=False) -> dict[str, dict]:
    """Public item capabilities and labels. Keep a week of history for offline browsing."""
    try:
        cache = json.loads(_detail_cache_path().read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}
    if not isinstance(cache, dict):
        return {}
    now = time.time()
    max_age = 7 * DETAILS_TTL if include_stale else DETAILS_TTL
    return {slug: rec for slug, rec in cache.items()
            if isinstance(slug, str) and isinstance(rec, dict)
            and type(rec.get("timestamp")) in (int, float)
            and 0 <= now - rec["timestamp"] <= max_age}


def save_detail_cache(cache: dict[str, dict]) -> None:
    from tempfile import NamedTemporaryFile
    # Concurrent requests for different items may finish in either order.
    with _detail_write_lock:
        current = load_detail_cache(include_stale=True)
        for slug, record in cache.items():
            if record["timestamp"] >= current.get(slug, {}).get("timestamp", 0):
                current[slug] = record
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        stream = NamedTemporaryFile(mode="w", encoding="utf-8", dir=CACHE_DIR, delete=False)
        tmp = Path(stream.name)
        try:
            with stream:
                json.dump(current, stream, ensure_ascii=False, separators=(",", ":"))
            os.replace(tmp, _detail_cache_path())
        finally:
            tmp.unlink(missing_ok=True)


def apply_item_detail(item: Item, detail: dict) -> bool:
    """Only a full-item boolean tradable is authoritative.

    The compact /v2/items list normally lacks this field; missing is unknown,
    not false and certainly not true. Complex variants stay blocked.
    """
    if not isinstance(detail, dict):
        return False
    if detail.get("slug") not in (None, item.slug):
        return False
    if isinstance(detail.get("id"), str) and item.market_id and detail["id"] != item.market_id:
        return False
    if item.market_id and item.slug and (detail.get("id"), detail.get("slug")) == (item.market_id, item.slug):
        apply_names(item, detail=detail)
    flag = detail.get("tradable")
    if isinstance(flag, bool):
        item.tradable = flag
    item.bulk = detail.get("bulkTradable") is True
    item.set_root = detail.get("setRoot", item.set_root) is True
    # Conservative: any complex option appearing in list OR detail blocks
    # batch suggestions unless its variant is explicitly implemented.
    max_charges = detail.get("maxCharges")
    # A fresh full-item response is authoritative about optional capabilities.
    # Clear stale values from the compact listing when this field is absent.
    item.max_charges = max_charges if type(max_charges) is int else None
    # Requiem remaining uses are modeled separately from unsupported
    # subtypes and Ayatan star variants.
    charges_complex = bool(max_charges) and not is_requiem_mod(item)
    item.variant_unhandled = (item.set_root
        or bool(detail.get("subtypes")) or charges_complex
        or bool(detail.get("maxAmberStars")) or bool(detail.get("maxCyanStars")))
    # Full-item details take precedence over abbreviated catalog fields. In
    # particular, a stale maxRank must not add a forbidden rank to a POST.
    item.max_rank = (detail["maxRank"] if isinstance(detail.get("maxRank"), int)
                     and not isinstance(detail.get("maxRank"), bool) else None)
    return isinstance(flag, bool)


def market_detail_record(item: Item, cache: dict, *, by_id=False, force=False) -> dict:
    """Get full structural metadata. ID-based lookups verify both catalog identifiers."""
    if not item.slug:
        raise ValueError("Предмет не сопоставлен с рынком")
    cached = cache.get(item.slug)
    if not force and isinstance(cached, dict) and type(cached.get("timestamp")) in (int, float):
        detail = cached.get("detail")
        if (0 <= time.time() - cached["timestamp"] < DETAILS_TTL and isinstance(detail, dict)
                and (not by_id or (detail.get("id"), detail.get("slug")) == (item.market_id, item.slug))):
            return cached
    # Maintain the legacy slug-based lookup for existing inventory callers.
    path = ("/itemId/" + urllib.parse.quote(item.market_id, safe="") if by_id else
            "/item/" + urllib.parse.quote(item.slug, safe=""))
    url = BASE + path
    response = request_json(url)
    detail = response.get("data") if isinstance(response, dict) else None
    if isinstance(detail, dict) and "item" in detail and isinstance(detail["item"], dict):
        detail = detail["item"]
    if not isinstance(detail, dict):
        raise RuntimeError("Неизвестный формат ответа об отдельном предмете")
    if detail.get("slug") not in (None, item.slug):
        raise RuntimeError("Ответ рынка относится к другому предмету")
    if isinstance(detail.get("id"), str) and item.market_id and detail["id"] != item.market_id:
        raise RuntimeError("Несовпадение идентификатора предмета")
    if by_id and (detail.get("id"), detail.get("slug")) != (item.market_id, item.slug):
        raise RuntimeError("Ответ WFM не подтверждает ID и адрес выбранного товара")
    # Keep only capabilities and public labels, never the entire i18n payload.
    fields = ("slug", "id", "tradable", "bulkTradable", "setRoot", "subtypes",
              "maxCharges", "maxAmberStars", "maxCyanStars", "maxRank")
    clean = {k:detail[k] for k in fields if k in detail}
    labels = localized_names(detail, fallback="")
    clean.update({k: labels[k] for k in ("name_ru", "name_en", "aliases") if labels[k]})
    cache[item.slug] = {"timestamp": time.time(), "detail": clean}
    save_detail_cache({item.slug: cache[item.slug]})
    return cache[item.slug]


def fetch_item_detail(item: Item, cache: dict[str, dict] | None = None) -> bool:
    cache = cache if cache is not None else load_detail_cache()
    record = market_detail_record(item, cache)
    return apply_item_detail(item, record["detail"])


def _market_name_key(name: str) -> str:
    """Conservative case/space-insensitive name key (no fuzzy substitutions)."""
    import re
    return re.sub(r'\s+', ' ', name.strip()).casefold()


def _market_english_title(row: dict) -> str:
    # English is used only for candidate discovery; WFM lists locale-specific
    # names. We never infer a sellable market ID from this match.
    i18n = row.get('i18n')
    en = (i18n.get('en') or {}) if isinstance(i18n, dict) else {}
    return en.get('name', '') if isinstance(en, dict) and isinstance(en.get('name'), str) else ''


def _possible_market_candidate(it: Item, market_by_name: dict[str,list[dict]]) -> str:
    """Offer only a *link* to a unique exact-name match. Never trade from it."""
    if not it.game_name or it.game_tradable is False:
        return ''
    candidates=market_by_name.get(_market_name_key(it.game_name), [])
    # Relic WFM listings may use 'Axi A13 Relic' while game data has
    # 'Axi A13 Intact'. Present as a suggestion only, never a trade mapping.
    if not candidates and '/game/projections/' in it.game_ref.lower():
        import re
        relic = re.fullmatch(r'(.+?)\s+(Intact|Exceptional|Flawless|Radiant)', it.game_name, re.I)
        if relic:
            candidates=market_by_name.get(_market_name_key(relic.group(1) + ' Relic'), [])
            candidates=[row for row in candidates if 'relic' in row.get('slug', '').lower()]
    if len(candidates) != 1:
        return ''
    row = candidates[0]
    # A different explicit reference is evidence against a safe match.
    # If WFM has an unrelated gameRef, do not even suggest it.
    ref = row.get('gameRef')
    if isinstance(ref, str) and ref:
        from item_metadata import _normalized_ref
        if _normalized_ref(ref) == _normalized_ref(it.game_ref):
            return row.get('slug', '')
        # Relic variant references are often refinements of the base relic.
        if '/game/projections/' not in it.game_ref.lower():
            return ''
        normalized_ref=_normalized_ref(ref)
        base=_normalized_ref(it.game_ref)
        if not (normalized_ref.startswith(base) and
                normalized_ref[len(base):] in ('bronze','silver','gold','platinum')):
            return ''
    return row.get('slug','')


def attach_catalog(items: list[Item], catalog: list[dict], *, metadata=None) -> tuple[int, int]:
    """Exact gameRef matching only. Never guess identities from names."""
    from item_metadata import _normalized_ref
    by_ref: dict[str, list[dict]] = defaultdict(list)
    by_name: dict[str,list[dict]] = defaultdict(list)
    for x in catalog:
        game_ref = x.get("gameRef")
        if isinstance(game_ref, str) and x.get("slug"):
            by_ref[_normalized_ref(game_ref)].append(x)
        en = _market_english_title(x)
        if en and x.get('slug'):
            by_name[_market_name_key(en)].append(x)
    detail_cache = load_detail_cache()
    recognized = 0
    ambiguous = 0
    for it in items:
        ref = _normalized_ref(it.game_ref)
        matches = by_ref.get(ref, [])
        apply_names(it, matches[0] if len(matches) == 1 else None, metadata.get(ref) if metadata else None)
        it.slug = it.market_id = it.market_candidate_slug = ""
        it.tradable = it.game_tradable
        it.bulk = it.variant_unhandled = it.set_root = False
        it.max_charges = None
        it.best_sell = it.best_buy = it.price_checked = None
        # When identical gameRefs correspond to multiple variants, refuse to guess.
        if len(matches) != 1:
            if len(matches) > 1: ambiguous += 1
            if not matches:
                it.market_candidate_slug=_possible_market_candidate(it, by_name)
            continue
        m = matches[0]
        max_rank = m.get("maxRank")
        if it.rank is not None and it.rank > 0 and not isinstance(max_rank, int):
            # Could be mod without explicit rank in list; query may support rank later.
            pass
        it.slug = m["slug"]
        it.market_id = m.get("id", "") if isinstance(m.get("id"), str) else ""
        it.tradable = m.get("tradable") if isinstance(m.get("tradable"), bool) else None
        it.bulk = m.get("bulkTradable") is True
        it.set_root = m.get("setRoot") is True
        max_charges = m.get("maxCharges")
        it.max_charges = max_charges if isinstance(max_charges, int) else None
        it.variant_unhandled = (bool(m.get("subtypes")) or bool(m.get("maxAmberStars"))
                                or bool(m.get("maxCyanStars")) or it.set_root
                                or (bool(max_charges) and not is_requiem_mod(it)))
        it.max_rank = max_rank if isinstance(max_rank, int) else None
        cached = detail_cache.get(it.slug)
        if isinstance(cached, dict) and isinstance(cached.get("detail"), dict):
            apply_item_detail(it, cached["detail"])
        recognized += 1
    return recognized, ambiguous


def _top_price(orders: list[dict], side: str, variant=()) -> tuple[float | None, int]:
    if not isinstance(orders, list):
        raise RuntimeError("Неверный формат топ-ордеров.")
    if not orders:
        return None, 1
    # WFM ranks /top. An unreadable best offer is not an empty market.
    order = orders[0]
    if not isinstance(order, dict) or order.get("type", side) != side:
        raise RuntimeError("Некорректная сторона котировки WFM.")
    for field, expected in variant:
        # A charges-capable /top endpoint may omit its filtered charges.
        if field == 'charges' and order.get(field) is None:
            continue
        if type(order.get(field)) is not int or order[field] != expected:
            raise RuntimeError("Вариант котировки не соответствует запросу WFM.")
    price = order.get("platinum")
    per_trade = order.get("perTrade")
    if per_trade is None:
        per_trade = 1
    if (type(price) not in (int, float) or not math.isfinite(price) or price <= 0
            or type(per_trade) is not int or per_trade <= 0):
        raise RuntimeError("Некорректная котировка WFM.")
    return float(price), per_trade


EMPTY_TOP_TTL = 30
_MAX_TOP_FLIGHTS = 32
_MAX_EMPTY_TOP = 512
_top_condition = threading.Condition()
_top_flights = {}
_empty_top = OrderedDict()


def _read_top_quote(uri, variant=()):
    response = request_json(uri)
    data = response.get("data") if isinstance(response, dict) else None
    if not isinstance(data, dict) or response.get("error") or response.get("errors"):
        raise RuntimeError("Неизвестный формат ответа по объявлениям.")
    sell = _top_price(data.get("sell"), "sell", variant)
    buy = _top_price(data.get("buy"), "buy", variant)
    return sell, buy, time.time()


def top_quote(slug, *, rank=None, charges=None, params=()):
    """Share only public /top reads. Never share mutable Items or a full book."""
    uri = BASE + "/orders/item/" + urllib.parse.quote(slug, safe="") + "/top"
    if params:
        uri += "?" + urllib.parse.urlencode(sorted(params))
    key = (uri, rank, charges, tuple(sorted(HEADERS.items())))
    with _top_condition:
        while True:
            cached = _empty_top.get(key)
            if cached:
                if time.monotonic() < cached[0]:
                    return cached[1]
                del _empty_top[key]
            flight = _top_flights.get(key)
            if flight is not None:
                leader = False
                break
            if len(_top_flights) < _MAX_TOP_FLIGHTS:
                flight = _top_flights[key] = Future()
                leader = True
                break
            _top_condition.wait()
    if not leader:
        return flight.result()
    try:
        quote = _read_top_quote(uri, [(k,v) for k,v in params if k in ('rank','charges')])
        if quote[0][0] is None and quote[1][0] is None:
            with _top_condition:
                _empty_top[key] = (time.monotonic() + EMPTY_TOP_TTL, quote)
                if len(_empty_top) > _MAX_EMPTY_TOP:
                    _empty_top.popitem(last=False)
        flight.set_result(quote)
        return quote
    except BaseException as exc:
        flight.set_exception(exc)
        raise
    finally:
        with _top_condition:
            del _top_flights[key]
            _top_condition.notify_all()


def inventory_quote_variant(item: Item, *, browsing=False) -> dict:
    """Use only the rank and charge fields advertised by this WFM product."""
    params = {}
    if type(item.max_rank) is int and item.max_rank > 0 and type(item.rank) is int:
        if not 0 <= item.rank <= item.max_rank:
            raise ValueError('Ранг предмета не соответствует каталогу WFM')
        params['rank'] = item.rank
    if is_requiem_mod(item):
        if type(getattr(item, 'max_charges', None)) is int and type(item.charges) is int:
            if not 0 <= item.charges <= item.max_charges:
                raise ValueError('Заряды предмета не соответствуют каталогу WFM')
            params['charges'] = item.charges
        if not browsing and not params:
            raise ValueError('Для точной цены Реквиема нужен подтверждённый вариант WFM')
    return params


def fetch_top_orders(item: Item) -> None:
    if not item.slug:
        raise ValueError("Предмет ещё не сопоставлен с каталогом.")
    params = inventory_quote_variant(item)
    sell, buy, checked = top_quote(item.slug, rank=item.rank, charges=item.charges, params=params.items())
    item.best_sell, item.sell_per_trade = sell
    item.best_buy, item.buy_per_trade = buy
    item.price_checked = checked


def normalize_public_profile(username: str) -> str:
    """Accept the actual WFM profile slug OR the public profile URL."""
    name=username.strip()
    if name.startswith(('https://','http://')):
        parsed=urllib.parse.urlparse(name)
        if parsed.scheme != 'https' or (parsed.hostname or '').lower() not in ('warframe.market','www.warframe.market'):
            raise ValueError('Вставь ссылку на профиль именно warframe.market.')
        parts=[urllib.parse.unquote(part) for part in parsed.path.split('/') if part]
        if len(parts)!=2 or parts[0].lower()!='profile':
            raise ValueError('Нужна ссылка вида https://warframe.market/profile/ИМЯ_WFM')
        name=parts[1]
    if not name or len(name)>120 or any(c.isspace() or c in '/\\?#' for c in name):
        raise ValueError('Укажи ник профиля Warframe Market, не ник в игре, либо ссылку на профиль.')
    return name


def _is_public_not_found(error: BaseException) -> bool:
    cause=getattr(error,'__cause__',None)
    return isinstance(cause,urllib.error.HTTPError) and cause.code==404


def get_public_user_orders(username: str) -> list[dict]:
    """Read visible orders only; resolve public WFM slug to userId on 404.

    404 is not an empty order list. A game IGN can differ from the market slug.
    """
    name=normalize_public_profile(username)
    uri=BASE+'/orders/user/'+urllib.parse.quote(name,safe='')
    try:
        payload=request_json(uri)
    except RuntimeError as exc:
        if not _is_public_not_found(exc):
            raise
        # The public user slug is often normalized to lowercase by the site.
        # Retrying a READ on 404 is safe and does not create any WFM order.
        canonical=name.lower()
        if canonical != name:
            try:
                response=request_json(BASE+'/orders/user/'+urllib.parse.quote(canonical,safe=''))
                data=response.get('data') if isinstance(response,dict) else None
                if not isinstance(data,list):
                    raise RuntimeError('Некорректный ответ при проверке публичного ника.')
                return [o for o in data if isinstance(o,dict)]
            except RuntimeError as retry_error:
                if not _is_public_not_found(retry_error):
                    raise
        # A verified profile might be addressable by userId even when its slug is not.
        try:
            user_data=request_json(BASE+'/user/'+urllib.parse.quote(canonical,safe=''))
        except RuntimeError as lookup_error:
            if _is_public_not_found(lookup_error):
                raise ValueError('Профиль Warframe Market не найден. Проверь ник WFM (не ник в игре) или вставь ссылку с сайта.') from None
            raise
        user=(user_data or {}).get('data') if isinstance(user_data,dict) else None
        user_id=user.get('id') if isinstance(user,dict) else None
        if not isinstance(user_id,str) or not user_id:
            raise RuntimeError('Профиль WFM доступен, но сервер не вернул идентификатор пользователя.')
        try:
            payload=request_json(BASE+'/orders/userId/'+urllib.parse.quote(user_id,safe=''))
        except RuntimeError as id_error:
            if _is_public_not_found(id_error):
                raise RuntimeError('WFM нашёл профиль, но API публичных ордеров недоступно. Попробуй позже.') from None
            raise
    data=payload.get('data') if isinstance(payload,dict) else None
    if not isinstance(data,list):
        raise RuntimeError('Не удалось прочитать список публичных объявлений профиля WFM')
    return [x for x in data if isinstance(x,dict)]


def market_link(item: Item) -> str:
    return "https://warframe.market/items/" + urllib.parse.quote(item.slug, safe="")


def fetch_item_orders(item: Item) -> list[dict]:
    """Browse the full online list, supplemented by server-verified top orders.

    /orders/item is the full listing (including offline accounts); /top is a
    separate server-filtered online list.  Some optional order fields can be
    absent in a full listing.  We MUST NOT silently discard a verified online
    top order merely because one of those optional fields is omitted.
    """
    if not item.slug:
        raise ValueError("Предмет не найден на Warframe Market")
    path = BASE + "/orders/item/" + urllib.parse.quote(item.slug, safe="")
    full: list[dict] = []
    top: dict[str, list[dict]] = {}
    errors = []
    try:
        response = request_json(path)
        data = response.get("data") if isinstance(response, dict) else None
        if not isinstance(data, list):
            raise RuntimeError("Неверный формат полного списка ордеров")
        full = [dict(o) for o in data if isinstance(o, dict)]
    except Exception as exc:
        errors.append(f"общий список: {exc}")

    top_url = path + "/top"
    # On the /top endpoint the server itself applies this exact variant filter.
    # Used/installed Requiems with unknown charges remain browse-only: show all.
    variant = inventory_quote_variant(item, browsing=True)
    if variant:
        top_url += "?" + urllib.parse.urlencode(variant)
    try:
        response = request_json(top_url)
        data = response.get("data") if isinstance(response, dict) else None
        if not isinstance(data, dict) or not all(isinstance(data.get(k), list) for k in ("sell", "buy")):
            raise RuntimeError("Неверный формат топ-ордеров")
        top = {k: data[k] for k in ("sell", "buy")}
    except Exception as exc:
        errors.append(f"топ-ордера: {exc}")

    if len(errors) == 2:
        raise RuntimeError("; ".join(errors))

    result = list(full)
    index = {o["id"]: o for o in result if isinstance(o.get("id"), str)}
    for kind, orders in top.items():
        for raw in orders:
            if not isinstance(raw, dict):
                continue
            # Trust the server-filtered /top ONLY for online presence and an
            # exact variant explicitly requested via a query parameter.
            o = dict(raw)
            if o.get("type") not in (None, kind):
                continue
            o["type"] = kind
            if 'charges' in variant:
                if o.get("charges") not in (None, item.charges):
                    continue
                o["_top_charges_verified"] = True
                o.setdefault("charges", item.charges)
            if 'rank' in variant:
                if is_requiem_mod(item) and o.get("rank") is None:
                    continue
                if o.get("rank") not in (None, item.rank):
                    continue
                o["_top_rank_verified"] = True
                o.setdefault("rank", item.rank)
            o["_top_online_verified"] = True
            o["_from_top"] = True
            key = o.get("id")
            if isinstance(key, str) and key in index:
                existing = index[key]
                for field in ("_top_online_verified", "_top_charges_verified",
                              "_top_rank_verified", "_from_top"):
                    if o.get(field):
                        existing[field] = True
                # Prefer full-list user details; top may have a fresher status.
                if isinstance(o.get("user"), dict):
                    existing["user"] = o["user"]
                for field in ("charges", "rank"):
                    if existing.get(field) is None and field in o:
                        existing[field] = o[field]
            else:
                result.append(o)
                if isinstance(key, str):
                    index[key] = o
    return result


def filter_live_orders(orders: list[dict], item: Item, kind: str = "sell") -> list[dict]:
    """Only online sellers/buyers and exact supported mod variant.

    For other items with mixed subtypes, never silently pretend listings match
    the inventory: leave browsing visible but avoid using them as exact prices.
    """
    if kind not in ("sell", "buy"):
        return []
    variant = inventory_quote_variant(item, browsing=True)
    filtered = []
    for order in orders:
        if not isinstance(order, dict) or order.get("type") != kind:
            continue
        user = order.get("user")
        online = (isinstance(user, dict) and user.get("status") in ("online", "ingame"))
        if not online and not order.get("_top_online_verified"):
            continue
        if order.get("visible") is False:
            continue
        if is_requiem_mod(item):
            # Unknown used-mod charges are not suitable for automatically
            # posting a sale, but should not suppress browsing market orders.
            if 'rank' in variant and order.get('rank') != item.rank:
                continue
            if ('charges' in variant or not variant) and item.charges is not None and order.get('charges') != item.charges:
                continue
        elif isinstance(item.max_rank, int) and item.max_rank > 0 and item.rank is not None:
            if order.get("rank", 0) != item.rank and not order.get("_top_rank_verified"):
                continue
        platinum = order.get("platinum")
        if not isinstance(platinum, (int,float)) or platinum <= 0:
            continue
        filtered.append(order)
    filtered.sort(key=lambda o: (o["platinum"] / max(1,(o.get("perTrade") or 1)),
                                  str((o.get("user") or {}).get("ingameName", "")).lower()),
                  reverse=(kind == "buy"))
    return filtered
