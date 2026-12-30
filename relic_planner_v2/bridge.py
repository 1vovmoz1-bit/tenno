"""Read-only, offline adapter from Engine to the relic planner."""
from __future__ import annotations

import json

import relic_contents
from core import Item
from item_names import localized_names
from relic_prices import PRICE_TTL
from relic_scanner import catalog_index, normalize_name

from . import _inventory, _slug, build_snapshot


def _cached_tables(labels):
    """Use bundled Requiem tables and read each ordinary relic's cache file once."""
    paths = None
    for name, titles in labels.items():
        tier, code = name.split()
        if tier == "Requiem":
            for state in relic_contents.available_states(tier, code):
                yield relic_contents.requiem_contents(code, state)
            continue
        if paths is None:
            try:
                paths = {path.stem: path for path in relic_contents.CACHE_DIR.glob("*.json")}
            except OSError:
                paths = {}
        path = paths.get(f"{tier}_{code}")
        if path is None or not relic_contents.valid_code(tier, code):
            continue
        try:
            with path.open("rb") as stream:
                raw = stream.read(1_000_001)
            if len(raw) > 1_000_000:
                continue
            data = json.loads(raw)
        except (OSError, ValueError, RecursionError):
            continue
        if not isinstance(data, dict) or any(
            str(data.get(field, expected)).casefold() != expected.casefold()
            for field, expected in (("tier", tier), ("relicName", code))
        ):
            continue
        for state in relic_contents.STATES:
            rows = relic_contents.parse_response(data, state=state)["rewards"]
            if rows:
                yield {"tier": tier, "code": code, "state": state, **titles, "rewards": rows}


def _exact_reward(index, label):
    # Drop labels are structured data, so never guess using OCR similarity.
    normalized = normalize_name(label)
    matches = index.short_requiem.get(normalized, {})
    if not matches:
        positions = index.exact.get(normalized) or index.unordered.get(" ".join(sorted(normalized.split())), ())
        matches = {index.labels[pos][1]["slug"]: index.labels[pos][1] for pos in positions}
    if len(matches) == 1:
        row = next(iter(matches.values()))
        if _slug(row["slug"]):
            return row
    return None


def _inventory_quote(cache, entry):
    # Only the verified, unranked, uncharged, per-unit online market is comparable.
    if cache is None or not entry.get("id"):
        return None
    item = Item("", "", "", 0, slug=entry["slug"], market_id=entry["id"])
    row = cache.get(item)
    if not row or row.get("scope", "online") != "online":
        return None
    batch = row.get("sell_per_trade", 1)
    if type(batch) is not int or batch != 1:
        return None
    return {"sell": row.get("sell"), "checked": row.get("timestamp")}


def relic_snapshot(engine):
    """One consistent inventory read. No remote lookups or scheduled refreshes."""
    issues, keys = [], {}
    with engine.lock:
        inventory = _inventory(engine.items, issues, keys=keys)
        traces = getattr(engine.snapshot, "void_traces", None)
        catalog = engine.catalog
        by_slug = getattr(engine, "market_by_slug", None)

    labels = {}
    for stack in inventory:
        name = stack["id"]
        tier, code = name.split()
        labels[name] = {"name_ru": relic_contents.relic_name_ru(tier, code), "name_en": name}
        stack.update(labels[name])

    missing = {name: list(relic_contents.available_states(*name.split())) for name in labels}
    tables = list(_cached_tables(labels)) if labels else []
    prices = getattr(engine, "relic_prices", None)
    price_cache = getattr(engine, "price_cache", None)
    market, rewards = {}, {}
    index = None
    for table in tables:
        missing[table["name_en"]].remove(table["state"])
        if not catalog:
            continue
        requiem = table["tier"] == "Requiem"
        if requiem and by_slug is None:
            by_slug = {e.get("slug"): e for e in catalog if isinstance(e, dict)}
        if not requiem and index is None:
            index = catalog_index(catalog)
        for row in table["rewards"]:
            label = row["name"]
            key = (requiem, label)
            if key not in rewards:
                entry = (relic_contents.requiem_market_entry(row, by_slug) if requiem
                         else _exact_reward(index, label))
                rewards[key] = {}
                if entry:
                    slug = entry["slug"]
                    rewards[key] = {**localized_names(row, entry), "slug": slug, "ducats": entry.get("ducats")}
                    if slug not in market:
                        market[slug] = prices.snapshot(slug) if prices is not None else {}
                        row["market"] = _inventory_quote(price_cache, entry)
            row.update(rewards[key])

    result = build_snapshot(contents=tables, traces=traces, market=market,
                            price_ttl=getattr(prices, "ttl", PRICE_TTL))
    result.update(inventory=inventory, keys=keys, missing={k: v for k, v in missing.items() if v})
    if issues:
        result["issues"] = list(dict.fromkeys([*issues, *result.get("issues", [])]))
    return result
