"""Translate in-memory Tenno Trade records into the relic planner's JSON snapshot."""

import math
import re
from collections.abc import Mapping

from relic_contents import STATES, TIERS, identity


_SLUG = re.compile(r"[a-z0-9][a-z0-9_-]{0,125}")
_CODE = re.compile(r"[A-Z][0-9]{1,4}")


def _text(value):
    return value.strip() if isinstance(value, str) else ""


def _slug(value):
    return value if isinstance(value, str) and _SLUG.fullmatch(value) else None


def _count(value):
    return value if type(value) is int and value >= 0 else None


def _number(value):
    if type(value) is int:
        return _count(value)
    if type(value) is float and math.isfinite(value) and value >= 0:
        return value
    return None


def _field(item, key):
    return item.get(key) if isinstance(item, Mapping) else getattr(item, key, None)


def _inventory(items, issues):
    stacks = {}
    for item in items:
        ref = _text(_field(item, "game_ref"))
        if "/game/projections/" not in ref.casefold() and _field(item, "category") != "relics":
            continue
        game_name = _text(_field(item, "game_name"))
        name = _text(_field(item, "name"))
        relic = identity(game_name or name, ref)
        if name and game_name and (relic is None or relic["state"] is None):
            alternate = identity(name, ref)
            if alternate and (relic is None or (relic["tier"], relic["code"]) == (alternate["tier"], alternate["code"])):
                relic = alternate
        if relic is None:
            issues.append("Не удалось определить серию и код одной из реликвий инвентаря.")
            continue
        key = (f"{relic['tier']} {relic['code']}", relic["state"])
        quantity = _count(_field(item, "quantity"))
        if quantity is None:
            issues.append(f"{key[0]} — в инвентаре не указано корректное количество.")
        elif quantity:
            stacks[key] = stacks.get(key, 0) + quantity
    return [{"id": name, "state": state, "quantity": qty} for (name, state), qty in stacks.items()]


def _add_price(prices, slug, market):
    if not slug or not isinstance(market, Mapping):
        return
    checked = _number(market.get("checked"))
    previous = prices.get(slug)
    if previous and previous["checked"] is not None and (checked is None or checked < previous["checked"]):
        return
    price = {"platinum": _number(market.get("sell")), "source": "Warframe.market · продажа", "checked": checked}
    status = market.get("status")
    if status in ("fresh", "stale"):
        price["stale"] = status == "stale"
    prices[slug] = price


def _rewards(rows, relic_id, state, prices):
    rewards = []
    for slot, raw in enumerate(rows, start=1):
        row = raw if isinstance(raw, Mapping) else {}
        slug = _slug(row.get("slug"))
        label = _text(row.get("name"))
        original = _text(row.get("name_en")) or label
        fallback = f"drop:{original.casefold()}" if original else f"slot:{relic_id}:{state}:{slot}"
        chance = _number(row.get("chance"))
        rewards.append({
            "id": slug or fallback,
            "name": label or original or "Неизвестная награда",
            "chance": chance if chance is not None and chance <= 100 else None,
            "ducats": _count(row.get("ducats")),
        })
        _add_price(prices, slug, row.get("market"))
    return rewards


def build_snapshot(items=(), contents=(), *, market=None, wanted=(), traces=None, vaulted=None):
    """Adapt core.Item objects/dicts and an iterable of Engine.relic_contents payloads.

    market maps confirmed WFM slugs to RelicPriceCache.snapshot results. Newer
    checked quotes win, with explicit market entries preferred on a tie.
    wanted contains WFM slugs, traces is an explicit balance, and vaulted maps
    canonical relic names (e.g. "Lith A1") to booleans. Missing inputs stay unknown.
    """
    issues = []
    inventory = _inventory(items, issues)
    tables = []
    prices = {}
    for payload in contents:
        if not isinstance(payload, Mapping):
            issues.append("Получена таблица наград без серии и кода реликвии.")
            continue
        tier = TIERS.get(_text(payload.get("tier")).casefold())
        code = _text(payload.get("code")).upper()
        if not tier or not _CODE.fullmatch(code):
            issues.append("Не удалось определить серию и код реликвии в таблице наград.")
            continue
        relic_id = f"{tier} {code}"
        state = payload.get("state")
        if state not in STATES:
            issues.append(f"{relic_id} — не определена степень улучшения для таблицы наград.")
            continue
        rows = payload.get("rewards")
        if not isinstance(rows, list) or not rows:
            issues.append(f"{relic_id} ({state}) — таблица наград недоступна.")
            continue
        status = (vaulted or {}).get(relic_id)
        tables.append({
            "id": relic_id, "state": state,
            "vaulted": status if isinstance(status, bool) else None,
            "rewards": _rewards(rows, relic_id, state, prices),
        })

    for slug, quote in (market or {}).items():
        _add_price(prices, _slug(slug), quote)
    snapshot = {
        "inventory": inventory, "traces": _count(traces), "tables": tables,
        "prices": prices, "wanted": list(dict.fromkeys(value for value in wanted if _slug(value))),
    }
    if issues:
        snapshot["issues"] = list(dict.fromkeys(issues))
    return snapshot
