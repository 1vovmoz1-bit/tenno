import {quoteIsFresh} from './market-terminal.mjs';

export const windows = [['48h', '48 часов'], ['7d', '7 дней'], ['90d', '90 дней']];
export const sides = {ask: 'Продавцы ≤', bid: 'Покупатели ≥'};

const fields = ['rank', 'charges', 'amber_stars', 'cyan_stars', 'subtype'];

export function watchKey(itemId, variant) {
  return JSON.stringify([itemId, ...fields.map(k => variant[k] ?? null)]);
}

export function readWatches(storage, key) {
  const list = JSON.parse(storage.getItem(key) || '[]');
  if (!Array.isArray(list)) return [];
  return list.filter(w => w && typeof w.item_id === 'string' && typeof w.name === 'string' &&
    w.variant && Object.keys(w.variant).every(k => fields.includes(k)) && w.key === watchKey(w.item_id, w.variant) && Object.hasOwn(sides, w.side) &&
    Number.isFinite(w.threshold) && w.threshold > 0 && Number.isFinite(w.after) && typeof w.hit === 'boolean');
}

// A cached observation from before activation cannot trigger a new rule.
// Missing/expired observations never clear the latch. Only a newer valid price can rearm it.
export function observe(watch, snapshot, now = Date.now()) {
  const live = snapshot?.live;
  if (!watch || !snapshot?.complete || snapshot.item?.stale !== false ||
      watch.key !== watchKey(snapshot.item.item_id, snapshot.variant) ||
      !quoteIsFresh(live, now) || live.checked * 1000 > now || live.checked * 1000 <= watch.after) return null;
  const price = live[watch.side];
  if (!Number.isFinite(price) || price <= 0) return null;
  const hit = watch.side === 'ask' ? price <= watch.threshold : price >= watch.threshold;
  return {watch:{...watch, hit, after:live.checked * 1000}, notify:hit && !watch.hit, price};
}

// Lay out the complete UTC axis, leaving missing buckets empty.
export function chart(series, asOf) {
  if (!series) return [];
  const step = series.expected === 48 ? 3600 : 86400;
  const start = Math.floor(asOf / step) - series.expected + 1;
  const bySlot = new Map(series.points.map(p => [Math.floor(p.at / step), p]));
  const prices = series.points.map(p => p.median);
  const min = Math.min(...prices), span = Math.max(...prices) - min;
  return Array.from({length:series.expected}, (_, i) => {
    const point = bySlot.get(start + i);
    return {at:(start + i) * step, point, x:(i + .5) * 700 / series.expected,
      y:point ? (span ? 72 - (point.median - min) * 60 / span : 42) : null};
  });
}
