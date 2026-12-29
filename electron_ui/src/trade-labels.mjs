/** Display labels never participate in inventory identity or trade matching. */
export function tradeName(row) {
  const identities = [row?.slug, row?.market_slug, row?.key, row?.market_id, row?.itemId, row?.id];
  const titles = [row?.name_ru, row?.ru_name, row?.display_name, row?.name, row?.item, row?.name_en];
  return titles.find(value => typeof value === 'string' && value.trim() && !identities.includes(value)
    && !/^(?:[/\\]|[a-f0-9]{24,64}$|[a-z0-9]+(?:_[a-z0-9]+)+$)/.test(value)) || 'Неизвестный предмет';
}

const normalize = text => String(text ?? '').toLocaleLowerCase('ru').replaceAll('ё', 'е').replace(/[_-]/g, ' ').trim();

export function tradeMatches(row, query, variant = '') {
  const keyword = normalize(query);
  if (!keyword) return true;
  const labels = entry => [entry.name_ru, entry.name_en, entry.ru_name, entry.display_name, entry.name,
    entry.item, entry.slug, entry.market_slug, entry.aliases, entry.search_alias, entry.search_aliases].flat();
  const values = [...labels(row), variant, ...(row.parts || []).flatMap(labels)];
  const text = normalize(values.filter(v => typeof v === 'string').join(' '));
  return keyword.split(/\s+/).every(word => text.includes(word));
}

export function publicationResult(row) {
  const status = {published:'Выставлено', duplicate:'Ордер уже есть', failed:'Ошибка', uncertain:'Результат не подтверждён'};
  const note = row.status !== 'published' && row.note ? ' · ' + row.note : '';
  return tradeName(row) + ' — ' + (status[row.status] || 'Статус неизвестен') + note;
}
