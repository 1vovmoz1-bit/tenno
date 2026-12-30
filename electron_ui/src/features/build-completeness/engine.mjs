import { modCapacityDrain, modFrameRarity } from '../../mod-card-theme.mjs';

const regular = new Set(['madurai', 'vazarin', 'naramon', 'zenurik', 'unairu', 'penjaga']);
const polarities = new Set([...regular, 'umbra', 'universal', 'none']);
const rarityFactor = { common: 1, uncommon: 2, rare: 3, legendary: 4 };
const count = n => Number.isSafeInteger(n) && n >= 0;
const validRank = (rank, item) => count(rank) && rank <= 15 &&
  (item.max_rank == null || (count(item.max_rank) && rank <= item.max_rank));
const sum = (rows, key) => rows.every(row => count(row[key]))
  ? rows.reduce((total, row) => total + row[key], 0) : null;

export function fusion(item, from, to) {
  if (!validRank(to,item)) return { endo: null, credits: null };
  if (to === 0 || from === to) return { endo: 0, credits: 0 };
  const factor = rarityFactor[modFrameRarity(item)];
  if (from == null || !factor || to > 10 || item.max_rank == null) {
    return { endo: null, credits: null };
  }
  // Each successive rank doubles the first step of 10 Endo and 483 credits.
  const steps = factor * (2 ** to - 2 ** from);
  return { endo: steps * 10, credits: steps * 483 };
}

export function quote(item, target, now, ttl) {
  let best = null, stale = false;
  for (const price of item.prices ?? []) {
    if (target === null ? price.rank !== null : !count(price.rank) || price.rank > target) continue;
    if (!count(price.platinum) || !price.platinum) continue;
    if (price.stale || !Number.isFinite(now) || !Number.isFinite(price.at) || price.at <= 0 ||
        price.at > now || !Number.isFinite(ttl) || ttl <= 0 || now - price.at >= ttl) {
      stale = true;
      continue;
    }
    // Prefer a ready mod, otherwise quote the nearest upgradable rank.
    if (!best || price.rank > best.rank || (price.rank === best.rank && price.at > best.at)) best = price;
  }
  return { platinum: best?.platinum ?? null, purchaseRank: best?.rank ?? null, stale: !best && stale };
}

function inventory(item) {
  if (!Array.isArray(item.stacks)) return null;
  const ranks = new Map();
  for (const { rank, quantity } of item.stacks) {
    if (!count(quantity)) return null;
    const key = item.kind === 'mod' && validRank(rank, item) ? rank : null;
    ranks.set(key, (ranks.get(key) ?? 0) + quantity);
  }
  return ranks;
}

function take(ranks, target) {
  // Process targets in ascending order so an upgrade cannot consume a later exact match.
  for (let rank = target; rank !== null && rank >= 0; rank--) {
    if (ranks.get(rank)) {
      ranks.set(rank, ranks.get(rank) - 1);
      return rank;
    }
  }
  if (ranks.get(null)) {
    ranks.set(null, ranks.get(null) - 1);
    return null;
  }
  return undefined;
}

export function specialBase(item, rank) {
  return ['aura','stance'].includes(item?.socket) && Number.isInteger(item.base_drain) &&
    item.base_drain < 0 && validRank(rank,item) ? rank - item.base_drain : null;
}

export function capacity(group, slots, catalog) {
  let bonus = 0;
  const savings = [];
  if (!group.slots.some(slot => slot.id)) return { drain: null, forma: null };
  group.slots.forEach(({ id, rank, polarity }, index) => {
    if (!id) return;
    const item = catalog.get(id);
    if (item?.kind !== 'mod' || !polarities.has(polarity)) return;
    const anyAura = item.socket === 'aura' && item.polarity === 'aura';
    if (!anyAura && !polarities.has(item.polarity)) return;
    const matches = anyAura || item.polarity === polarity || (polarity === 'universal' && regular.has(item.polarity));
    const extra = specialBase(item,rank);
    if (extra !== null) {
      const gain = matches ? 2*extra : polarity === 'none' ? extra : Math.round(extra*0.8);
      slots[index].drain = -gain;
      bonus += gain;
      if (!matches) savings.push(2*extra-gain);
      return;
    }
    const base = item.base_drain === 0 && item.fits && validRank(rank,item) ? rank :
      modCapacityDrain({ ...item, rank, fusion_limit: item.max_rank });
    if (base === null) return;
    const neutral = polarity === 'none' || item.polarity === 'none';
    const drain = neutral ? base : matches ? Math.ceil(base / 2) : Math.round(base * 1.25);
    slots[index].drain = drain;
    // Standard Forma can clear a mismatch, but cannot create an Umbra polarity.
    const minimum = regular.has(item.polarity) ? Math.ceil(base / 2) : base;
    if (drain > minimum) savings.push(drain - minimum);
  });
  // A known polarity still establishes the individual cost before capacity is configured.
  if (!count(group.capacity)) return {drain:null,forma:null,bonus};
  const drain = sum(slots.map(row=>({drain:row.drain < 0 ? 0 : row.drain})), 'drain');
  if (drain === null) return { drain, forma: null };
  let excess = drain - group.capacity - bonus, forma = 0;
  // With fixed ordinary slots each Forma affects one independent drain.
  savings.sort((a, b) => b - a);
  while (excess > 0 && forma < savings.length) excess -= savings[forma++];
  return { drain, bonus, forma: excess > 0 ? null : forma };
}

/** Read-only snapshot. All quote timestamps and the injected clock are Unix seconds. */
export function evaluate(build, snapshot, now = Date.now() / 1000) {
  const catalog = new Map((snapshot.items ?? []).map(item => [item.id, item]));
  const ttl = snapshot.price_ttl === undefined ? 1800 : snapshot.price_ttl;
  const stock = new Map(), missing = new Map(), needs = new Map();
  const requests = [];
  function request(id, rank) {
    const row = { status: id ? 'unknown' : 'empty', stale: false, platinum: id ? null : 0 };
    if (rank !== null) Object.assign(row, {
      ownedRank: null, purchaseRank: null, endo: id ? null : 0, credits: id ? null : 0, drain: id ? null : 0
    });
    const item = catalog.get(id);
    if (id && (rank === null ? item?.kind === 'equipment' : item?.kind === 'mod' && validRank(rank, item))) {
      requests.push({ item, rank, row });
    }
    return row;
  }

  const equipment = build.equipment.map(group => {
    const row = request(group.id, null);
    row.slots = group.slots.map(slot => request(slot.id, slot.rank));
    return Object.assign(row, capacity(group, row.slots, catalog));
  });

  requests.sort((a, b) => a.rank - b.rank);
  for (const { item, rank, row } of requests) {
    const { id } = item;
    if (!stock.has(id)) stock.set(id, inventory(item));
    const ranks = stock.get(id);
    if (!ranks) continue;
    const owned = take(ranks, rank);
    if (owned === null && rank !== null) continue; // a real copy with an unknown rank
    if (owned === undefined) {
      // Partial inventory proves the observed copies, not the absence of another.
      if (item.stacks_complete === false) continue;
      missing.set(id, (missing.get(id) ?? 0) + 1);
      row.status = 'missing';
      const price = quote(item, rank, now, ttl);
      row.platinum = price.platinum;
      row.stale = price.stale;
      if (rank !== null) {
        row.purchaseRank = price.purchaseRank;
        Object.assign(row, fusion(item, price.purchaseRank, rank));
      }
    } else {
      needs.set(id, (needs.get(id) ?? 0) + 1);
      row.status = owned === rank ? 'ready' : 'upgrade';
      row.platinum = 0;
      if (rank !== null) {
        row.ownedRank = owned;
        Object.assign(row, fusion(item, owned, rank));
      }
    }
  }
  const slots = equipment.flatMap(row => row.slots);
  return {
    equipment, platinum: sum([...equipment, ...slots], 'platinum'),
    endo: sum(slots, 'endo'), credits: sum(slots, 'credits'),
    missing: Array.from(missing, ([id, quantity]) => ({ id, quantity })),
    needs: Object.fromEntries(needs)
  };
}
