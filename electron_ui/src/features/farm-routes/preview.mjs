/** Pick by available evidence, never by an estimated yield or completion time. */
export function acquisitionPreview(goal, requested = '') {
  const sources = goal?.sources ?? [];
  const rank = s => s.available === false || s.chance === 0 ? 4 :
    s.hint || (s.kind === 'relic' && (!s.expires || s.available !== true)) ? 3 :
    s.phase && s.available !== true ? 2 : 0;
  const byKind = kind => sources.filter(s => s.kind === kind).sort((a,b) => rank(a)-rank(b));
  const farm = byKind('farm'), relic = goal?.category === 'Fish' ? [] : byKind('relic');
  const modes = [];
  if (farm.length) modes.push({key:'farm', label:farm[0].mode === 'Рыбалка' ? 'Рыбалка' :
    farm[0].mode === 'Добыча минералов' ? 'Горное дело' : 'Фарм', sources:farm, rank:rank(farm[0])});
  if (relic.length) modes.push({key:'relic', label:'Реликвии', sources:relic, rank:rank(relic[0])});
  if (goal?.recipe?.ingredients?.length) modes.push({key:'craft', label:'Кузница', rank:1});
  if (goal?.market_id || goal?.tradable === true || goal?.price) {
    modes.push({key:'buy', label:'Покупка', rank:goal?.price?.stale === false ? 1 : 3});
  }
  const picked = modes.find(m => m.key === requested) ??
    // Inbound farm links also include goals that can only be crafted.
    (requested === 'farm' ? modes.find(m => m.key === 'craft') : undefined) ??
    [...modes].sort((a,b)=>a.rank-b.rank)[0];
  return {modes, picked, source:picked?.sources?.[0]};
}

export function firstStep(mode, source, goal) {
  if (!mode) return 'Способ получения не подтверждён';
  if (mode === 'buy') return goal?.price?.stale === false ? 'Сравни предложения продавцов' : 'Проверь цену у продавцов';
  if (mode === 'craft') return 'Проверь материалы для кузницы';
  if (source.chance === 0) return 'Этот источник не даёт награду';
  if (mode === 'relic') return source.available === true && source.expires && !source.hint
    ? 'Открой реликвию в разрыве' : 'Проверь запас реликвий и активный разрыв';
  if (source.phase && source.available !== true) return source.available === false
    ? 'Дождись нужной фазы' : 'Проверь фазу перед выходом';
  if (source.available === false) return 'Проверь доступность источника';
  if (source.mode === 'Рыбалка') return 'Отправляйся на рыбалку';
  if (source.mode === 'Добыча минералов') return 'Отправляйся за минералами';
  return source.mode === 'Источник получения' ? 'Проверь источник награды' : 'Выбери узел на звёздной карте';
}
