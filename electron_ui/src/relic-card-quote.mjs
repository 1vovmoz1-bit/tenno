// The same default lifetime used by RelicPriceCache and the relic planner.
export const relicQuoteTtl = 20 * 60;

export function relicCardQuote(market, now) {
  const unknown = label => ({value:null, label});
  if (!Number.isFinite(market?.sell) || market.sell < 0) return unknown('');
  if (market.status === 'stale') return unknown('Устарела');
  if (market.status !== 'fresh') return unknown('');
  const checked = market.checked;
  if (!Number.isFinite(checked) || checked <= 0) return unknown('Нет даты');
  if (checked > now) return unknown('Дата в будущем');
  if (now - checked >= relicQuoteTtl) return unknown('Устарела');
  return {value:market.sell, label:''};
}
