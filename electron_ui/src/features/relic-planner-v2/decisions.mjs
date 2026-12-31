import {gradeLabel, matchesRelic} from './planner.mjs';

export const goals = {
  platinum: 'Платина', ducats: 'Дукаты', wanted: 'Нужная награда'
};
const number = new Intl.NumberFormat('ru-RU', {maximumFractionDigits:2});
export const format = value => value == null ? 'Нет данных' : number.format(value);
export const percent = value => value == null ? 'Нет данных' : format(value * 100) + ' %';
export const estimate = (row, goal) => goal === 'wanted' ? percent(row.wanted) :
  format(row[goal]) + (goal === 'platinum' ? ' пл.' : ' дук.');
const byName = new Intl.Collator('ru', {numeric:true});

// A physical stack is represented once per potential refinement in plan.options.
// Count only its zero-cost opening. Never sum the same stack across its previews.
export function groupStock(solo, team, goal) {
  const groups = new Map();
  for (const row of solo.options) {
    if (!groups.has(row.id)) groups.set(row.id, {id:row.id, name:row.table.name, rows:[], stock:[], quantity:0, best:null});
    const group = groups.get(row.id);
    group.rows.push(row);
    if (row.from === row.state) { group.stock.push(row); group.quantity += row.quantity; }
  }
  for (const ranked of team.rankings[goal]) {
    const group = groups.get(ranked.id);
    if (group && !group.best) group.best = ranked;
  }
  const cards = [...groups.values()];
  for (const card of cards) {
    card.defaultRow = card.best ?? card.stock.find(r => r.table.rewards.length) ?? card.stock[0];
    card.known = card.rows.some(r => r.table.rewards.length);
    card.vaulted = card.rows.find(r => r.vaulted != null)?.vaulted ?? null;
  }
  return cards.sort((a,b) => Number(!!b.best) - Number(!!a.best) ||
    (a.best && b.best ? b.best[goal] - a.best[goal] || a.best.cost - b.best.cost : 0) ||
    Number(b.known) - Number(a.known) || byName.compare(a.name,b.name));
}
export function filterStock(groups, query, rotation) {
  return groups.filter(c => (rotation === 'all' || String(c.vaulted) === rotation) &&
    (!query || c.rows.some(r => matchesRelic(r.table, query))));
}
export function chooseOption(card, from, state) {
  if (!card) return null;
  const variants = card.rows.filter(row => row.from === (from || card.defaultRow.from));
  return variants.find(row => row.state === state) ??
    variants.find(row => row.key === card.defaultRow.key) ?? variants[0] ?? card.defaultRow;
}

export function advise({row, scored, goal, size, wantedCount, traces, complete, sameFamily, best}) {
  const name = row.table.name;
  if (!complete) return {title:'Укажи реликвии союзников', why:'Ниже видны награды твоей реликвии. Общий результат зависит и от реликвий остальных игроков.'};
  if (!sameFamily) return {title:'Смени реликвию или состав отряда', why:'Реквием и обычные реликвии нельзя открыть в одном разрыве.'};
  if (!row.table.rewards.length) return {title:'Загрузи список наград', why:'Для «' + name + '» в этом улучшении нет подтверждённых шансов. До загрузки нельзя оценить открытие.'};
  if (!row.affordable) return {title:traces == null ? 'Проверь запас отголосков' : 'Выбери доступное улучшение',
    why:traces == null ? 'Для этого улучшения нужно ' + row.cost + ' отголосков. Остаток неизвестен.' : 'Для этого улучшения не хватает ' + (row.cost - traces) + ' отголосков.'};
  if (goal === 'wanted' && !wantedCount) return {title:'Отметь нужную награду звездой', why:'В списке наград выбери предмет, который ищешь. Планировщик сравнит шанс получить хотя бы один отмеченный предмет.'};
  if (!scored || scored[goal] == null || (goal === 'platinum' && scored.priceWarnings.length)) {
    const prices = goal === 'platinum' && scored?.priceWarnings?.length ? scored.priceWarnings.join(' · ') + '. ' : '';
    return {title:goal === 'platinum' ? 'Проверь цены перед открытием' : 'Недостаточно данных для сравнения',
      why:prices + (goal === 'platinum' ? 'Средняя стоимость не показана без свежих цен всех возможных наград.' :
        'Для этого состава нужны полные шансы и данные наград по выбранной цели.')};
  }
  if (goal === 'wanted' && scored.wanted === 0) return {title:'Выбери другую реликвию для этой цели', why:'Среди возможных наград этого открытия нет ни одной отмеченной.'};
  const action = row.cost ? 'Улучши до «' + gradeLabel(row.state) + '» за ' + row.cost + ' отг.' : 'Открой без затрат отголосков';
  const why = goal === 'wanted' ? 'Шанс получить хотя бы одну отмеченную награду: ' + percent(scored.wanted) + '.' :
    'В среднем ' + estimate(scored,goal) + ' за одно открытие' + (size > 1 ? ' при выборе лучшей из наград отряда.' : '.');
  return {title:action, why, best:row.key === best?.key};
}

export function rewardFocus(table, goal) {
  const possible = table.rewards.filter(r => r.chance > 0);
  // Only call a reward the best when every candidate is comparable.
  if (goal === 'wanted') return possible.filter(r => r.wanted).sort((a,b) => b.chance - a.chance)[0] ?? null;
  if (!possible.length || possible.some(r => r[goal] == null || (goal === 'platinum' && r.quote?.stale !== false))) return null;
  return possible.reduce((best,row) => row[goal] > best[goal] || (row[goal] === best[goal] && row.chance > best.chance) ? row : best);
}

// Compare the largest positive change for one exactly identified reward.
// This is an example of a probability change, not a financial recommendation.
export function gradeEffect(before,after) {
  if (!before?.rewards.length || !after?.rewards.length || before.id !== after.id || before.state === after.state) return null;
  let best=null;
  for (const r of after.rewards) {
    if (r.id.startsWith('slot:')) continue;
    const matches=before.rewards.filter(old => old.id === r.id);
    if (matches.length !== 1 || after.rewards.filter(x => x.id === r.id).length !== 1) continue;
    const prev=matches[0];
    const gain=r.chance-prev.chance;
    if (gain>0 && (!best || gain>best.gain || (gain===best.gain && r.chance<best.to))) {
      best={name:r.name,from:prev.chance,to:r.chance,gain};
    }
  }
  return best;
}
