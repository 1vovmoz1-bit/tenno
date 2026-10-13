"""Inventory navigation. One primary category per inventory entry.

Requiem mods are identified by DE game reference, never by common words
such as Khra/Xata appearing in unrelated Grimoire mods.
"""
from __future__ import annotations

CATEGORY_NAMES = (
    ("all", "Все"),
    ("requiem", "Реквием (Кува)"),
    ("prime", "Чертежи/части"),
    ("mods", "Моды"),
    ("arcanes", "Арканы"),
    ("relics", "Реликвии"),
    ("misc", "Прочее"),
)

REQUIEM_PREFIX = "/lotus/upgrades/mods/immortal/immortal"
# Includes ImmortalOne...Eight and ImmortalWildcard (Oull). Explicitly
# excludes Antivirus... mods which share the directory.


def is_requiem_mod(item) -> bool:
    ref = (getattr(item, "game_ref", "") or "").lower()
    return ref.startswith(REQUIEM_PREFIX) and ref.endswith("mod")


def item_category(item) -> str:
    ref = (item.game_ref or "").lower()
    source = item.source
    if is_requiem_mod(item):
        return "requiem"
    if "/upgrades/cosmeticenhancers/" in ref:
        return "arcanes"
    if "/game/projections/" in ref:
        return "relics"
    # Scene and Ayatan now intentionally go into Misc.
    if "/items/photobooth/" in ref or (item.slug or "").endswith("_scene"):
        return "misc"
    if source == "FusionTreasures" or "/items/fusiontreasures/" in ref:
        return "misc"
    if source in ("RawUpgrades", "Upgrades"):
        return "mods"
    if source == "Recipes" or "/types/recipes/" in ref:
        return "prime"
    name = (item.name or "").lower()
    slug = (item.slug or "").lower()
    if "prime" in slug or "прайм" in name or " prime" in name:
        return "prime"
    return "misc"


def filter_by_category(items, category: str):
    if category == "all":
        return list(items)
    return [item for item in items if item_category(item) == category]
