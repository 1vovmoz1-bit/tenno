"""Translate in-memory Tenno Trade records into the relic planner's JSON snapshot."""

import math
import re
import time
from collections.abc import Mapping

from relic_contents import STATE_RU, TIERS, available_states, identity, relic_name_ru, valid_code
from relic_prices import PRICE_TTL


_SLUG = re.compile(r"[a-z0-9][a-z0-9_-]{0,125}")
_TIER_EN = {"лит": "Lith", "мезо": "Meso", "нео": "Neo", "акси": "Axi"}
_LOCAL_RELIC = re.compile(r"\b(лит|мезо|нео|акси)\s+([A-ZАВЕКМНОРСТУХ])(\d{1,4})\b", re.I)
_CODE_LATIN = str.maketrans("АВЕКМНОРСТУХ", "ABEKMHOPCTYX")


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


def _unique_names(values):
    return list(dict.fromkeys(filter(None, map(_text, values))))


def _names(item):
    label = _text(_field(item, "name"))
    russian = _text(_field(item, "name_ru"))
    english = _text(_field(item, "name_en"))
    game = _text(_field(item, "game_name"))
    aliases = []
    for field in ("aliases", "search_alias", "search_aliases"):
        value = _field(item, field)
        aliases.extend(value if isinstance(value, (list, tuple)) else [value])
    for name in (label, game):
        if re.search("[А-Яа-яЁё]", name):
            russian = russian or name
        else:
            english = english or name
    return {"name_ru": russian, "name_en": english,
            "aliases": _unique_names([*aliases, label, game])}


def _relic_identity(name, ref):
    name = _LOCAL_RELIC.sub(lambda m: f"{_TIER_EN[m[1].casefold()]} {m[2].upper().translate(_CODE_LATIN)}{m[3]}", name)
    return identity(name, ref)


def _inventory(items, issues, *, keys=None):
    stacks = {}
    for item in items:
        ref = _text(_field(item, "game_ref"))
        if "/game/projections/" not in ref.casefold() and _field(item, "category") != "relics":
            continue
        names = _names(item)
        candidates = (_text(_field(item, "game_name")), names["name_en"], names["name_ru"], _text(_field(item, "name")))
        relic = None
        for label in candidates:
            alternate = _relic_identity(label, ref)
            if alternate and (relic is None or (relic["tier"], relic["code"]) == (alternate["tier"], alternate["code"])):
                relic = alternate
                if relic["state"]:
                    break
        if relic is None:
            issues.append("Не удалось определить серию и код одной из реликвий инвентаря.")
            continue
        key = (f"{relic['tier']} {relic['code']}", relic["state"])
        quantity = _count(_field(item, "quantity"))
        if quantity is None:
            label = relic_name_ru(relic["tier"], relic["code"])
            issues.append(f"{label} — в инвентаре не указано корректное количество.")
        elif quantity:
            if keys is not None and _text(_field(item, "key")):
                if key[0] not in keys or key[1]:
                    keys[key[0]] = _field(item, "key")
            if key not in stacks:
                stacks[key] = {"id": key[0], "state": key[1], "quantity": 0, **names}
            stack = stacks[key]
            stack["quantity"] += quantity
            stack["aliases"] = _unique_names([*stack["aliases"], *names["aliases"], names["name_ru"], names["name_en"]])
            for field in ("name_ru", "name_en"):
                stack[field] = stack[field] or names[field]
    return list(stacks.values())


def _add_price(prices, slug, market, now, ttl):
    if not slug or not isinstance(market, Mapping):
        return
    checked = _number(market.get("checked"))
    if not checked or checked >= 253402300800:  # Unix seconds, through year 9999
        checked = None
    future = checked is not None and checked > now
    previous = prices.get(slug)
    # A bad clock must not displace a dated offer or a confirmed lack of offers.
    if previous and previous["checked"] is not None and not previous.get("future") and (
        checked is None or future or checked < previous["checked"]
    ):
        return
    price = {"platinum": _number(market.get("sell")), "source": "Warframe.market · продажа", "checked": checked}
    if future:
        price["future"] = True
    elif checked is not None and ttl:
        price["stale"] = market.get("status") == "stale" or now - checked >= ttl
    prices[slug] = price


def _rewards(rows, relic_id, state, prices, now, ttl):
    rewards = []
    for slot, raw in enumerate(rows, start=1):
        row = raw if isinstance(raw, Mapping) else {}
        slug = _slug(row.get("slug"))
        names = _names(row)
        original = names["name_en"] or names["name_ru"]
        fallback = f"drop:{original.casefold()}" if original else f"slot:{relic_id}:{state}:{slot}"
        if relic_id.startswith("Requiem "):
            # An exact WFCD item can be wished for offline even when it has no market.
            ref = _text(row.get("game_ref"))
            fallback = _slug(row.get("market_slug")) or (ref if ref.startswith("/Lotus/") else fallback)
        chance = _number(row.get("chance"))
        rewards.append({
            "id": slug or fallback,
            "name": names["name_ru"] or original or "Неизвестная награда", **names,
            "chance": chance if chance is not None and chance <= 100 else None,
            "ducats": _count(row.get("ducats")),
        })
        _add_price(prices, slug, row.get("market"), now, ttl)
    return rewards


def build_snapshot(items=(), contents=(), *, market=None, wanted=(), traces=None, vaulted=None,
                   now=None, price_ttl=PRICE_TTL):
    """Adapt core.Item objects/dicts and an iterable of Engine.relic_contents payloads.

    market maps confirmed WFM slugs to RelicPriceCache.snapshot results. Newer
    valid checked quotes win, with explicit market entries preferred on a tie.
    now and checked are Unix seconds. Pass the cache's price_ttl in seconds if overridden.
    wanted contains WFM slugs or exact local reward IDs, traces is an explicit balance, and vaulted maps
    canonical relic names (e.g. "Lith A1") to booleans. Missing inputs stay unknown.
    """
    now = time.time() if now is None else now
    ttl = _number(price_ttl) or None
    issues = []
    inventory = _inventory(items, issues)
    tables = []
    prices = {}
    for payload in contents:
        if not isinstance(payload, Mapping):
            issues.append("Получена таблица наград без серии и кода реликвии.")
            continue
        tier = TIERS.get(_text(payload.get("tier")).casefold())
        raw_code = _text(payload.get("code"))
        code = "Eterna" if raw_code.casefold() == "eterna" else raw_code.upper()
        if not tier or not valid_code(tier, code):
            issues.append("Не удалось определить серию и код реликвии в таблице наград.")
            continue
        relic_id = f"{tier} {code}"
        local_id = relic_name_ru(tier, code)
        state = payload.get("state")
        if state not in available_states(tier, code):
            issues.append(f"{local_id} — не определена степень улучшения для таблицы наград.")
            continue
        rows = payload.get("rewards")
        if not isinstance(rows, list) or not rows:
            issues.append(f"{local_id} ({STATE_RU[state]}) — таблица наград недоступна.")
            continue
        status = (vaulted or {}).get(relic_id)
        if tier == "Requiem" and status is None:
            status = code != "Eterna"
        tables.append({
            "id": relic_id, "state": state, **_names(payload),
            "vaulted": status if isinstance(status, bool) else None,
            "rewards": _rewards(rows, relic_id, state, prices, now, ttl),
        })

    for slug, quote in (market or {}).items():
        _add_price(prices, _slug(slug), quote, now, ttl)
    local_ids = {row["id"] for table in tables if table["id"].startswith("Requiem ")
                 for row in table["rewards"] if row["id"].startswith("/Lotus/")}
    wishes = dict.fromkeys(value for value in wanted if isinstance(value, str) and (_slug(value) or value in local_ids))
    snapshot = {
        "inventory": inventory, "traces": _count(traces), "tables": tables,
        "prices": prices, "wanted": list(wishes),
    }
    if prices:
        snapshot["price_ttl"] = ttl
    if issues:
        snapshot["issues"] = list(dict.fromkeys(issues))
    return snapshot
