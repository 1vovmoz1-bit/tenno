import {relicQuoteTtl} from '../../relic-card-quote.mjs';

// An exact market match always has an entry in snapshot.prices, even when
// there are no offers. An offline wish ID alone is not proof of a match.
export function patchRelicPrice(snapshot, event, now = Date.now() / 1000) {
  if (!snapshot || !Number.isSafeInteger(event?.relic_revision) || event.relic_revision !== snapshot.revision) return snapshot;
  const inventory = event.event === 'price';
  const value = event.value;
  const slug = inventory ? event.relic_slug : value?.slug;
  if (typeof slug !== 'string' || !Object.hasOwn(snapshot.prices, slug)) return snapshot;
  const market = inventory ? value : value.market;
  if (inventory ? market?.price_scope !== 'online'
    : event.event !== 'relic_prices' || !['fresh', 'stale'].includes(market?.status)) return snapshot;
  if (market.rank != null || market.charges != null || value.rank != null || value.charges != null
    || (market.scope !== undefined && market.scope !== 'online')
    || (market.sell_per_trade !== undefined && market.sell_per_trade !== 1)) return snapshot;
  const checked = inventory ? market.price_checked : market.checked;
  const sell = market.sell;
  if (!Number.isFinite(checked) || checked <= 0 || checked > now || checked >= 253402300800
    || (sell !== null && (!Number.isFinite(sell) || sell < 0))) return snapshot;

  const previous = snapshot.prices[slug];
  // Match the snapshot adapter: most recent dated sell (including no offer)
  // wins, with the relic market preferred over the inventory cache on a tie.
  if (!previous.future && previous.checked <= now &&
    (checked < previous.checked || (inventory && checked === previous.checked))) return snapshot;
  const ttl = snapshot.price_ttl === undefined ? relicQuoteTtl : snapshot.price_ttl;
  const stale = market.status === 'stale' || now - checked >= ttl;
  if (previous.checked === checked && previous.platinum === sell && previous.stale === stale && !previous.future)
    return snapshot;
  const quote = {source:previous.source, platinum:sell, checked, stale};
  return {...snapshot, prices:{...snapshot.prices, [slug]:quote}};
}

// Preserve events that arrive between taking a snapshot and delivering it.
// The only requests are initial/manual reads and structural invalidations.
export function relicFeed(read, publish, warn) {
  let current = null, pending = null, serial = 0, closed = false;
  async function refresh(checkRevision = false) {
    if (closed) return;
    const id = ++serial;
    const check = checkRevision && current && !pending;
    pending ??= [];
    try {
      const data = await read(check ? {known_revision:current.revision} : {});
      if (id !== serial) return;
      let next = data.unchanged ? current : data;
      for (const event of pending) {
        if (event.relic_revision > next.revision) {
          pending = null;
          return refresh();
        }
        next = patchRelicPrice(next, event);
      }
      pending = null;
      if (current !== next) publish(current = next);
    } catch (error) {
      if (id === serial) {
        pending = null;
        warn(error.message);
      }
    }
  }
  function receive(event) {
    if (closed) return;
    if (event.event === 'relic_tables_changed') {
      if (pending) { pending.push(event); return; }
      if (!current || event.relic_revision > current.revision) return refresh(true);
      return;
    }
    if (event.event === 'inventory_changed' ||
      (event.event === 'public_cache' && ['wfm', 'wfcd'].includes(event.value?.source))) return refresh(true);
    if (event.event !== 'relic_prices' && !(event.event === 'price' && event.relic_slug)) return;
    if (!Number.isSafeInteger(event.relic_revision)) return;
    if (pending) {
      pending.push(event);
      return;
    }
    if (current && event.relic_revision > current.revision) {
      pending = [event];
      return refresh();
    }
    const next = patchRelicPrice(current, event);
    if (current !== next) publish(current = next);
  }
  return {refresh, receive, close() { closed = true; pending = null; serial++; }};
}
