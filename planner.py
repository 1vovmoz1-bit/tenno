"""Safety-first batch sale planning. No authentication and no trade API writes."""
from __future__ import annotations
from dataclasses import dataclass
import math
import time
from categories import is_requiem_mod
from typing import Optional

MAX_PRICE_AGE = 15 * 60

@dataclass
class Draft:
    item_key: str
    name: str
    slug: str
    quantity: int
    platinum: int
    rank: Optional[int]
    market_id: str
    inventory_qty: int
    snapshot_token: str
    based_on_price: Optional[float]
    based_on_time: float
    is_manual_tradability: bool = False
    approved: bool = False
    reason: str = ""
    charges: Optional[int] = None
    manual_price: bool = False  # Explicit user-set price, not an automatic quote.
    allow_unverified_charges: bool = False  # Explicit one-item manual listing only.

    @property
    def expected_total(self) -> int:
        return self.quantity * self.platinum



def auto_confirm_synced_mod(item, verified_snapshot: bool = False) -> bool:
    """Avoid the redundant tradability toggle for freshly synced owned mods.

    Unknown WFM list flags are common; a verified game inventory and *exact*
    market ID may qualify an owned mod without claiming its WFM flag is True.
    Never override an explicit no-trade flag, partial stock, or unsafe variant.
    This permission is intentionally NOT used for bulk suggestions or other
    inventory categories.
    """
    if not verified_snapshot or item.source not in ('RawUpgrades', 'Upgrades'):
        return False
    if item.tradable is not None or item.game_tradable is False:
        return False
    if not item.slug or not item.market_id or item.quantity < 1:
        return False
    if item.variant_unhandled:
        return False
    if is_requiem_mod(item):
        return (item.source == 'RawUpgrades' and item.charges == 3
                and item.max_charges in (None, 3))
    # The existing eligible() check also rejects unknown rank limits.
    if item.rank is not None and item.max_rank is None:
        return False
    return True


def eligible(item, manual_check: bool=False, *, allow_unverified_charges: bool=False) -> tuple[bool,str]:
    """Fail closed on known no-trade and on unhandled variants.

    The user may independently confirm a missing tradable flag, not an explicit false.
    """
    if item.slug == "saturn_six_scene":
        return False, "Сцена Сатурн 6 — исключена как непередаваемая"
    if not item.slug or not item.market_id:
        return False, "Нет однозначного соответствия каталогу и ID рынка"
    if item.tradable is False:
        return False, "Warframe Market указывает tradable=false"
    if item.tradable is not True and not manual_check:
        return False, "Статус обмена не подтверждён; нужна ручная проверка в игре"
    if item.source == "FusionTreasures":
        return False, "Скульптуры: требуется отдельная проверка количества звёзд"
    if is_requiem_mod(item):
        if item.source not in ("RawUpgrades", "Upgrades"):
            return False, "Источник Реквием-мода не поддерживается"
        if item.max_charges is not None and (type(item.max_charges) is not int
                                             or not 1 <= item.max_charges <= 3):
            return False, "Каталог сообщает неподдерживаемый максимум зарядов"
        if item.charges is not None and (type(item.charges) is not int
                                         or not 0 <= item.charges <= (item.max_charges or 3)):
            return False, "Некорректное известное количество зарядов"
        if not allow_unverified_charges:
            # Automatic/batch selections still only use verified virgin stacks.
            if item.charges != 3 or item.source != "RawUpgrades":
                return False, "Для автоматической продажи нужны новые моды 3/3"
            if item.max_charges not in (None, 3):
                return False, "Неподдерживаемый максимум зарядов Реквием-мода"
    if item.variant_unhandled:
        return False, "Вариант/заряды/звёзды не определены; нельзя выставлять вслепую"
    if item.quantity < 1:
        return False, "Предмет отсутствует в инвентаре"
    if item.rank is not None and item.max_rank is None and not is_requiem_mod(item):
        return False, "Каталог не подтверждает характеристики рангов модов"
    return True, "Подтверждён доступ к обмену" if item.tradable is True else "Пользователь проверил обмен вручную"


def suggest_price(item, undercut: bool = False) -> Optional[int]:
    """Existing live SELL order is an ASK, not a completed sale; do not promise liquidity."""
    if item.sell_unit is None or not math.isfinite(item.sell_unit) or item.sell_unit <= 0:
        return None
    # For bulk offers, use a price per unit only when perTrade is exactly 1.
    # Non-comparable bulk listings require user review.
    if item.sell_per_trade != 1:
        return None
    baseline = math.ceil(item.sell_unit)
    return max(1, baseline-1) if undercut else max(1, baseline)


def make_draft(item, snapshot_token: str, *, platinum: Optional[int] = None,
               quantity: int = 1, manual_check: bool = False,
               undercut: bool = False, manual_price: bool = False,
               allow_unverified_charges: bool = False,
               confirmed_charges: Optional[int] = None) -> Draft:
    ok, why = eligible(item, manual_check=manual_check,
                       allow_unverified_charges=allow_unverified_charges)
    if not ok:
        raise ValueError(why)
    if not isinstance(quantity,int) or not 1 <= quantity <= item.quantity:
        raise ValueError("Количество должно быть в пределах доступного запаса")
    # Auto-priced suggestions still demand fresh WFM data. For an explicitly
    # priced one-item order, the user's chosen price need not match a live quote.
    if manual_price and platinum is None:
        raise ValueError("Для ручного выставления укажи цену")
    if not manual_price and (item.price_checked is None or time.time()-item.price_checked > MAX_PRICE_AGE):
        raise ValueError("Цена устарела. Обновите цены на рынке перед добавлением")
    suggested = suggest_price(item, undercut=undercut)
    if platinum is None:
        if suggested is None:
            raise ValueError("Нет сопоставимого онлайн SELL; цена задаётся вручную")
        platinum = suggested
    if not isinstance(platinum,int) or not 1 <= platinum <= 900000:
        raise ValueError("Цена должна быть от 1 до 900000 платины")
    if item.bulk and quantity > 1 and not is_requiem_mod(item):
        # For bulk items a listing needs explicit perTrade from 1 to 6.
        # We currently publish nothing, but avoid preparing ambiguous batches.
        raise ValueError("Оптовые позиции: пока создайте отдельное объявление на 1 шт.")
    charges = item.charges if is_requiem_mod(item) else None
    if is_requiem_mod(item) and allow_unverified_charges:
        if charges is not None and confirmed_charges is not None and confirmed_charges != charges:
            raise ValueError("Подтверждённые заряды не совпадают с инвентарём")
        if charges is None and item.max_charges is not None:
            if type(confirmed_charges) is not int or not 0 <= confirmed_charges <= item.max_charges:
                raise ValueError("Выбери фактические заряды мода для WFM")
            charges = confirmed_charges
        elif charges is None and confirmed_charges is not None:
            if type(confirmed_charges) is not int or not 0 <= confirmed_charges <= 3:
                raise ValueError("Заряды должны быть от 0 до 3")
            charges = confirmed_charges
    return Draft(
        item_key=item.key, name=item.name, slug=item.slug, quantity=quantity,
        platinum=platinum, rank=None if is_requiem_mod(item) else item.rank, market_id=item.market_id,
        inventory_qty=item.quantity, snapshot_token=snapshot_token,
        based_on_price=item.sell_unit, based_on_time=item.price_checked,
        is_manual_tradability=manual_check, reason=why,
        charges=charges, manual_price=manual_price,
        allow_unverified_charges=allow_unverified_charges,
    )


def validate_batch(drafts: list[Draft], items_by_key: dict, current_token: str,
                   now: Optional[float] = None) -> list[str]:
    now = time.time() if now is None else now
    problems: list[str] = []
    if not drafts:
        return ["Пакет пуст"]
    grouped = {}
    by_listing = {}
    for d in drafts:
        it = items_by_key.get(d.item_key)
        if d.snapshot_token != current_token:
            problems.append(f"{d.name}: снимок инвентаря изменился")
        if it is None:
            problems.append(f"{d.name}: предмет больше не найден")
            continue
        ok, why = eligible(it, manual_check=d.is_manual_tradability,
                           allow_unverified_charges=d.allow_unverified_charges)
        if not ok: problems.append(f"{d.name}: {why}")
        if d.quantity <= 0 or d.platinum <= 0:
            problems.append(f"{d.name}: некорректная цена или количество")
        if not d.manual_price and (d.based_on_time <= 0 or now - d.based_on_time > MAX_PRICE_AGE):
            problems.append(f"{d.name}: сравнение с рынком устарело (>15 минут)")
        grouped[d.item_key] = grouped.get(d.item_key, 0)+d.quantity
        listing_key = (d.market_id,d.rank,d.charges)
        if listing_key in by_listing and by_listing[listing_key] != d.item_key:
            problems.append(f"{d.name}: в пакет уже добавлено объявление на тот же предмет/ранг")
        by_listing[listing_key] = d.item_key
        if not (it.slug == d.slug and it.market_id == d.market_id):
            problems.append(f"{d.name}: изменились данные каталога")
        if (None if is_requiem_mod(it) else it.rank) != d.rank:
            problems.append(f"{d.name}: изменился ранг предмета")
        if is_requiem_mod(it):
            if it.charges is not None and d.charges != it.charges:
                problems.append(f"{d.name}: изменилось количество зарядов")
            if it.charges is None and it.max_charges is not None and (
                type(d.charges) is not int or not 0 <= d.charges <= it.max_charges):
                problems.append(f"{d.name}: требуется подтверждённое количество зарядов")
    for key, n in grouped.items():
        it = items_by_key.get(key)
        if it is not None and n>it.quantity:
            problems.append(f"{it.name}: в пакет добавлено {n}, в инвентаре только {it.quantity}")
    return problems


def proposals(items, snapshot_token: str, *, limit: int=12, undercut: bool=False):
    """Order by asking price, not fabricated demand or sell-through."""
    candidates=[]
    for it in items:
        if not eligible(it)[0]: continue
        if it.price_checked is None or time.time()-it.price_checked > MAX_PRICE_AGE: continue
        if suggest_price(it, undercut) is None: continue
        try: d=make_draft(it,snapshot_token,undercut=undercut)
        except ValueError: continue
        candidates.append(d)
    candidates.sort(key=lambda d: (d.platinum, d.inventory_qty), reverse=True)
    unique=[]
    seen=set()
    for d in candidates:
        k=(d.market_id,d.rank,d.charges)
        if k not in seen:
            unique.append(d)
            seen.add(k)
        if len(unique)>=limit:break
    return unique


def clean_export(d: Draft) -> dict:
    """No account secrets or game identifiers in generated review files."""
    return {
        "item":d.name, "slug":d.slug, "quantity":d.quantity,
        "platinum_per_unit":d.platinum, "platinum_total":d.expected_total,
        "rank":d.rank, "charges":d.charges,
        "user_verified_tradability":d.is_manual_tradability,
        "approved":d.approved,
        "url":"https://warframe.market/items/"+d.slug,
    }


def conflicts_with_visible_sell_orders(drafts: list[Draft], orders: list[dict]) -> list[str]:
    """Existing visible listings should be reviewed before adding identical sells.

    This cannot detect hidden orders without authenticated access.
    """
    own_ids={str(o.get("itemId")) for o in orders if o.get("type") == "sell" and o.get("visible", True)}
    return [d.name for d in drafts if d.market_id in own_ids]
