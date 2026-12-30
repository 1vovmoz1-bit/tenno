"""Read-only relic tables for the offline planner and the public guide."""
from __future__ import annotations

import json

import relic_contents
from core import CACHE_DIR, Item, read_catalog_cache
from item_names import localized_names
from relic_prices import PRICE_TTL
from relic_scanner import catalog_index, item_labels, normalize_name

from . import _inventory, _slug, build_snapshot


def _cache_paths():
    try:
        return {path.stem: path for path in relic_contents.CACHE_DIR.glob("*.json")}
    except OSError:
        return {}


def guide_relic_rows(catalog):
    """List base relics without reading individual drop files or consulting stock."""
    names = {("Requiem", code) for code in ("I", "II", "III", "IV", "Eterna")}
    for stem in _cache_paths():
        tier, _, code = stem.partition("_")
        if relic_contents.valid_code(tier, code):
            names.add((tier, code))
    for entry in catalog:
        if not isinstance(entry, dict):
            continue
        slug = _slug(entry.get("slug")) or ""
        for label in (slug.replace("_", " "), *item_labels(entry)):
            tier, _, code = label.strip().casefold().removesuffix(" relic").partition(" ")
            tier, code = tier.title(), code.upper()
            if relic_contents.valid_code(tier, code):
                names.add((tier, code))
                break
    for tier, code in sorted(names):
        name = f"{tier} {code}"
        ru = relic_contents.relic_name_ru(tier, code)
        yield {"category": "Relics", "name": name, "name_ru": ru, "ref": f"guide:relic:{tier}_{code}",
               "search_alias": f"Реликвия {ru} {name} Relic"}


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
            paths = _cache_paths()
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
        revision = getattr(engine, "_relic_revision", 0)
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
    for table in tables:
        missing[table["name_en"]].remove(table["state"])
    result = _priced_snapshot(engine, tables, catalog, by_slug, traces)
    result.update(revision=revision, inventory=inventory, keys=keys, missing={k: v for k, v in missing.items() if v})
    if issues:
        result["issues"] = list(dict.fromkeys([*issues, *result.get("issues", [])]))
    return result


def _priced_snapshot(engine, tables, catalog, by_slug, traces=None):
    """Resolve each reward once using exact matches and existing public quotes."""
    prices = getattr(engine, "relic_prices", None)
    price_cache = getattr(engine, "price_cache", None)
    market, rewards = {}, {}
    index = None
    for table in tables:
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

    return build_snapshot(contents=tables, traces=traces, market=market,
                          price_ttl=getattr(prices, "ttl", PRICE_TTL))


def guide_relic_tables(engine, name, *, local_only):
    """One exact relic, no ownership, inventory IDs, or market refreshes."""
    tier, _, code = name.partition(" ") if isinstance(name, str) else ("", "", "")
    if not relic_contents.valid_code(tier, code):
        raise ValueError("Некорректное название реликвии")
    if tier != "Requiem" and not local_only:
        # A single WFCD request populates the shared cache for all refinements.
        relic_contents.get_relic_contents(name, directory=relic_contents.CACHE_DIR,
                                          on_change=getattr(engine, "_relic_tables_changed", None))
    tables = list(_cached_tables({name: {"name_en": name}}))
    with engine.lock:
        catalog = engine.catalog
        by_slug = getattr(engine, "market_by_slug", None)
    if not catalog:
        catalog = read_catalog_cache(CACHE_DIR)[0] or []
        by_slug = None
    data = _priced_snapshot(engine, tables, catalog, by_slug)
    result = []
    for table in data["tables"]:
        rewards = []
        for row in table["rewards"]:
            quote = data["prices"].get(row["id"], {})
            amount = quote.get("platinum")
            fresh = quote.get("stale") is False and amount is not None and amount > 0
            rewards.append({"name_ru": row["name_ru"], "name_en": row["name_en"], "chance": row["chance"],
                            "price": amount if fresh else None,
                            "expires": quote["checked"] + data["price_ttl"] if fresh else None})
        result.append({"state": table["state"], "rewards": rewards})
    return {"tables": result}
