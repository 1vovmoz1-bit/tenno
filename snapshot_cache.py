"""A local, sanitized copy of the last successful inventory import.

Never persist the helper's raw JSON, session values, account identifiers, mod
instance IDs, loadouts, passwords or authentication tokens. A restored snapshot
is read-only. Only a fresh, verified inventory sync can enable SELL operations.
"""
from __future__ import annotations
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from core import COLLECTION_SECTIONS, VOID_TRACES_REF, Item, Snapshot
from item_names import localized_names

CACHE_PATH = Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'TennoTrade' / 'last_inventory_snapshot.json'
SCHEMA = 1
MAX_BYTES = 8_000_000
SOURCES = {'MiscItems', 'Recipes', 'RawUpgrades', 'Upgrades', 'SpecialItems',
           'Consumables', 'FusionTreasures', 'EmailItems', 'CrewShipRawSalvage'}


def _public_labels(row):
    # Only public display fields cross the cache boundary. Never restore a
    # game_name (used by candidate matching), market ID, slug or permission.
    def label(value):
        return isinstance(value, str) and 0 < len(value) <= 256 and value.isprintable()

    names = {key: row[key] for key in ('name_ru', 'name_en') if label(row.get(key))}
    aliases = row.get('aliases')
    if isinstance(aliases, list):
        clean = [value for value in aliases[:32] if label(value)]
        if clean:
            names['aliases'] = clean
    return names


def _safe_item(item: Item) -> dict:
    return {'source': item.source, 'game_ref': item.game_ref,
            'quantity': item.quantity, 'equipped_quantity': item.equipped_quantity,
            'rank': item.rank, 'charges': item.charges,
            **_public_labels(localized_names(item, fallback='')),
            **({'unverified_quantity': item.unverified_quantity} if item.unverified_quantity else {})}


def _atomic_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    if len(data) > MAX_BYTES:
        raise ValueError('Снимок слишком велик для локального кэша.')
    tmp = path.with_suffix('.json.tmp')
    try:
        with tmp.open('wb') as stream:
            stream.write(data)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def last_sale_time(path: Path) -> int:
    """A missing file is a first run. A damaged record must not unlock SELL."""
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
        stamp = record.get("sold_at") if isinstance(record, dict) else None
        if type(stamp) is int and stamp > 0:
            return stamp
    except FileNotFoundError:
        return 0
    except (OSError, ValueError, RecursionError):
        pass
    return -1


def save_last_snapshot(sn: Snapshot, path: Path = CACHE_PATH) -> None:
    if not sn.verified_for_trading:
        return  # Incomplete or unverifiable snapshot never replaces the good one.
    _atomic_json(path, {'schema': SCHEMA, 'item_count': len(sn.items), 'saved_utc': datetime.now(timezone.utc).isoformat(),
                        'synced_utc': sn.synced_utc, 'mastery_rank': sn.mastery_rank,
                        'trades_left': sn.trades_left, 'examined_records': sn.examined_records,
                        'fingerprint': sn.fingerprint, 'items': [_safe_item(x) for x in sn.items],
                        'progress_known': sn.progress_known,
                        'collection_quantities': sn.collection_quantities,
                        'collection_sections': sorted(sn.collection_sections),
                        'progress_xp': sn.progress_xp, 'owned_equipment': sorted(sn.owned_equipment)})


def load_last_snapshot(path: Path = CACHE_PATH) -> tuple[Snapshot, str] | None:
    try:
        if not path.is_file() or path.stat().st_size > MAX_BYTES:
            return None
        saved = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(saved, dict) or saved.get('schema') != SCHEMA:
            return None
        rows = saved.get('items')
        if not isinstance(rows, list) or len(rows) > 100_000:
            return None
        # Older caches only had a reliable non-empty representation.
        count = saved.get('item_count')
        if (not rows or 'item_count' in saved) and (type(count) is not int or count != len(rows)):
            return None
        if not rows:
            # item_count alone is not evidence that a complete snapshot was
            # saved. A truncated/synthetic header must not look like known zero.
            if (not isinstance(saved.get('fingerprint'), str) or not saved['fingerprint'].strip()
                    or type(saved.get('examined_records')) is not int or saved['examined_records'] < 0
                    or not isinstance(saved.get('saved_utc'), str)
                    or datetime.fromisoformat(saved['saved_utc']).tzinfo is None):
                return None
        items = []
        for row in rows:
            if not isinstance(row, dict): return None
            source, ref = row.get('source'), row.get('game_ref')
            qty, equipped = row.get('quantity'), row.get('equipped_quantity')
            rank, charges = row.get('rank'), row.get('charges')
            unknown = row.get('unverified_quantity', 0)
            if (source not in SOURCES or not isinstance(ref, str) or
                not ref.startswith('/Lotus/') or len(ref) > 512 or
                type(qty) is not int or type(equipped) is not int or
                type(unknown) is not int or not 0 <= unknown <= 10**9 or
                not 0 <= qty <= 10**9 or not 0 <= equipped <= 10**9 or
                (rank is not None and (type(rank) is not int or not 0 <= rank <= 100)) or
                (charges is not None and (type(charges) is not int or not 0 <= charges <= 100))):
                return None
            if source == 'Upgrades' and rank is None:
                # Earlier cache versions could count unidentified variants as free.
                unknown, qty = unknown + qty, 0
            items.append(Item(key=f'{source}:{ref}:{rank}', source=source, game_ref=ref,
                              quantity=qty, equipped_quantity=equipped, rank=rank, charges=charges,
                              unverified_quantity=unknown, **localized_names(_public_labels(row), fallback='')))
        xp = saved.get('progress_xp')
        xp = {ref: value for ref, value in xp.items()
              if isinstance(ref, str) and ref.startswith('/lotus/') and len(ref) <= 512
              and type(value) is int and 0 <= value <= 100_000_000} if isinstance(xp, dict) else {}
        owned = saved.get('owned_equipment')
        owned = {ref for ref in owned if isinstance(ref, str) and ref.startswith('/lotus/')
                 and len(ref) <= 512} if isinstance(owned, list) else set()
        quantities = saved.get('collection_quantities')
        sections = saved.get('collection_sections')
        # Schema 1 before collection support has no coverage information.
        if (not isinstance(quantities, dict) or len(quantities) > 100_000 or
                not isinstance(sections, list) or not all(isinstance(s, str) for s in sections) or
                not all(isinstance(ref, str) and ref.startswith('/lotus/') and len(ref) <= 512
                        and (n is None or type(n) is int and 0 <= n <= 10**9)
                        for ref, n in quantities.items())):
            quantities, sections = {}, []
        sections = set(sections).intersection(COLLECTION_SECTIONS)
        sn = Snapshot(mastery_rank=saved.get('mastery_rank') if type(saved.get('mastery_rank')) is int else None,
                      trades_left=saved.get('trades_left') if type(saved.get('trades_left')) is int else None,
                      synced_utc=str(saved.get('synced_utc') or 'Неизвестно'), items=items,
                      examined_records=int(saved.get('examined_records') or len(items)),
                      fingerprint=str(saved.get('fingerprint') or ''), verified_for_trading=False,
                      progress_xp=xp, progress_known=saved.get('progress_known') is True,
                      owned_equipment=owned, collection_quantities=quantities,
                      collection_sections=sections, void_traces=quantities.get(VOID_TRACES_REF))
        return sn, str(saved.get('saved_utc') or '')
    except (OSError, ValueError, TypeError, OverflowError, UnicodeError):
        return None
