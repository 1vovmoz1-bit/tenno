// Only snapshot data enters this module. Chance is a percentage on input and
// "wanted" is a probability on output. An option spends one of the owner's relics.
import { relicQuoteTtl } from '../../relic-card-quote.mjs';
export const grades = Object.freeze({
  Intact: 'Нетронутая', Exceptional: 'Исключительная',
  Flawless: 'Безупречная', Radiant: 'Сияющая',
});
const tracesAt = { Intact: 0, Exceptional: 25, Flawless: 50, Radiant: 100 };
const states = Object.keys(grades);
const eterna = 'Requiem Eterna';
const fixedState = ['Unrefinable'];
const statesFor = id => id === eterna ? fixedState : states;
export const legacyRequiem = id => /^Requiem (I{1,3}|IV)$/.test(id);
export const gradeLabel = state => state === 'Unrefinable' ? 'Не улучшается' : grades[state];
const list = value => Array.isArray(value) ? value : [];
const text = value => typeof value === 'string' && value.trim().length > 0;
const count = value => Number.isSafeInteger(value) && value >= 0;
const valid = row => text(row?.id) && statesFor(row.id).includes(row.state);
const key = (id, state) => JSON.stringify([id, state]);
const tiers = { lith: 'Лит', meso: 'Мезо', neo: 'Нео', axi: 'Акси', requiem: 'Реквием' };
const codeLetters = { а:'a', в:'b', е:'e', к:'k', м:'m', н:'h', о:'o', р:'p', с:'c', т:'t', у:'y', х:'x' };
const fold = value => value.toLowerCase().replaceAll('ё', 'е')
  .replace(/[авекмнорстух](?=\d{1,4}\b)/g, letter => codeLetters[letter]).trim();
const readable = value => text(value) && !/[_/\\]|^(?:drop|slot):|^[0-9a-f]{24,64}$/i.test(value);
const aliasList = row => [row?.aliases, row?.search_aliases, row?.search_alias].flat().filter(text);

function names(row) {
  const title = value => readable(value) && (value !== row.id || valid(row));
  const legacy = title(row?.name) ? row.name : '';
  const russian = /[а-яё]/i.test(legacy);
  const name_ru = title(row?.name_ru) ? row.name_ru : (russian ? legacy : '');
  const name_en = title(row?.name_en) ? row.name_en : (russian ? '' : legacy);
  return { name_ru, name_en, aliases: [...new Set([...aliasList(row), legacy].filter(text))] };
}

export function relicName(row) {
  if (readable(row?.name_ru) && fold(row.name_ru) !== 'реликвия') return row.name_ru;
  if (row?.id === eterna) return 'Реквием Этерна';
  if (legacyRequiem(row?.id)) return row.id.replace('Requiem', 'Реквием');
  const match = /^(Lith|Meso|Neo|Axi|Requiem) ([A-Z]\d{1,4})$/i.exec(row?.id);
  if (match) return `${tiers[match[1].toLowerCase()]} ${match[2].toUpperCase()}`;
  return readable(row?.name_en) ? row.name_en : 'Неизвестная реликвия';
}

export function matchesRelic(table, query) {
  const term = fold(query);
  return !term || table.searchNames.some(value => value.includes(term));
}

// Older snapshots predate price_ttl. Match relic_prices.PRICE_TTL for those.
const defaultPriceTtl = relicQuoteTtl;

function priceOf(prices, id, now, ttl) {
  const p = prices && Object.hasOwn(prices, id) ? prices[id] : null;
  if (!Number.isFinite(p?.platinum) || p.platinum < 0 || !text(p.source)) return null;
  const checked = Number.isFinite(p.checked) && p.checked > 0 && p.checked < 253402300800 ? p.checked : null;
  const future = checked !== null && (p.future === true || checked > now);
  const dated = checked !== null && !future && Number.isFinite(now) && Number.isFinite(ttl) && ttl > 0;
  // The cache can mark an offer stale early, but a cached "fresh" flag never extends its lifetime.
  const stale = dated ? p.stale === true || now - checked >= ttl : null;
  return { platinum: dated ? p.platinum : null, source: p.source, checked, future, stale };
}

function prepareTable(row, quoteFor, wanted, inventoryNames = [], stack) {
  const {id, state, vaulted} = row;
  const localized = names(row);
  localized.name_ru ||= stack?.name_ru || '';
  localized.name_en ||= stack?.name_en || '';
  const name = relicName({id, ...localized});
  const label = `${name} · ${gradeLabel(state)}`;
  const rows = list(row.rewards);
  const fields = [id, state, name, label, localized.name_en, ...localized.aliases, ...inventoryNames];
  for (const reward of rows) {
    const {name_ru, name_en, aliases} = names(reward);
    fields.push(name_ru, name_en, ...aliases);
    // Older snapshots can carry the English source only in an unmapped drop key or a confirmed WFM slug.
    if (text(reward?.id) && !reward.id.startsWith('slot:')) {
      fields.push(reward.id.replace(/^drop:/, '').replaceAll('_', ' '));
    }
  }
  const table = { id, state, ...localized, name, label, key: key(id, state),
    searchNames: [...new Set(fields.filter(text).map(fold))],
    vaulted: typeof vaulted === 'boolean' ? vaulted : null, rewards: [], issues: [] };
  const total = rows.reduce((sum, r) => sum + (Number.isFinite(r?.chance) ? r.chance : 0), 0);
  // Source rows are rounded to hundredths of a percentage point. Only absorb
  // that rounding error (e.g. 99.99%), never repair an incomplete distribution.
  if (!rows.length || rows.some(r => !text(r?.id) || !Number.isFinite(r.chance) ||
      r.chance < 0 || r.chance > 100) || Math.abs(total - 100) > Math.min(.05, rows.length * .005) + 1e-9) {
    table.issues.push(`${table.label} — нет полной таблицы наград и шансов.`);
    return table;
  }
  for (const row of rows) {
    const quote = quoteFor(row.id);
    const localized = names(row);
    const name = localized.name_ru || localized.name_en || 'Неизвестная награда';
    const ducats = count(row.ducats) ? row.ducats : null;
    if (row.chance > 0 && !quote) table.issues.push(`${name} — для оценки в платине нужны цена, источник и время.`);
    if (row.chance > 0 && quote?.stale === null) {
      table.issues.push(`${name} — ${quote.future ? 'время проверки цены в будущем' : 'актуальность цены неизвестна'}.`);
    }
    if (row.chance > 0 && ducats === null) table.issues.push(`${name} — неизвестна стоимость в дукатах.`);
    // A name-only fallback from the adapter cannot be matched to a market slug.
    const unmapped = /^(drop|slot):/.test(row.id);
    const uncertain = unmapped && !wanted.has(row.id) && wanted.size > 0 && row.chance > 0;
    if (uncertain) table.issues.push(`${name} — для расчёта шанса не хватает точного соответствия награды.`);
    table.rewards.push({ id: row.id, ...localized, name, unmapped, uncertain, chance: row.chance, probability: row.chance / total,
      ducats, quote, platinum: quote?.platinum ?? null, wanted: wanted.has(row.id) });
  }
  return table;
}

// For each distinct positive value v, the interval up to v contributes its
// length times P(max >= v). Rolls are independent, selections are exclusive.
function expectedBest(rolls, metric) {
  const levels = new Set();
  for (const rows of rolls) {
    for (const row of rows) {
      if (!row.probability) continue;
      if (row[metric] === null) return null;
      levels.add(row[metric]);
    }
  }
  let previous = 0, result = 0;
  for (const value of [...levels].sort((a, b) => a - b)) {
    let below = 1;
    for (const rows of rolls) {
      let cumulative = 0;
      for (const row of rows) if (row[metric] < value) cumulative += row.probability;
      below *= Math.min(1, cumulative);
    }
    result += (value - previous) * (1 - below);
    previous = value;
  }
  return result;
}

function score(tables, hasTargets) {
  const missingTable = tables.some(t => !t.rewards.length);
  const possible = tables.flatMap(t => t.rewards.filter(r => r.chance > 0));
  const priceWarnings = [];
  if (missingTable || possible.some(r => !r.quote)) priceWarnings.push('Цена неизвестна');
  if (possible.some(r => r.quote?.stale === true)) priceWarnings.push('Есть устаревшие цены');
  if (possible.some(r => r.quote?.stale === null && !r.quote.future)) priceWarnings.push('Актуальность неизвестна');
  if (possible.some(r => r.quote?.future)) priceWarnings.push('Дата в будущем');
  if (missingTable) return { platinum: null, ducats: null, wanted: null, priceWarnings };
  const rolls = tables.map(t => t.rewards);
  let miss = 1, uncertain = false;
  for (const rows of rolls) {
    uncertain ||= rows.some(row => row.uncertain);
    const hit = rows.reduce((sum, row) => sum + (row.wanted ? row.probability : 0), 0);
    miss *= Math.max(0, 1 - hit);
  }
  return { priceWarnings, platinum: expectedBest(rolls, 'platinum'), ducats: expectedBest(rolls, 'ducats'),
    wanted: hasTargets && !uncertain ? 1 - miss : null };
}

function readStock(inventory, issues) {
  const stock = new Map();
  for (const row of list(inventory)) {
    if (row?.quantity === 0) continue;
    if (!valid(row) || !count(row.quantity)) {
      issues.add(`${relicName(row)} — неизвестно количество или улучшение. Вариант пропущен.`);
      continue;
    }
    const k = key(row.id, row.state);
    const previous = stock.get(k);
    const quantity = (previous?.quantity ?? 0) + row.quantity;
    const localized = names(row);
    const aliases = [...new Set([...(previous?.aliases ?? []), localized.name_ru,
      localized.name_en, ...localized.aliases].filter(text))];
    stock.set(k, { id: row.id, state: row.state, quantity, aliases,
      name_ru: previous?.name_ru || localized.name_ru, name_en: previous?.name_en || localized.name_en });
  }
  if (!stock.size) issues.add('Нет реликвий с известным улучшением и положительным остатком.');
  return stock;
}

// One screen, one previous immutable snapshot. Only price replacements can
// reuse calculations. Structural changes and TTL expiry take the normal path.
export function createRelicPlanner() {
  let previous;
  return (snapshot, squad, now) => {
    const reuse = previous && previous.squad === squad && previous.now <= now &&
      (previous.nextExpiry === null || previous.nextExpiry > now) &&
      ['tables', 'inventory', 'traces', 'wanted', 'identical', 'revision', 'price_ttl']
        .every(field => previous.snapshot[field] === snapshot[field]);
    const result = planRelics(snapshot, squad, now, reuse ? previous : null);
    previous = {snapshot, squad, now, nextExpiry:result.nextExpiry, allies:result.allies,
      tables:new Map(result.tables.map(t => [t.key, t])), options:new Map(result.options.map(o => [o.key, o]))};
    return result;
  };
}

/**
 * @param {object} snapshot Read-only {inventory, traces, tables, prices, price_ttl?, wanted, issues?}.
 * @param {Array<{id: string, state: string}>} squad Other players' final relics, never charged to the owner.
 * @param {number} now Unix seconds, same units as checked and price_ttl.
 * The three leaderboards reference options for ONE opening. Never add their payouts.
 */
export function planRelics(snapshot, squad = [], now = Date.now() / 1000, previous = null) {
  // Each candidate is opened at the same grade by all players in this scenario.
  const copies = Number.isInteger(snapshot?.identical) && snapshot.identical >= 2 && snapshot.identical <= 4 && squad?.length === 0
    ? snapshot.identical : 1;
  const ttl = snapshot?.price_ttl === undefined ? defaultPriceTtl : snapshot.price_ttl;
  let nextExpiry = null;
  function noteExpiry(quote) {
    if (quote?.stale === false) {
      const expiry = quote.checked + ttl;
      if (nextExpiry === null || expiry < nextExpiry) nextExpiry = expiry;
    }
    return quote;
  }
  const quoteFor = id => noteExpiry(priceOf(snapshot?.prices, id, now, ttl));
  const issues = new Set(list(snapshot?.issues).filter(text));
  const traces = count(snapshot?.traces) ? snapshot.traces : null;
  const wanted = new Set(list(snapshot?.wanted).filter(text));
  const stock = readStock(snapshot?.inventory, issues);
  const inventoryNames = new Map();
  for (const row of stock.values()) {
    inventoryNames.set(row.id, [...(inventoryNames.get(row.id) ?? []), ...row.aliases]);
  }
  const catalog = new Map();
  for (const row of list(snapshot?.tables)) {
    if (!valid(row)) {
      issues.add('Пропущена таблица без точного названия или уровня реликвии.');
      continue;
    }
    const tableKey = key(row.id, row.state);
    const cached = previous?.tables.get(tableKey);
    if (cached?.rewards.length && cached.rewards.every(r => previous.snapshot.prices?.[r.id] === snapshot.prices?.[r.id])) {
      for (const reward of cached.rewards) noteExpiry(reward.quote);
      catalog.set(tableKey, cached);
      continue;
    }
    const table = prepareTable(row, quoteFor, wanted, inventoryNames.get(row.id), stock.get(tableKey));
    if (catalog.has(table.key)) {
      table.rewards = [];
      table.issues = [`${table.label} — в снимке несколько таблиц для одного улучшения.`];
    }
    catalog.set(table.key, table);
  }
  function lookup({ id, state }) {
    const known = catalog.get(key(id, state));
    if (known) return known;
    const table = prepareTable({id, state}, quoteFor, wanted, inventoryNames.get(id), stock.get(key(id, state)));
    table.issues = [`${table.label} — нет таблицы наград для этой реликвии.`];
    return table;
  }

  const options = [];
  const rankings = { platinum: [], ducats: [], wanted: [] };
  const result = { options, rankings, traces, nextExpiry, tables: [...catalog.values()], allies: [], issues: [] };
  if (!Array.isArray(squad) || squad.length > 3 || Array.from(squad).some(row => !valid(row))) {
    issues.add('Выберите реликвию и улучшение для каждого союзника. В отряде до четырёх игроков вместе с вами.');
    return { ...result, issues: [...issues] };
  }
  // Omnia accepts Lith/Meso/Neo/Axi, but no fissure accepts one of those
  // together with Requiem (including Eterna).
  const isRequiem = id => id === eterna || legacyRequiem(id);
  const families = new Set(squad.map(ally => isRequiem(ally.id)));
  const incompatible = 'Реликвии Реквием и обычные реликвии нельзя открыть в одном разрыве.';
  if (families.size > 1) {
    issues.add(incompatible);
    return { ...result, issues: [...issues] };
  }
  const allies = squad.map(lookup);
  const sameAllies = previous && allies.every((table, i) => previous.allies[i] === table);
  if (!wanted.size) issues.add('Чтобы рассчитать шанс, отметьте хотя бы одну желанную награду.');
  if (traces === null && [...stock.values()].some(row => row.id !== eterna)) {
    issues.add('Запас отголосков неизвестен. В рейтинге только варианты без затрат.');
  }
  if (!catalog.size) issues.add('Нет таблиц выпадения. Для расчёта нужны награды и шансы каждого улучшения.');
  for (const ally of allies) for (const issue of ally.issues) issues.add(issue);

  for (const { id, state: from, quantity } of stock.values()) {
    if (families.size && !families.has(isRequiem(id))) {
      issues.add(incompatible);
      continue;
    }
    const available = statesFor(id);
    for (const state of available.slice(available.indexOf(from))) {
      const cost = state === from ? 0 : tracesAt[state] - tracesAt[from];
      const affordable = cost === 0 || (traces !== null && cost <= traces);
      const table = lookup({ id, state });
      const optionKey = key(id, [from, state]);
      const cached = sameAllies && previous.options.get(optionKey);
      if (cached?.table === table) {
        options.push(cached);
        continue;
      }
      const tables = copies > 1 ? Array(copies).fill(table) : [table, ...allies];
      const reasons = new Set(tables.flatMap(t => t.issues));
      if (!affordable) reasons.add(traces === null ? 'Запас отголосков неизвестен.' :
        `Не хватает отголосков Бездны — ещё ${cost - traces}.`);
      if (!wanted.size) reasons.add('Желанные награды не выбраны.');
      options.push({ id, from, state, key: optionKey, quantity, cost, affordable,
        table, vaulted: table.vaulted, issues: [...reasons], ...score(tables, wanted.size > 0) });
    }
  }
  for (const metric of Object.keys(rankings)) {
    rankings[metric] = options.filter(o => o.affordable && o[metric] !== null &&
      (metric !== 'platinum' || !o.priceWarnings.length))
      .sort((a, b) => b[metric] - a[metric] || a.cost - b.cost || a.id.localeCompare(b.id));
  }
  return { ...result, allies, issues: [...issues] };
}
