import { planCrafts } from '../collection-crafting/planner.mjs';
import { categoryName } from '../collection-crafting/labels.mjs';

const fold = text => String(text ?? '').toLocaleLowerCase('ru').replaceAll('ё', 'е').trim();
const clock = () => Date.now() / 1000;
const unique = values => [...new Set(values)];

// FarmRoutes already schedules local expiry. The next feed only needs a new
// projection when a cycle or fissure used by the planner actually changes.
export function farmWorldKey(world, now = clock()) {
  const active = event => Number.isFinite(event?.expiry) && event.expiry > now && !event.expired;
  const cycles = (world?.cycles ?? []).filter(e => active(e) && (e.kind ?? 'cycle') === 'cycle' &&
    ['cetus', 'vallis', 'cambion'].includes(e.key))
    .map(e => JSON.stringify([e.key, e.state, e.expiry])).sort();
  const fissures = (world?.fissures ?? []).filter(e => active(e) && (e.kind ?? 'fissure') === 'fissure')
    .map(e => JSON.stringify([e.identity, e.tier, e.node, e.mission, e.is_hard, e.expiry])).sort();
  return JSON.stringify([cycles, fissures]);
}

export function searchItems(items, query) {
  const tokens = fold(query).split(/\s+/);
  if (!tokens[0]) return items;
  return items.filter(item => {
    const text = fold([item.name_ru, item.name_en, item.name, ...item.aliases,
      categoryName(item.category), ...item.sources.map(s => s.location)].join(' '));
    return tokens.every(token => text.includes(token));
  });
}

function activeSource(source, now) {
  if (source.expires != null && !(source.expires > now)) return null;
  if (!source.phase) return source;
  const state = source.cycle?.expires > now ? source.cycle.state : null;
  const status = state ? 'Сейчас — ' + state.toLowerCase() : 'Текущая фаза неизвестна';
  return { ...source, available: state ? state === source.phase : null,
    conditions: [...source.conditions, status] };
}

export function goalFor(item, quantity, now = clock()) {
  const owned = Number.isSafeInteger(item.owned) && item.owned >= 0 ? item.owned : null;
  const missing = owned == null ? null : Math.max(0, quantity - owned);
  const sources = item.sources.map(s => activeSource(s, now)).filter(Boolean);
  let price = item.price;
  if (price && price.expires <= now) price = { ...price, stale: true };
  const total = price?.unit * missing;
  const cost = missing != null && price && price.stale === false && price.unit > 0 &&
    Number.isFinite(total) && total <= Number.MAX_SAFE_INTEGER ? total : null;
  return { ...item, sources, owned, quantity, missing, price, cost };
}

function route(id, entries) {
  const { location, kind } = entries[0].source;
  const modes = unique(entries.map(e => e.source.mode));
  const conditions = unique(entries.flatMap(e => e.source.conditions))
    .filter(text => text !== 'В любое время' || !entries.some(e => e.source.phase));
  if (entries.length > 1 && entries[0].source.mission.startsWith('node:')) {
    conditions.push('Награды возможны за несколько ротаций');
  }
  return { id, kind, location, mode: modes.join(' · '), conditions, entries };
}

function routesFor(goals) {
  const singles = [], shared = new Map();
  for (const goal of goals) {
    if (goal.missing === 0) continue;
    goal.sources.forEach((source, i) => {
      if (source.hint || source.chance === 0 || source.available === false ||
          (source.kind === 'relic' && (!source.expires || source.available === null))) return;
      const entry = { goal, source };
      if (source.kind === 'relic' || !source.mission) {
        singles.push(route(JSON.stringify([goal.id, i]), [entry]));
      } else {
        if (!shared.has(source.mission)) shared.set(source.mission, []);
        shared.get(source.mission).push(entry);
      }
    });
  }

  const routes = [];
  for (const [mission, entries] of shared) {
    // All-day gathering fits either itinerary. Never join contradictory phases
    // through an unrestricted goal, even when the current cycle is unknown.
    const phases = unique(entries.map(e => e.source.phase).filter(Boolean));
    for (const phase of phases.length ? phases : ['']) {
      const stops = entries.filter(e => !e.source.phase || e.source.phase === phase);
      routes.push(route(JSON.stringify([mission, phase]), stops));
    }
  }
  const coverage = r => new Set(r.entries.map(e => e.goal.id)).size;
  return routes.sort((a, b) => coverage(b) - coverage(a)).concat(singles);
}

export function planFarm(data, targets, now = clock()) {
  const wanted = new Map();
  for (const { id, quantity } of targets) {
    if (Number.isInteger(quantity) && quantity > 0 && quantity <= 999999999) {
      wanted.set(id, quantity); // Goals represent absolute totals, not deltas.
    }
  }
  const items = new Map(data.items.map(item => [item.id, item]));
  const goals = [];
  for (const [id, quantity] of wanted) {
    // Keep saved goals removable even if a partial cache lost their identity.
    const item = items.get(id) ?? { id, name: 'Предмет отсутствует в каталоге',
      category: 'Other', sources: [], aliases: [], price: null };
    goals.push(goalFor(item, quantity, now));
  }
  // Only expand unmet craft goals with no direct drop. Protect explicit goals
  // before spending ingredient stock across recipes in one shared craft plan.
  const craft = goals.filter(g => g.recipe && !g.sources.length && g.missing > 0);
  const stops = new Map(goals.map(g => [g.id, g]));
  const ingredients = [];
  if (craft.length) {
    const stock = data.items.map(item => ({ ...item, quantity: item.owned == null ? null :
      Math.max(0, item.owned - (wanted.get(item.id) ?? 0)) }));
    const result = planCrafts(stock, craft.map(g => ({ id: g.id, quantity: g.missing })));
    for (const leaf of result.missing) {
      const item = items.get(leaf.id);
      if (!item || craft.some(g => g.id === leaf.id)) continue;
      const required = leaf.required + (wanted.get(leaf.id) ?? 0);
      if (!Number.isSafeInteger(required)) continue;
      const ingredient = goalFor(item, required, now);
      ingredients.push(ingredient);
      stops.set(leaf.id, ingredient);
    }
  }
  return { goals, ingredients, routes: routesFor([...stops.values()]) };
}
