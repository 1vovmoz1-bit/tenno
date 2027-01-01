import {quoteIsFresh, variantFields} from './market-terminal.mjs';

export const titleOf = row => row?.name_ru || row?.name || row?.display_name || row?.name_en || 'Предмет WFM';
const variantKeys = {rank:'rank', charges:'charges', subtype:'subtype', amber_stars:'amberStars', cyan_stars:'cyanStars'};
export function previewArgs(item, variant, type, platinum, quantity, perTrade) {
  const request = {action:'create', type, item_id:item.item_id, platinum, quantity, visible:true};
  for (const {key} of variantFields(item)) if (variant[key] != null) request[key] = variant[key];
  if (item.bulk === true) request.per_trade = perTrade;
  return request;
}
export function exactOrder(orders, request) {
  if (!request) return '';
  const matches = orders.filter(o => typeof o.id === 'string' && o.id && o.itemId === request.item_id &&
    o.type === request.type && o.visible === true && o.quantity === request.quantity &&
    o.platinum === request.platinum && (o.perTrade ?? 1) === (request.per_trade ?? 1) &&
    Object.entries(variantKeys).every(([key, wire]) => (o[wire] ?? null) === (request[key] ?? null)));
  return matches.length === 1 ? matches[0].id : '';
}
// Same side, same complete variant, same lot. Never round a unit price into a different lot.
export function priceCue(book, variant, side, lot, now = Date.now()) {
  if (!quoteIsFresh(book, now) || book.item?.stale !== false || !Number.isInteger(lot) || lot < 1 || lot > 6) return null;
  const fields = variantFields(book.item);
  if (!fields.every(f => f.options.includes(variant[f.key]))) return null;
  const rows = side === 'sell' ? book.sellers : book.buyers;
  let best = null;
  for (const row of Array.isArray(rows) ? rows : []) {
    if (!row || !['online','ingame','in_game'].includes(row.status) || !fields.every(f => row[f.key] === variant[f.key]) ||
        row.per_trade !== lot || !Number.isSafeInteger(row.quantity) || row.quantity < lot || row.quantity % lot ||
        !Number.isSafeInteger(row.platinum) || row.platinum < 1 || row.platinum > 900000) continue;
    if (best === null || (side === 'sell' ? row.platinum < best : row.platinum > best)) best = row.platinum;
  }
  return best;
}
export function plainError(error) {
  const msg = String(error?.message || error || '').split('Error: ').at(-1).slice(0,320);
  if (/429|too many requests/i.test(msg)) return 'WFM временно ограничил запросы. Подожди и попробуй позже.';
  if (/401|unauthorized|не авторизован|авторизация WFM|войдите в WFM/i.test(msg)) return 'Войди в WFM в основном приложении и снова открой торговый стол.';
  return msg || 'WFM не ответил.';
}
