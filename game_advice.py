"""Small, read-only selection hints from the local relic planner snapshot."""
from collections import Counter
import math
import time

from relic_contents import STATE_RU


def _positive(value):
    return type(value) in (float, int) and math.isfinite(value) and value > 0


def _score(data, now):
    # Match the planner's rounding tolerance. Missing probability mass must
    # never turn into a disproportionately valuable roll.
    best = {}
    expiry = now + 15
    ttl = data.get('price_ttl')
    prices = data.get('prices', {})
    context = data.get('context', {})

    def offer(label, score, value):
        if score > best.get(label, (0,))[0]:
            best[label] = score, value

    stacks = {(s['id'], s['state']): s for s in data['inventory']
              if s.get('id') and s.get('state') in STATE_RU
              and type(s.get('quantity')) is int and s['quantity'] > 0}
    counts = Counter((t['id'], t['state']) for t in data['tables'])
    for table in data['tables']:
        key = table['id'], table['state']
        stack = stacks.get(key)
        if not stack or counts[key] != 1:
            continue
        rows = table['rewards']
        if not rows or any(not r.get('id') or not (r.get('chance') == 0 or
                           _positive(r.get('chance')) and r['chance'] <= 100) for r in rows):
            continue
        total = sum(r['chance'] for r in rows)
        if abs(total - 100) > min(.05, len(rows) * .005) + 1e-9:
            continue
        title = stack.get('name_ru') or key[0]
        grade = 'Не улучшается' if key[1] == 'Unrefinable' else STATE_RU[key[1]]
        relic = f"{title} · {grade} ×{stack['quantity']}"
        platinum = ducats = 0
        for reward in rows:
            chance = reward['chance']
            if not chance:
                continue
            slug = reward['id']
            quote = prices.get(slug, {})
            checked, price = quote.get('checked'), quote.get('platinum')
            if (platinum is not None and _positive(ttl) and _positive(checked)
                    and 0 <= now - checked < ttl and quote.get('stale') is False
                    and not quote.get('future') and quote.get('source') and _positive(price)):
                platinum += chance / total * price
                expiry = min(expiry, checked + ttl)
            else:
                platinum = None
            value = reward.get('ducats')
            if ducats is not None and type(value) is int and value >= 0:
                ducats += chance / total * value
            else:
                ducats = None

            part = context.get(slug, {})
            owned, need = part.get('owned'), part.get('need')
            if not (type(owned) is int and type(need) is int and 0 <= owned < need and reward.get('name')):
                continue
            detail = f"{relic} · {reward['name']} {chance:g}%"
            offer('Не хватает в наборе', chance, detail)
            if part.get('equipment') and part.get('built') is False and part.get('mastery') == 'unmastered':
                offer('Мастерство', chance, detail)

        if platinum is not None:
            offer('Платина', platinum, f'{relic} · ≈{platinum:.1f} пл.')
        if ducats is not None:
            offer('Дукаты', ducats, f'{relic} · ≈{ducats:.1f} дук.')

    labels = ('Платина', 'Дукаты', 'Мастерство', 'Не хватает в наборе')
    return [(label, best[label][1]) for label in labels if label in best], expiry


def recommend(engine):
    """Rank owned refinements only. Never fetch tables, trade or schedule prices."""
    now = time.time()
    with engine.lock:
        snapshot = engine.snapshot
        if (not snapshot or not snapshot.verified_for_trading
                or engine._restored_inventory or engine._sales_dirty):
            return []
        revision = engine._relic_revision
        cache = getattr(engine, '_game_advice_cache', None)
        if cache and cache[0] == revision and cache[1] <= now < cache[2]:
            return [dict(label=k, value=v) for k, v in cache[3]]

    data = engine.relic_snapshot({'advice': True})
    rows, expiry = _score(data, time.time())
    with engine.lock:
        if (engine.snapshot is not snapshot or not snapshot.verified_for_trading
                or engine._restored_inventory or engine._sales_dirty
                or engine._relic_revision != revision or data.get('revision') != revision
                or time.time() >= expiry):
            return []
        engine._game_advice_cache = revision, now, expiry, rows
    return [dict(label=k, value=v) for k, v in rows]
