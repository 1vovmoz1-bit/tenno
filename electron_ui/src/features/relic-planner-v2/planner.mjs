// Only snapshot data enters this module. Chance is a percentage on input and
// "wanted" is a probability on output. An option spends one of the owner's relics.
export const grades = Object.freeze({
  Intact: 'Нетронутая', Exceptional: 'Исключительная',
  Flawless: 'Безупречная', Radiant: 'Сияющая',
});
const tracesAt = { Intact: 0, Exceptional: 25, Flawless: 50, Radiant: 100 };
const states = Object.keys(grades);
const list = value => Array.isArray(value) ? value : [];
const text = value => typeof value === 'string' && value.trim().length > 0;
const count = value => Number.isSafeInteger(value) && value >= 0;
const valid = row => text(row?.id) && states.includes(row.state);
const key = (id, state) => JSON.stringify([id, state]);
const title = (id, state) => `${id} · ${grades[state]}`;

function priceOf(prices, id) {
  const p = prices && Object.hasOwn(prices, id) ? prices[id] : null;
  if (!Number.isFinite(p?.platinum) || p.platinum < 0 || !text(p.source) ||
      !Number.isFinite(p.checked) || p.checked <= 0 || p.checked >= 253402300800) return null;
  return { platinum: p.platinum, source: p.source, checked: p.checked, stale: p.stale === true };
}

function prepareTable({ id, state, rewards, vaulted }, prices, wanted) {
  const table = { id, state, label: title(id, state), key: key(id, state),
    vaulted: typeof vaulted === 'boolean' ? vaulted : null, rewards: [], issues: [] };
  const rows = list(rewards);
  const total = rows.reduce((sum, r) => sum + (Number.isFinite(r?.chance) ? r.chance : 0), 0);
  // Source rows are rounded to hundredths of a percentage point. Only absorb
  // that rounding error (e.g. 99.99%), never repair an incomplete distribution.
  if (!rows.length || rows.some(r => !text(r?.id) || !Number.isFinite(r.chance) ||
      r.chance < 0 || r.chance > 100) || Math.abs(total - 100) > Math.min(.05, rows.length * .005) + 1e-9) {
    table.issues.push(`${table.label} — нет полной таблицы наград и шансов.`);
    return table;
  }
  for (const row of rows) {
    const quote = priceOf(prices, row.id);
    const name = text(row.name) ? row.name : row.id;
    const ducats = count(row.ducats) ? row.ducats : null;
    if (row.chance > 0 && !quote) table.issues.push(`${name} — для оценки в платине нужны цена, источник и время.`);
    if (row.chance > 0 && ducats === null) table.issues.push(`${name} — неизвестна стоимость в дукатах.`);
    // A name-only fallback from the adapter cannot be matched to a market slug.
    const unmapped = /^(drop|slot):/.test(row.id);
    const uncertain = unmapped && !wanted.has(row.id) && wanted.size > 0 && row.chance > 0;
    if (uncertain) table.issues.push(`${name} — для расчёта шанса не хватает точного соответствия награды.`);
    table.rewards.push({ id: row.id, name, unmapped, uncertain, chance: row.chance, probability: row.chance / total,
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
  if (tables.some(t => !t.rewards.length)) return { platinum: null, ducats: null, wanted: null };
  const rolls = tables.map(t => t.rewards);
  let miss = 1, uncertain = false;
  for (const rows of rolls) {
    uncertain ||= rows.some(row => row.uncertain);
    const hit = rows.reduce((sum, row) => sum + (row.wanted ? row.probability : 0), 0);
    miss *= Math.max(0, 1 - hit);
  }
  return { platinum: expectedBest(rolls, 'platinum'), ducats: expectedBest(rolls, 'ducats'),
    wanted: hasTargets && !uncertain ? 1 - miss : null };
}

function readStock(inventory, issues) {
  const stock = new Map();
  for (const row of list(inventory)) {
    if (row?.quantity === 0) continue;
    if (!valid(row) || !count(row.quantity)) {
      issues.add(`${text(row?.id) ? row.id : 'Реликвия'} — неизвестно количество или улучшение. Вариант пропущен.`);
      continue;
    }
    const k = key(row.id, row.state);
    const quantity = (stock.get(k)?.quantity ?? 0) + row.quantity;
    stock.set(k, { id: row.id, state: row.state, quantity });
  }
  if (!stock.size) issues.add('Нет реликвий с известным улучшением и положительным остатком.');
  return stock;
}

/**
 * @param {object} snapshot Read-only {inventory, traces, tables, prices, wanted, issues?}.
 * @param {Array<{id: string, state: string}>} squad Other players' final relics, never charged to the owner.
 * The three leaderboards reference options for ONE opening. Never add their payouts.
 */
export function planRelics(snapshot, squad = []) {
  const issues = new Set(list(snapshot?.issues).filter(text));
  const traces = count(snapshot?.traces) ? snapshot.traces : null;
  const wanted = new Set(list(snapshot?.wanted).filter(text));
  const stock = readStock(snapshot?.inventory, issues);
  const catalog = new Map();
  for (const row of list(snapshot?.tables)) {
    if (!valid(row)) {
      issues.add('Пропущена таблица без точного названия или уровня реликвии.');
      continue;
    }
    const table = prepareTable(row, snapshot.prices, wanted);
    if (catalog.has(table.key)) {
      table.rewards = [];
      table.issues = [`${table.label} — в снимке несколько таблиц для одного улучшения.`];
    }
    catalog.set(table.key, table);
  }
  function lookup({ id, state }) {
    return catalog.get(key(id, state)) ?? { id, state, key: key(id, state), label: title(id, state),
      rewards: [], vaulted: null, issues: [`${title(id, state)} — нет таблицы наград для этого улучшения.`] };
  }

  const options = [];
  const rankings = { platinum: [], ducats: [], wanted: [] };
  const result = { options, rankings, traces, tables: [...catalog.values()], allies: [], issues: [] };
  if (!Array.isArray(squad) || squad.length > 3 || Array.from(squad).some(row => !valid(row))) {
    issues.add('Выберите реликвию и улучшение для каждого союзника. В отряде до четырёх игроков вместе с вами.');
    return { ...result, issues: [...issues] };
  }
  const allies = squad.map(lookup);
  if (!wanted.size) issues.add('Чтобы рассчитать шанс, отметьте хотя бы одну желанную награду.');
  if (traces === null) issues.add('Запас отголосков неизвестен. В рейтинге только варианты без затрат.');
  if (!catalog.size) issues.add('Нет таблиц выпадения. Для расчёта нужны награды и шансы каждого улучшения.');
  for (const ally of allies) for (const issue of ally.issues) issues.add(issue);

  for (const { id, state: from, quantity } of stock.values()) {
    for (const state of states.slice(states.indexOf(from))) {
      const cost = tracesAt[state] - tracesAt[from];
      const affordable = cost === 0 || (traces !== null && cost <= traces);
      const table = lookup({ id, state });
      const tables = [table, ...allies];
      const reasons = new Set(tables.flatMap(t => t.issues));
      if (!affordable) reasons.add(traces === null ? 'Запас отголосков неизвестен.' :
        `Не хватает отголосков Бездны — ещё ${cost - traces}.`);
      if (!wanted.size) reasons.add('Желанные награды не выбраны.');
      options.push({ id, from, state, key: key(id, [from, state]), quantity, cost, affordable,
        table, vaulted: table.vaulted, issues: [...reasons], ...score(tables, wanted.size > 0) });
    }
  }
  for (const metric of Object.keys(rankings)) {
    rankings[metric] = options.filter(o => o.affordable && o[metric] !== null)
      .sort((a, b) => b[metric] - a[metric] || a.cost - b.cost || a.id.localeCompare(b.id));
  }
  return { ...result, allies, issues: [...issues] };
}
